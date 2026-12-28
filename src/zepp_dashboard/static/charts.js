// Shared helpers for the dashboard pages; each page loads Chart.js before this file.
const charts = {};
let activeRequest = null;

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function clearChart(id) {
  charts[id]?.destroy();
  delete charts[id];
}

function formatTime(timestamp) {
  return new Date(timestamp * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatDuration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = String(Math.floor(seconds % 3600 / 60)).padStart(hours ? 2 : 1, "0");
  const rest = String(Math.floor(seconds % 60)).padStart(2, "0");
  return hours ? `${hours}:${minutes}:${rest}` : `${minutes}:${rest}`;
}

// Tiles are { label, value, unit }; a missing value shows as a dash.
function renderTiles(id, tiles) {
  document.getElementById(id).replaceChildren(...tiles.map(({ label, value, unit = "" }) => {
    const tile = document.createElement("div");
    tile.className = "card";
    tile.innerHTML = `<div class="tile-label"></div><div class="tile-value"><span></span> <span class="tile-unit"></span></div>`;
    const hasValue = value !== null && value !== undefined;
    tile.querySelector(".tile-label").textContent = label;
    tile.querySelector(".tile-value span").textContent = hasValue ? value.toLocaleString() : "–";
    tile.querySelector(".tile-unit").textContent = hasValue ? unit : "";
    return tile;
  }));
}

// Adds an empty chart card per { key, title } to a container.
function addChartCards(container, specs) {
  container.append(...specs.map(({ key, title }) => {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<h2></h2><div class="chart"><canvas id="${key}"></canvas></div>`;
    card.querySelector("h2").textContent = title;
    return card;
  }));
}

// Each series is { values, label, color, reference }. Several bar series are stacked, several series
// get a legend, and a reference series is a dashed line to compare with. onSelect gets a clicked label.
function renderChart(id, type, labels, series, onSelect) {
  clearChart(id);
  const stacked = type === "bar" && series.length > 1;
  const grid = cssVar("--grid");
  const text = cssVar("--text-secondary");
  charts[id] = new Chart(document.getElementById(id), {
    type,
    data: {
      labels,
      datasets: series.map(({ values, label, color = "--series-1", reference }) => ({
        label,
        data: values,
        backgroundColor: cssVar(color),
        // Stacked segments are separated by a gap in the card's color.
        borderColor: cssVar(stacked ? "--surface-1" : color),
        borderWidth: stacked ? { top: 2 } : reference ? 1 : 2,
        borderDash: reference ? [4, 4] : [],
        borderRadius: 4,
        maxBarThickness: 24,
        pointRadius: type === "line" && !reference && values.filter(value => value !== undefined).length <= 31 ? 3 : 0,
        pointHoverRadius: 5,
        spanGaps: true,
        tension: 0.2,
      })),
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      onClick: (event, [element]) => element && onSelect?.(labels[element.index]),
      onHover: (event, [element]) => { event.native.target.style.cursor = element && onSelect ? "pointer" : ""; },
      plugins: { legend: { display: series.length > 1, labels: { color: text, boxWidth: 12, boxHeight: 12 } } },
      scales: {
        x: { stacked, grid: { display: false }, ticks: { color: text, maxTicksLimit: 8, maxRotation: 0 } },
        y: { stacked, grid: { color: grid }, border: { display: false }, ticks: { color: text } },
      },
    },
  });
}

// Charts on a shared time axis: a crosshair follows the pointer in all of them, and bands shade periods.
let hoverTime = null;
const timeline = {
  id: "timeline",
  beforeDatasetsDraw({ ctx, chartArea, scales }, _, { bands = [] }) {
    ctx.save();
    ctx.globalAlpha = 0.15;
    for (const { start, end, color } of bands) {
      const left = scales.x.getPixelForValue(Math.max(start, scales.x.min));
      const right = scales.x.getPixelForValue(Math.min(end, scales.x.max));
      ctx.fillStyle = cssVar(color);
      ctx.fillRect(left, chartArea.top, right - left, chartArea.height);
    }
    ctx.restore();
  },
  afterEvent(chart, { event }) {
    const inside = event.type !== "mouseout" && chart.isPointInArea(event);
    hoverTime = inside ? chart.scales.x.getValueForPixel(event.x) : null;
    for (const other of Object.values(charts)) if (other !== chart && other.options.plugins.timeline) other.draw();
  },
  afterDatasetsDraw({ ctx, chartArea, scales }) {
    if (hoverTime === null) return;
    const x = scales.x.getPixelForValue(hoverTime);
    ctx.save();
    ctx.strokeStyle = cssVar("--text-secondary");
    ctx.beginPath();
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.stroke();
    ctx.restore();
  },
};

// Each series is { points: [{ x, y }], label, color }; `axis` is { start, end, ticks, format, bands }.
// Lines break where points are more than `gap` seconds apart. `categories` turns points into spans,
// { x: [start, end], y: category, color, label }.
function renderTimeChart(id, type, series, axis, { gap = 300, categories } = {}) {
  clearChart(id);
  const text = cssVar("--text-secondary");
  const dots = type === "scatter";
  charts[id] = new Chart(document.getElementById(id), {
    type,
    plugins: [timeline],
    data: {
      datasets: series.map(({ points, label, color = "--series-1" }) => ({
        label,
        data: points,
        backgroundColor: categories ? points.map(point => cssVar(point.color)) : cssVar(color),
        borderColor: cssVar(color),
        borderWidth: type === "line" ? 1.5 : 0,
        borderSkipped: false,
        barPercentage: categories ? 1 : 0.9,
        categoryPercentage: 1,
        pointRadius: dots ? 2.5 : 0,
        pointHoverRadius: 4,
        spanGaps: gap,
      })),
    },
    options: {
      indexAxis: categories ? "y" : "x",
      maintainAspectRatio: false,
      animation: false,
      interaction: categories ? { mode: "nearest", intersect: true } : { mode: "nearest", axis: "x", intersect: false },
      plugins: {
        timeline: { bands: axis.bands },
        legend: { display: series.length > 1, labels: { color: text, boxWidth: 12, boxHeight: 12 } },
        tooltip: {
          callbacks: {
            title: ([item]) => item && (categories ? item.raw.label : axis.format(item.parsed.x)),
            label: item => categories
              ? `${axis.format(item.raw.x[0])} – ${axis.format(item.raw.x[1])}`
              : [item.dataset.label, item.formattedValue.replace(/^\(.*, (.*)\)$/, "$1")].filter(Boolean).join(": "),
          },
        },
      },
      scales: {
        x: {
          type: "linear",
          min: axis.start,
          max: axis.end,
          // Bar charts would otherwise pad the axis and no longer line up with the rest.
          offset: false,
          grid: { display: false },
          afterBuildTicks: scale => { scale.ticks = axis.ticks.map(value => ({ value })); },
          ticks: { color: text, maxRotation: 0, callback: axis.format },
        },
        y: {
          ...(categories && { type: "category", labels: categories }),
          grid: { color: cssVar("--grid") },
          border: { display: false },
          ticks: { color: text, maxTicksLimit: 6 },
          // One width for all charts keeps their time axes aligned.
          afterFit: scale => { scale.width = 56; },
        },
      },
    },
  });
}

// Returns the parsed JSON, or null after showing the error on the page.
// A new request replaces an unfinished one, whose caller also gets null.
async function fetchJson(url) {
  activeRequest?.abort();
  const request = activeRequest = new AbortController();
  const main = document.querySelector("main");
  const error = document.getElementById("error");
  main.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(url, { signal: request.signal });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error);
    error.hidden = true;
    return body;
  } catch (failure) {
    if (request.signal.aborted) return null;
    // fetch() itself only fails with a TypeError, when there is no server to answer.
    const reason = failure instanceof TypeError ? "The dashboard isn't running." : failure.message;
    error.textContent = `Could not load data: ${reason}`;
    error.hidden = false;
    return null;
  } finally {
    if (request === activeRequest) main.removeAttribute("aria-busy");
  }
}
