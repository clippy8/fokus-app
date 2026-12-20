/*
 * Obsidian-style live-preview markdown editor for notes (CodeMirror 6).
 *
 * The whole note is one editable document. Every line the cursor is on
 * shows its raw markdown; all other lines are rendered in place (markers
 * hidden, headings sized, formulas typeset, tables drawn, ...). Changes
 * are saved automatically.
 *
 * Needs window.CM (static/js/vendor/codemirror.bundle.js), htmx and
 * optionally window.katex for formulas.
 */
(function () {
    'use strict';

    var CM = window.CM;
    if (!CM) return;

    var EditorState = CM.EditorState, StateField = CM.StateField, StateEffect = CM.StateEffect;
    var EditorView = CM.EditorView, Decoration = CM.Decoration, WidgetType = CM.WidgetType;

    var SAVE_DELAY_MS = 800;

    // ---------------------------------------------------------------- helpers

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    function renderTex(target, tex, displayMode) {
        if (window.katex) {
            window.katex.render(tex, target, { displayMode: displayMode, throwOnError: false });
        } else {
            target.textContent = displayMode ? '$$' + tex + '$$' : '$' + tex + '$';
        }
    }

    function safeHref(url) {
        var trimmed = (url || '').trim();
        if (/^(https?:|mailto:|\/|#)/i.test(trimmed)) return trimmed;
        if (/^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(trimmed)) return 'https://' + trimmed;
        return null;
    }

    // ---------------------------------------------------------------- widgets

    function MathWidget(tex, display) { this.tex = tex; this.display = display; }
    MathWidget.prototype = Object.create(WidgetType.prototype);
    MathWidget.prototype.eq = function (other) { return other.tex === this.tex && other.display === this.display; };
    MathWidget.prototype.toDOM = function () {
        var node = el(this.display ? 'div' : 'span', this.display ? 'cm-math cm-math-display' : 'cm-math cm-math-inline');
        renderTex(node, this.tex, this.display);
        return node;
    };
    MathWidget.prototype.ignoreEvent = function () { return false; };

    function WikiLinkWidget(label, url) { this.label = label; this.url = url; }
    WikiLinkWidget.prototype = Object.create(WidgetType.prototype);
    WikiLinkWidget.prototype.eq = function (other) { return other.label === this.label && other.url === this.url; };
    WikiLinkWidget.prototype.toDOM = function () {
        var node = el('span', 'wikilink' + (this.url === undefined ? ' wikilink-broken' : ''), this.label);
        if (this.url) {
            node.setAttribute('data-wikilink-url', this.url);
            node.title = 'Notiz öffnen';
        } else if (this.url === undefined) {
            node.title = 'Keine Notiz mit diesem Titel';
        }
        return node;
    };
    WikiLinkWidget.prototype.ignoreEvent = function () { return false; };

    function BulletWidget() {}
    BulletWidget.prototype = Object.create(WidgetType.prototype);
    BulletWidget.prototype.eq = function () { return true; };
    BulletWidget.prototype.toDOM = function () { return el('span', 'cm-bullet', '•'); };

    function CheckboxWidget(checked, pos) { this.checked = checked; this.pos = pos; }
    CheckboxWidget.prototype = Object.create(WidgetType.prototype);
    CheckboxWidget.prototype.eq = function (other) { return other.checked === this.checked && other.pos === this.pos; };
    CheckboxWidget.prototype.toDOM = function () {
        var box = el('input', 'cm-task-checkbox');
        box.type = 'checkbox';
        box.checked = this.checked;
        box.setAttribute('data-task-pos', String(this.pos));
        return box;
    };
    CheckboxWidget.prototype.ignoreEvent = function () { return false; };

    function ImageWidget(src, alt) { this.src = src; this.alt = alt; }
    ImageWidget.prototype = Object.create(WidgetType.prototype);
    ImageWidget.prototype.eq = function (other) { return other.src === this.src && other.alt === this.alt; };
    ImageWidget.prototype.toDOM = function () {
        var img = el('img', 'cm-image');
        img.src = this.src;
        img.alt = this.alt;
        return img;
    };

    function TableWidget(rows, aligns) { this.rows = rows; this.aligns = aligns; this.key = JSON.stringify([rows, aligns]); }
    TableWidget.prototype = Object.create(WidgetType.prototype);
    TableWidget.prototype.eq = function (other) { return other.key === this.key; };
    TableWidget.prototype.toDOM = function () {
        var wrap = el('div', 'cm-table-wrap');
        var table = el('table');
        var aligns = this.aligns;
        this.rows.forEach(function (cells, rowIndex) {
            var section = rowIndex === 0 ? el('thead') : null;
            var tr = el('tr');
            cells.forEach(function (cell, i) {
                var td = el(rowIndex === 0 ? 'th' : 'td');
                if (aligns[i]) td.style.textAlign = aligns[i];
                appendInline(td, cell);
                tr.appendChild(td);
            });
            if (section) { section.appendChild(tr); table.appendChild(section); }
            else {
                if (!table.tBodies.length) table.appendChild(el('tbody'));
                table.tBodies[0].appendChild(tr);
            }
        });
        wrap.appendChild(table);
        return wrap;
    };
    TableWidget.prototype.ignoreEvent = function () { return false; };

    // Minimal inline renderer for table cells: formulas, bold, italic, code.
    function appendInline(parent, text) {
        var re = /(\$[^$\n]+?\$)|(\*\*[^*]+\*\*)|(\*[^*]+\*|_[^_]+_)|(`[^`]+`)/g;
        var last = 0, m;
        while ((m = re.exec(text))) {
            if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
            var token = m[0];
            if (m[1]) { var span = el('span'); renderTex(span, token.slice(1, -1), false); parent.appendChild(span); }
            else if (m[2]) parent.appendChild(el('strong', null, token.slice(2, -2)));
            else if (m[3]) parent.appendChild(el('em', null, token.slice(1, -1)));
            else parent.appendChild(el('code', null, token.slice(1, -1)));
            last = m.index + token.length;
        }
        if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
    }

    function splitTableRow(line) {
        var s = line.trim();
        if (s.charAt(0) === '|') s = s.slice(1);
        if (s.charAt(s.length - 1) === '|' && s.charAt(s.length - 2) !== '\\') s = s.slice(0, -1);
        return s.split(/(?<!\\)\|/).map(function (c) { return c.trim().replace(/\\\|/g, '|'); });
    }

    // ------------------------------------------------------- decoration field

    var setFocus = StateEffect.define();

    var focusField = StateField.define({
        create: function () { return false; },
        update: function (value, tr) {
            for (var i = 0; i < tr.effects.length; i++) {
                if (tr.effects[i].is(setFocus)) value = tr.effects[i].value;
            }
            return value;
        },
    });

    var hide = Decoration.replace({});
    var MARK = {};
    function mark(cls) { return MARK[cls] || (MARK[cls] = Decoration.mark({ class: cls })); }
    var LINE = {};
    function lineDeco(cls) { return LINE[cls] || (LINE[cls] = Decoration.line({ class: cls })); }

    var DISPLAY_MATH_RE = /(?<!\\)\$\$([\s\S]+?)\$\$/g;
    var INLINE_MATH_RE = /(?<![\\$])\$(?![\s$])([^$\n]*?[^\s\\$])\$(?!\d)/g;
    var WIKILINK_RE = /\[\[([^\[\]|\n]+)(?:\|([^\[\]\n]+))?\]\]/g;

    function buildDecorations(state, links) {
        var doc = state.doc;
        var focused = state.field(focusField);
        var activeLines = {};
        if (focused) {
            state.selection.ranges.forEach(function (r) {
                var a = doc.lineAt(r.from).number, b = doc.lineAt(r.to).number;
                for (var n = a; n <= b; n++) activeLines[n] = true;
            });
        }
        function isActive(from, to) {
            if (!focused) return false;
            var a = doc.lineAt(from).number, b = doc.lineAt(to).number;
            for (var n = a; n <= b; n++) if (activeLines[n]) return true;
            return false;
        }

        var decos = [];
        function add(from, to, deco) { if (to > from) decos.push(deco.range(from, to)); }
        function addLine(pos, cls) { var start = doc.lineAt(pos).from; decos.push(lineDeco(cls).range(start, start)); }
        function addLines(from, to, cls) {
            var a = doc.lineAt(from).number, b = doc.lineAt(to).number;
            for (var n = a; n <= b; n++) addLine(doc.line(n).from, cls);
        }
        function hideMarkWithSpace(node) {
            var end = node.to;
            if (doc.sliceString(end, end + 1) === ' ') end += 1;
            add(node.from, end, hide);
        }

        var tree = CM.ensureSyntaxTree(state, doc.length, 500) || CM.syntaxTree(state);
        var codeRanges = [];   // math / wikilinks are not parsed inside code
        var claimed = [];      // ranges handled by math or wikilinks

        tree.iterate({
            enter: function (node) {
                var name = node.name;
                if (name === 'InlineCode' || name === 'FencedCode' || name === 'CodeBlock') {
                    codeRanges.push([node.from, node.to]);
                }
            },
        });
        function overlaps(ranges, from, to) {
            for (var i = 0; i < ranges.length; i++) {
                if (from < ranges[i][1] && to > ranges[i][0]) return true;
            }
            return false;
        }
        // A syntax node clashes with a math/wikilink range if it lies inside
        // it or cuts across it; nodes wrapping the whole range are fine.
        function clashes(from, to) {
            for (var i = 0; i < claimed.length; i++) {
                var c = claimed[i];
                if (from < c[1] && to > c[0] && !(from <= c[0] && to >= c[1])) return true;
            }
            return false;
        }

        var text = doc.toString();
        var m;

        // $$ display math $$ (may span lines)
        DISPLAY_MATH_RE.lastIndex = 0;
        while ((m = DISPLAY_MATH_RE.exec(text))) {
            var from = m.index, to = m.index + m[0].length;
            if (overlaps(codeRanges, from, to)) continue;
            claimed.push([from, to]);
            var tex = m[1].trim();
            var startLine = doc.lineAt(from), endLine = doc.lineAt(to);
            var ownLines = startLine.from === from && endLine.to === to;
            if (isActive(from, to)) {
                add(from, to, mark('cm-math-source'));
            } else if (ownLines) {
                add(from, to, Decoration.replace({ widget: new MathWidget(tex, true), block: true }));
            } else if (startLine.number === endLine.number) {
                add(from, to, Decoration.replace({ widget: new MathWidget(tex, false) }));
            }
        }

        // $inline math$
        INLINE_MATH_RE.lastIndex = 0;
        while ((m = INLINE_MATH_RE.exec(text))) {
            var f = m.index, t = m.index + m[0].length;
            if (overlaps(codeRanges, f, t) || overlaps(claimed, f, t)) continue;
            claimed.push([f, t]);
            if (isActive(f, t)) add(f, t, mark('cm-math-source'));
            else add(f, t, Decoration.replace({ widget: new MathWidget(m[1], false) }));
        }

        // [[Wikilinks]] / [[Ziel|Anzeigetext]]
        WIKILINK_RE.lastIndex = 0;
        while ((m = WIKILINK_RE.exec(text))) {
            var wf = m.index, wt = m.index + m[0].length;
            if (overlaps(codeRanges, wf, wt) || overlaps(claimed, wf, wt)) continue;
            claimed.push([wf, wt]);
            var title = m[1].trim();
            var label = (m[2] || title).trim();
            var key = title.toLowerCase();
            var url = Object.prototype.hasOwnProperty.call(links, key) ? links[key] : undefined;
            if (isActive(wf, wt)) add(wf, wt, mark('cm-wikilink-source'));
            else add(wf, wt, Decoration.replace({ widget: new WikiLinkWidget(label, url) }));
        }

        tree.iterate({
            enter: function (node) {
                var name = node.name;
                var from = node.from, to = node.to;
                if (clashes(from, to)) return false;
                var active = isActive(from, to);
                var heading = /^ATXHeading(\d)$/.exec(name);

                if (heading) {
                    addLine(from, 'cm-heading cm-h' + heading[1]);
                    if (!active) {
                        var hm = node.node.getChild('HeaderMark');
                        if (hm) hideMarkWithSpace(hm);
                        // closing "##" marks
                        var marks = node.node.getChildren('HeaderMark');
                        if (marks.length > 1) add(marks[marks.length - 1].from, marks[marks.length - 1].to, hide);
                    }
                    return;
                }
                switch (name) {
                    case 'StrongEmphasis': add(from, to, mark('cm-strong')); break;
                    case 'Emphasis': add(from, to, mark('cm-em')); break;
                    case 'Strikethrough': add(from, to, mark('cm-strike')); break;
                    case 'EmphasisMark':
                    case 'StrikethroughMark':
                        if (!active) add(from, to, hide);
                        else add(from, to, mark('cm-formatting'));
                        break;
                    case 'InlineCode': add(from, to, mark('cm-inline-code')); break;
                    case 'CodeMark':
                        if (node.node.parent && node.node.parent.name === 'InlineCode') {
                            if (!active) add(from, to, hide);
                            else add(from, to, mark('cm-formatting'));
                        }
                        break;
                    case 'Escape':
                        if (!active) add(from, from + 1, hide);
                        break;
                    case 'FencedCode': {
                        addLines(from, to, 'cm-codeblock');
                        var firstLine = doc.lineAt(from), lastLine = doc.lineAt(to);
                        addLine(firstLine.from, 'cm-codeblock-first');
                        addLine(lastLine.from, 'cm-codeblock-last');
                        if (!active) {
                            add(firstLine.from, firstLine.to, mark('cm-codeblock-fence'));
                            if (lastLine.number !== firstLine.number && /^\s*(```|~~~)/.test(lastLine.text)) {
                                add(lastLine.from, lastLine.to, hide);
                            }
                        }
                        return false;
                    }
                    case 'CodeBlock':
                        addLines(from, to, 'cm-codeblock');
                        return false;
                    case 'Blockquote':
                        addLines(from, to, 'cm-quote');
                        break;
                    case 'QuoteMark':
                        if (!isActive(from, from)) hideMarkWithSpace(node);
                        break;
                    case 'ListMark': {
                        var item = node.node.parent;
                        var task = item && item.getChild('Task');
                        var lineActive = isActive(from, from);
                        var isBullet = item && item.parent && item.parent.name === 'BulletList';
                        if (task) {
                            var tm = task.getChild('TaskMarker');
                            if (tm && !lineActive) {
                                var checked = /x/i.test(doc.sliceString(tm.from, tm.to));
                                var end = tm.to;
                                if (doc.sliceString(end, end + 1) === ' ') end += 1;
                                add(from, end, Decoration.replace({ widget: new CheckboxWidget(checked, tm.from) }));
                                if (checked) add(end, doc.lineAt(from).to, mark('cm-task-done'));
                            } else {
                                add(from, to, mark('cm-list-mark'));
                            }
                        } else if (isBullet && !lineActive) {
                            add(from, to, Decoration.replace({ widget: new BulletWidget() }));
                        } else {
                            add(from, to, mark('cm-list-mark'));
                        }
                        break;
                    }
                    case 'HorizontalRule':
                        if (!active) {
                            addLine(from, 'cm-hr');
                            add(from, to, hide);
                        }
                        break;
                    case 'Link':
                    case 'Image': {
                        var linkMarks = node.node.getChildren('LinkMark');
                        var urlNode = node.node.getChild('URL');
                        if (!urlNode || linkMarks.length < 2) break;
                        var href = safeHref(doc.sliceString(urlNode.from, urlNode.to));
                        var textFrom = linkMarks[0].to, textTo = linkMarks[1].from;
                        if (name === 'Image') {
                            if (!active && href) {
                                add(from, to, Decoration.replace({
                                    widget: new ImageWidget(href, doc.sliceString(textFrom, textTo)),
                                }));
                            }
                            return false;
                        }
                        if (active) {
                            add(textFrom, textTo, mark('cm-link'));
                            add(linkMarks[1].from, to, mark('cm-formatting'));
                        } else {
                            add(from, textFrom, hide);
                            add(textFrom, textTo, href
                                ? Decoration.mark({ class: 'cm-link', attributes: { 'data-href': href, title: href } })
                                : mark('cm-link'));
                            add(textTo, to, hide);
                        }
                        break;
                    }
                    case 'URL':
                        if (node.node.parent && node.node.parent.name !== 'Link' && node.node.parent.name !== 'Image') {
                            var autoHref = safeHref(doc.sliceString(from, to));
                            if (autoHref) {
                                add(from, to, Decoration.mark({ class: 'cm-link', attributes: { 'data-href': autoHref } }));
                            }
                        }
                        break;
                    case 'Table': {
                        if (active) {
                            addLines(from, to, 'cm-table-source');
                            return false;
                        }
                        var first = doc.lineAt(from), last = doc.lineAt(to);
                        var lines = doc.sliceString(first.from, last.to).split('\n');
                        if (lines.length < 2) return false;
                        var aligns = splitTableRow(lines[1]).map(function (c) {
                            var l = c.charAt(0) === ':', r = c.charAt(c.length - 1) === ':';
                            return l && r ? 'center' : r ? 'right' : l ? 'left' : '';
                        });
                        var rows = [splitTableRow(lines[0])].concat(lines.slice(2).map(splitTableRow));
                        add(first.from, last.to, Decoration.replace({ widget: new TableWidget(rows, aligns), block: true }));
                        return false;
                    }
                }
            },
        });

        return Decoration.set(decos, true);
    }

    function livePreview(links) {
        return StateField.define({
            create: function (state) { return buildDecorations(state, links); },
            update: function (value, tr) {
                var focusChanged = tr.effects.some(function (e) { return e.is(setFocus); });
                if (tr.docChanged || tr.selection || focusChanged) return buildDecorations(tr.state, links);
                return value;
            },
            provide: function (field) { return EditorView.decorations.from(field); },
        });
    }

    // ------------------------------------------------------------- the editor

    function getCookie(name) {
        var match = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)');
        return match ? decodeURIComponent(match.pop()) : '';
    }

    function initEditor(root) {
        if (root.dataset.editorInit) return;
        root.dataset.editorInit = '1';

        var dataEl = root.querySelector('script[type="application/json"]');
        var data = dataEl ? JSON.parse(dataEl.textContent) : { body: '', links: {} };
        var form = root.querySelector('form');
        var titleInput = form.querySelector('.form-title-input');
        var mount = root.querySelector('.notes-cm-mount');
        var statusEl = root.querySelector('.notes-save-status');
        var saveUrl = form.dataset.saveUrl;

        var dirty = false, saving = false, timer = null;
        var view;

        function currentValues() {
            return { title: titleInput.value, body: view.state.doc.toString() };
        }

        function setStatus(text, cls) {
            statusEl.innerHTML = '';
            var span = el('span', cls);
            if (cls === 'notes-save-ok') span.appendChild(el('i', 'bi bi-check2'));
            span.appendChild(document.createTextNode((cls === 'notes-save-ok' ? ' ' : '') + text));
            statusEl.appendChild(span);
        }

        function save() {
            clearTimeout(timer);
            timer = null;
            if (!document.body.contains(root)) return Promise.resolve();
            if (saving) { dirty = true; return Promise.resolve(); }
            dirty = false;
            saving = true;
            setStatus('Speichert …', 'notes-save-pending');
            return htmx.ajax('POST', saveUrl, {
                source: form,
                target: statusEl,
                swap: 'innerHTML',
                values: currentValues(),
                headers: { 'X-Notes-Autosave': '1' },
            }).catch(function () {
                setStatus('Speichern fehlgeschlagen – wird erneut versucht', 'notes-save-error');
                dirty = true;
            }).then(function () {
                saving = false;
                if (!dirty && statusEl.querySelector('.notes-save-pending')) {
                    setStatus('Speichern fehlgeschlagen', 'notes-save-error');
                }
                if (dirty) scheduleSave(SAVE_DELAY_MS);
            });
        }

        function scheduleSave(delay) {
            dirty = true;
            setStatus('Ungespeichert', 'notes-save-pending');
            clearTimeout(timer);
            timer = setTimeout(save, delay);
        }

        function flush() {
            if (dirty || timer) return save();
            return Promise.resolve();
        }

        var theme = EditorView.theme({
            '.cm-content': { fontFamily: '"Inter", sans-serif', lineHeight: '1.6', padding: '0' },
            '.cm-line': { padding: '0' },
            '&.cm-focused': { outline: 'none' },
        });

        var state = EditorState.create({
            doc: data.body || '',
            extensions: [
                CM.history(),
                CM.drawSelection(),
                EditorView.lineWrapping,
                CM.markdown({ base: CM.markdownLanguage }),
                CM.keymap.of([].concat(CM.markdownKeymap, CM.defaultKeymap, CM.historyKeymap, [CM.indentWithTab])),
                CM.placeholder('Schreib los … (Markdown, $Formeln$, [[Verweise]])'),
                focusField,
                EditorView.focusChangeEffect.of(function (st, focusing) { return setFocus.of(focusing); }),
                livePreview(data.links || {}),
                theme,
                EditorView.updateListener.of(function (update) {
                    if (update.docChanged) scheduleSave(SAVE_DELAY_MS);
                    if (update.focusChanged && !update.view.hasFocus) flush();
                }),
                EditorView.domEventHandlers({
                    mousedown: function (event, v) {
                        var target = event.target;
                        var checkbox = target.closest('.cm-task-checkbox');
                        if (checkbox) {
                            event.preventDefault();
                            var pos = Number(checkbox.getAttribute('data-task-pos'));
                            var marker = v.state.doc.sliceString(pos, pos + 3);
                            var next = /x/i.test(marker) ? '[ ]' : '[x]';
                            v.dispatch({ changes: { from: pos, to: pos + 3, insert: next } });
                            return true;
                        }
                        var wiki = target.closest('[data-wikilink-url]');
                        if (wiki) {
                            event.preventDefault();
                            var wikiUrl = wiki.getAttribute('data-wikilink-url');
                            flush().then(function () {
                                htmx.ajax('GET', wikiUrl, { target: '#notes-editor-pane', swap: 'innerHTML' });
                            });
                            return true;
                        }
                        var link = target.closest('[data-href]');
                        if (link) {
                            event.preventDefault();
                            window.open(link.getAttribute('data-href'), '_blank', 'noopener');
                            return true;
                        }
                        return false;
                    },
                }),
            ],
        });

        view = new EditorView({ state: state, parent: mount });

        titleInput.addEventListener('input', function () { scheduleSave(SAVE_DELAY_MS * 2); });
        titleInput.addEventListener('change', function () { save(); });
        titleInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                view.focus();
                view.dispatch({ selection: { anchor: 0 } });
            }
        });
        form.addEventListener('submit', function (e) { e.preventDefault(); });

        // Save before the pane is replaced (switching notes) and before leaving the page.
        root._notesFlush = flush;
        root._notesBeacon = function () {
            if (!dirty && !timer) return;
            var fd = new FormData();
            var values = currentValues();
            fd.append('csrfmiddlewaretoken', getCookie('csrftoken'));
            fd.append('title', values.title);
            fd.append('body', values.body);
            navigator.sendBeacon(saveUrl, fd);
            dirty = false;
            clearTimeout(timer);
            timer = null;
        };
    }

    function currentEditors() {
        return document.querySelectorAll('.notes-editor[data-editor-init]');
    }

    document.addEventListener('htmx:beforeRequest', function (e) {
        var cfg = e.detail.requestConfig;
        if (cfg && cfg.headers && cfg.headers['X-Notes-Autosave']) return;
        currentEditors().forEach(function (root) { if (root._notesFlush) root._notesFlush(); });
    });

    window.addEventListener('pagehide', function () {
        currentEditors().forEach(function (root) { if (root._notesBeacon) root._notesBeacon(); });
    });

    htmx.onLoad(function (node) {
        if (!node.querySelectorAll) return;
        if (node.matches('.notes-editor')) initEditor(node);
        node.querySelectorAll('.notes-editor').forEach(initEditor);
    });
})();
