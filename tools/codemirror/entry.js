// Re-exports the CodeMirror 6 pieces the notes editor uses as one global
// (`window.CM`), so static/js/notes_editor.js can stay a plain script.
export { EditorState, StateField, StateEffect } from "@codemirror/state";
export { EditorView, Decoration, WidgetType, keymap, placeholder, drawSelection } from "@codemirror/view";
export { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
export { syntaxTree, ensureSyntaxTree } from "@codemirror/language";
export { markdown, markdownLanguage, markdownKeymap } from "@codemirror/lang-markdown";
