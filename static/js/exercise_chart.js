// Draws the training history of fitness/exercise_history.html.
(function () {
    var root = document.querySelector('.exercise-chart');
    if (!root) return;
    if (typeof Chart === 'undefined') {
        root.hidden = true;  // offline: the list below has all values
        return;
    }

    var DAY = 24 * 60 * 60 * 1000;
    var unit = root.dataset.unit;
    var points = JSON.parse(document.getElementById('exercise-chart-data').textContent).map(function (p) {
        return {x: Date.parse(p.day), y: p.value};  // midnight UTC
    });
    var first = points[0].x, last = points[points.length - 1].x;
    var pad = first === last ? DAY : 0;

    function date(ms, options) {
        return new Date(ms).toLocaleDateString('de-DE', Object.assign({timeZone: 'UTC'}, options));
    }
    function color(name) {
        return getComputedStyle(root).getPropertyValue(name).trim();
    }

    var chart = new Chart(root.querySelector('canvas'), {
        type: 'line',
        data: {datasets: [{
            data: points,
            borderWidth: 2,
            borderJoinStyle: 'round',
            pointRadius: points.length > 40 ? 0 : 4,
            pointHoverRadius: 6,
            pointBorderWidth: 2,
            pointHoverBorderWidth: 2,
            fill: 'origin',
            clip: false,  // the first and last point sit on the edge
        }]},
        options: {
            locale: 'de-DE',
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            layout: {padding: {top: 8, right: 8}},
            interaction: {mode: 'nearest', axis: 'x', intersect: false},
            plugins: {
                legend: {display: false},
                tooltip: {
                    backgroundColor: '#0b1220',
                    titleFont: {weight: '500'},
                    bodyFont: {weight: '600', size: 14},
                    padding: 10,
                    cornerRadius: 8,
                    displayColors: false,
                    callbacks: {
                        title: function (items) { return date(items[0].parsed.x, {weekday: 'short', day: 'numeric', month: 'long', year: 'numeric'}); },
                        label: function (item) { return item.parsed.y.toLocaleString('de-DE') + ' ' + unit; },
                    },
                },
            },
            scales: {
                x: {
                    type: 'linear',
                    min: first - pad,
                    max: last + pad,
                    grid: {display: false},
                    // Only label days with a workout, thinned out to what fits.
                    afterBuildTicks: function (axis) {
                        var every = Math.ceil(points.length / Math.max(2, Math.floor(axis.width / 80)));
                        axis.ticks = points.filter(function (p, i) { return (points.length - 1 - i) % every === 0; })
                            .map(function (p) { return {value: p.x}; });
                    },
                    ticks: {
                        autoSkip: true,
                        maxRotation: 0,
                        callback: function (value) {
                            return date(value, last - first > 300 * DAY
                                ? {month: 'short', year: '2-digit'}
                                : {day: 'numeric', month: 'short'});
                        },
                    },
                },
                y: {
                    beginAtZero: true,
                    border: {display: false},
                    ticks: {maxTicksLimit: 5, callback: function (value) { return value.toLocaleString('de-DE') + ' ' + unit; }},
                },
            },
        },
    });

    function applyTheme() {
        var line = color('--exercise-accent'), set = chart.data.datasets[0];
        set.borderColor = set.pointBackgroundColor = set.pointHoverBackgroundColor = line;
        set.pointBorderColor = set.pointHoverBorderColor = color('--surface');
        set.backgroundColor = line + '1a';
        chart.options.font = {family: 'Inter, sans-serif'};
        chart.options.scales.x.ticks.color = chart.options.scales.y.ticks.color = color('--pico-muted-color');
        chart.options.scales.y.grid.color = color('--sb-border');
        chart.update();
    }
    applyTheme();
    new MutationObserver(applyTheme).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
})();
