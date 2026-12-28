// Draws the balance history of finanzen/_balance_chart.html.
(function () {
    var root = document.querySelector('.balance-chart');
    if (!root) return;
    var canvas = root.querySelector('canvas');
    if (typeof Chart === 'undefined') {
        canvas.parentNode.hidden = true;  // offline: the table is still there
        root.querySelector('.finance-periods').hidden = true;
        root.querySelector('details').open = true;
        return;
    }

    var DAY = 24 * 60 * 60 * 1000;
    var points = JSON.parse(document.getElementById('balance-chart-data').textContent).map(function (p) {
        return {x: Date.parse(p.day), y: p.balance, parts: p.parts};  // midnight UTC
    });
    var first = points[0], last = points[points.length - 1];

    function euro(value, digits) {
        return value.toLocaleString('de-DE', {
            style: 'currency', currency: 'EUR', minimumFractionDigits: digits, maximumFractionDigits: digits,
        });
    }
    function date(ms, options) {
        return new Date(ms).toLocaleDateString('de-DE', Object.assign({timeZone: 'UTC'}, options));
    }
    function color(name) {
        return getComputedStyle(root).getPropertyValue(name).trim();
    }

    // The points since then, beginning with the balance that held at that time.
    function since(start) {
        if (start <= first.x) return points;
        var before = points.filter(function (p) { return p.x <= start; }).pop();
        return [{x: start, y: before.y, parts: before.parts}].concat(
            points.filter(function (p) { return p.x > start; })
        );
    }

    var crosshair = {
        id: 'crosshair',
        beforeDatasetsDraw: function (chart) {
            var active = chart.tooltip && chart.tooltip.getActiveElements();
            if (!active || !active.length) return;
            var ctx = chart.ctx, x = active[0].element.x;
            ctx.save();
            ctx.strokeStyle = color('--pico-muted-color');
            ctx.globalAlpha = 0.5;
            ctx.beginPath();
            ctx.moveTo(x, chart.chartArea.top);
            ctx.lineTo(x, chart.chartArea.bottom);
            ctx.stroke();
            ctx.restore();
        },
    };

    // Ticks on the first of a month, or evenly spread days for short periods.
    function setTicks(axis) {
        var ticks = [], span = axis.max - axis.min, count = Math.max(2, Math.min(7, Math.round(axis.width / (axis.width < 400 ? 50 : 90))));
        if (span < 70 * DAY) {
            var days = Math.max(1, Math.ceil(span / DAY / count));
            for (var x = axis.max; x >= axis.min; x -= days * DAY) ticks.unshift({value: x});
        } else {
            var step = [1, 2, 3, 6, 12, 24, 60].find(function (n) { return span / (30.4 * DAY) / n <= count + 0.2; }) || 120;
            var month = new Date(axis.min);
            month = new Date(Date.UTC(month.getUTCFullYear(), 0, 1));
            while (month.getTime() <= axis.max) {
                if (month.getTime() >= axis.min) ticks.push({value: month.getTime()});
                month.setUTCMonth(month.getUTCMonth() + step);
            }
        }
        axis.ticks = ticks;
    }

    var chart = new Chart(canvas, {
        type: 'line',
        data: {datasets: [{
            data: points,
            stepped: 'before',  // a balance holds until the next booking
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 5,
            pointHoverBorderWidth: 2,
            fill: 'origin',
        }]},
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: {mode: 'nearest', axis: 'x', intersect: false},
            plugins: {
                legend: {display: false},
                tooltip: {
                    backgroundColor: '#0b1220',
                    titleFont: {weight: '500'},
                    bodyFont: {weight: '600'},
                    footerFont: {weight: '400'},
                    padding: 10,
                    cornerRadius: 8,
                    displayColors: false,
                    callbacks: {
                        title: function (items) { return date(items[0].parsed.x, {day: 'numeric', month: 'long', year: 'numeric'}); },
                        label: function (item) { return euro(item.parsed.y, 2); },
                        footer: function (items) {
                            return items[0].raw.parts.map(function (part) { return part[0] + ': ' + euro(part[1], 2); });
                        },
                    },
                },
            },
            scales: {
                x: {
                    type: 'linear',
                    grid: {display: false},
                    afterBuildTicks: setTicks,
                    ticks: {
                        autoSkip: false,
                        maxRotation: 0,
                        callback: function (value) {
                            return this.max - this.min < 70 * DAY
                                ? date(value, {day: 'numeric', month: 'numeric'})
                                : date(value, {month: 'short', year: '2-digit'});
                        },
                    },
                },
                y: {
                    beginAtZero: true,
                    border: {display: false},
                    ticks: {maxTicksLimit: 6, callback: function (value) { return euro(value, 0); }},
                },
            },
        },
        plugins: [crosshair],
    });

    function applyTheme() {
        var line = color('--chart-line'), set = chart.data.datasets[0];
        set.borderColor = set.pointHoverBackgroundColor = line;
        set.pointHoverBorderColor = color('--surface');
        set.backgroundColor = line + '1a';
        chart.options.font = {family: 'Inter, sans-serif'};
        chart.options.scales.x.ticks.color = chart.options.scales.y.ticks.color = color('--pico-muted-color');
        chart.options.scales.y.grid.color = color('--sb-border');
        chart.update();
    }

    var buttons = root.querySelectorAll('[data-months]');
    var change = root.querySelector('.balance-chart-change');
    function startOf(months) {
        if (!months) return first.x;
        var start = new Date(last.x), day = start.getUTCDate();
        start.setUTCMonth(start.getUTCMonth() - months);
        if (start.getUTCDate() !== day) start.setUTCDate(0);  // 31 March − 1 month = 28 February
        return start.getTime();
    }
    function show(months) {
        var data = since(startOf(months));
        var difference = Math.round((last.y - data[0].y) * 100) / 100;
        chart.data.datasets[0].data = data;
        chart.options.scales.x.min = data[0].x;
        chart.options.scales.x.max = last.x;
        chart.update();
        var amount = document.createElement('strong');
        amount.className = difference > 0 ? 'depot-gain' : difference < 0 ? 'depot-loss' : '';
        amount.textContent = (difference > 0 ? '+' : '') + euro(difference, 2);
        change.replaceChildren(amount, ' seit ' + date(data[0].x, {day: '2-digit', month: '2-digit', year: 'numeric'}));
        buttons.forEach(function (button) {
            button.setAttribute('aria-pressed', String(Number(button.dataset.months) === months));
        });
    }
    buttons.forEach(function (button) {
        var months = Number(button.dataset.months);
        // Periods longer than the history would show the same as "Gesamt".
        button.hidden = months > 0 && startOf(months) <= first.x;
        button.addEventListener('click', function () { show(months); });
    });

    applyTheme();
    show(startOf(12) > first.x ? 12 : 0);
    new MutationObserver(applyTheme).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
})();
