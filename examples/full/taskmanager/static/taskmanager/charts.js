// Draws Chart.js charts in the theme's colors. An element with x-data="chart" holds a Chart.js config
// as JSON in data-chart. A color in the config can name a theme color, with an opacity in percent:
// "--color-primary", "--color-base-content/25". The chart draws again when the theme or the config changes.
// JSON holds no functions, so a tooltip can list its lines per data point: options.plugins.tooltip.titles
// and .footers. The tooltip is the HTML card next to the chart (jinja2/charts/macros.html), not Chart.js's own.
(() => {
  const TOKEN = /^--color-[a-z0-9-]+(\/\d{1,3})?$/;
  const probe = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const charts = new Set();

  // The canvas turns any CSS color, oklch() included, into the RGB that Chart.js can blend.
  function color(token) {
    const [name, alpha] = token.split("/");
    probe.clearRect(0, 0, 1, 1);
    probe.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    probe.fillRect(0, 0, 1, 1);
    const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
    return `rgba(${r}, ${g}, ${b}, ${alpha === undefined ? 1 : alpha / 100})`;
  }

  // A theme length, such as --radius-field, in pixels.
  function length(name) {
    const root = getComputedStyle(document.documentElement);
    const value = root.getPropertyValue(name).trim();
    return parseFloat(value) * (value.endsWith("rem") ? parseFloat(root.fontSize) : 1) || 0;
  }

  function resolve(value) {
    if (typeof value === "string") return TOKEN.test(value) ? color(value) : value;
    if (Array.isArray(value)) return value.map(resolve);
    if (value && typeof value === "object") {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, resolve(item)]));
    }
    return value;
  }

  function tooltipLines(config) {
    const tooltip = config.options?.plugins?.tooltip;
    for (const [list, callback] of [["titles", "title"], ["footers", "footer"]]) {
      const lines = tooltip?.[list];
      if (lines) tooltip.callbacks = { ...tooltip.callbacks, [callback]: (items) => lines[items[0].dataIndex] };
    }
    return config;
  }

  // Fills in the card with what is under the pointer and puts it beside the column or point, level with the
  // top of the highest mark and inside the plot; a dashed reference line does not count. It opens to the left
  // in the right half.
  // On a horizontal chart it opens under the bar, over it in the lower half. A stacked column lists its top
  // series first, under its total.
  function tooltip({ chart, tooltip: state }) {
    const tip = chart.canvas.parentNode.parentNode.querySelector("[data-chart-tip]");
    if (!tip) return;
    if (state.opacity === 0) {
      tip.hidden = true;
      return;
    }
    const stacked = chart.options.scales.y?.stacked;
    const points = stacked ? [...state.dataPoints].reverse() : state.dataPoints;
    const total = points.reduce((sum, point) => sum + point.raw, 0);
    tip.querySelector("[data-title]").textContent = state.title.join(" ");
    tip.querySelector("[data-total]").textContent =
      stacked && points.length > 1 ? total.toLocaleString(chart.options.locale) : "";
    const row = tip.querySelector("template").content;
    tip.querySelector("[data-rows]").replaceChildren(
      ...points.map((point) => {
        const cells = row.cloneNode(true);
        const key = cells.querySelector("[data-key]");
        key.style.borderTopColor =
          chart.config.type === "line" ? point.dataset.borderColor : point.element.options.backgroundColor;
        if (point.dataset.borderDash?.length) key.style.borderTopStyle = "dotted";
        cells.querySelector("[data-label]").textContent = point.dataset.label;
        cells.querySelector("[data-value]").textContent = point.formattedValue;
        return cells;
      }),
    );
    const note = tip.querySelector("[data-note]");
    note.textContent = state.footer.join(" ");
    note.hidden = !note.textContent;
    tip.hidden = false;

    const { chartArea: area, width } = chart;
    const gap = 10;
    const marks = points.filter((point) => !point.dataset.borderDash?.length).map((point) => point.element);
    const mark = marks[0] ?? points[0].element;
    let x;
    let y;
    if (chart.options.indexAxis === "y") {
      x = area.left;
      y = mark.y + mark.height / 2 + gap / 2;
      if (mark.y > (area.top + area.bottom) / 2) y = mark.y - mark.height / 2 - gap / 2 - tip.offsetHeight;
    } else {
      const reach = (mark.width ?? 0) / 2 + gap;
      x = mark.x > (area.left + area.right) / 2 ? mark.x - reach - tip.offsetWidth : mark.x + reach;
      y = Math.min(...marks.map((each) => each.y)) - 16;
    }
    x = Math.max(0, Math.min(x, width - tip.offsetWidth));
    y = Math.max(0, Math.min(y, area.bottom - tip.offsetHeight));
    tip.style.translate = `${Math.round(x)}px ${Math.round(y)}px`;
  }

  function defaults() {
    const { defaults } = window.Chart;
    defaults.color = color("--color-base-content/60");
    defaults.borderColor = color("--color-base-content/10");
    defaults.font.family = getComputedStyle(document.body).fontFamily;
    defaults.font.size = 12;
    defaults.maintainAspectRatio = false;
    // Chart.js reads the keys of this object, so it keeps the object and sets the duration in it.
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) defaults.animation = false;
    else defaults.animation.duration = 400;
    defaults.interaction.mode = "index";
    defaults.interaction.intersect = false;
    // The template has the legend, as text.
    defaults.plugins.legend.display = false;
    Object.assign(defaults.plugins.tooltip, { enabled: false, external: tooltip });
    // The bars take the theme's field corners. Chart.js shrinks a radius that does not fit a narrow bar.
    defaults.elements.bar.borderRadius = length("--radius-field");
    defaults.elements.line.borderWidth = 2;
    defaults.elements.line.tension = 0.3;
    defaults.elements.point.radius = 0;
    defaults.elements.point.hoverRadius = 4;
    defaults.elements.arc.borderColor = color("--color-base-100");
    defaults.elements.arc.borderWidth = 2;
    defaults.scale.grid.drawTicks = false;
    defaults.scale.border = { display: false };
    defaults.scale.ticks.padding = 8;
  }

  // Alpine would wrap a chart kept on the component in a proxy, which Chart.js cannot draw with.
  function mount(root) {
    let chart = null;
    let drawn = null;
    const draw = () => {
      chart?.destroy();
      root.replaceChildren(document.createElement("canvas"));
      drawn = root.dataset.chart;
      defaults();
      chart = new window.Chart(root.firstChild, tooltipLines(resolve(JSON.parse(drawn))));
    };
    // A morph of the page can change the config or drop the canvas.
    const observer = new MutationObserver(() => {
      if (root.dataset.chart !== drawn || !root.firstChild) draw();
    });
    observer.observe(root, { attributes: true, attributeFilter: ["data-chart"], childList: true });
    const entry = { draw };
    charts.add(entry);
    draw();
    return () => {
      observer.disconnect();
      charts.delete(entry);
      chart?.destroy();
    };
  }

  const redraw = () => charts.forEach((entry) => entry.draw());
  new MutationObserver(redraw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redraw);

  document.addEventListener("alpine:init", () => {
    window.Alpine.data("chart", () => ({
      init() {
        this.unmount = mount(this.$el);
      },
      destroy() {
        this.unmount();
      },
    }));
  });
})();
