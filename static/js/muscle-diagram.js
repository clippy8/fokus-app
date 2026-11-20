(function () {
    function applyDiagram(diagram) {
        var primary = (diagram.dataset.primary || "").split(",").filter(Boolean);
        var secondary = (diagram.dataset.secondary || "").split(",").filter(Boolean);
        diagram.querySelectorAll("[data-muscle]").forEach(function (el) {
            var code = el.dataset.muscle;
            el.classList.remove("primary", "secondary");
            if (primary.indexOf(code) !== -1) {
                el.classList.add("primary");
            } else if (secondary.indexOf(code) !== -1) {
                el.classList.add("secondary");
            }
        });
    }

    function initAll() {
        document.querySelectorAll(".muscle-diagram").forEach(function (diagram) {
            diagram.__applyMuscleDiagram = function () {
                applyDiagram(diagram);
            };
            applyDiagram(diagram);
        });
    }

    document.addEventListener("DOMContentLoaded", initAll);
})();
