// Shared helpers for the dashboard pages; each page loads Chart.js before this file.
const charts = {};
let activeRequest = null;

// The theme follows the system until the button picks the other one; picking the system's again undoes that.
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

function updateTheme() {
  const theme = localStorage.getItem("theme") ?? (systemDark.matches ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  window.dispatchEvent(new Event("themechange"));
}

function toggleTheme() {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  if (theme === (systemDark.matches ? "dark" : "light")) localStorage.removeItem("theme");
  else localStorage.setItem("theme", theme);
  updateTheme();
}

updateTheme();
systemDark.addEventListener("change", updateTheme);
// Another open tab picked a theme.
window.addEventListener("storage", updateTheme);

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

function formatDay(day) {
  return new Date(`${day}T00:00`).toLocaleDateString([], { day: "numeric", month: "short" });
}

// Every third full hour in local time.
function hourTicks(start, end) {
  const ticks = [];
  const time = new Date(start * 1000);
  time.setMinutes(0, 0, 0);
  for (; time.getTime() / 1000 <= end; time.setHours(time.getHours() + 1)) {
    if (time.getTime() / 1000 >= start && time.getHours() % 3 === 0) ticks.push(time.getTime() / 1000);
  }
  return ticks;
}

// A trend line scaled to its own values, for the bottom of a tile.
function sparkline(values) {
  const low = Math.min(...values);
  const range = Math.max(...values) - low || 1;
  const points = values.map((value, index) => `${index / (values.length - 1) * 100},${30 - (value - low) / range * 26}`).join(" ");
  return `<svg viewBox="0 0 100 34" preserveAspectRatio="none" aria-hidden="true">
    <polygon points="0,34 ${points} 100,34" fill="currentColor" opacity="0.15"/>
    <polyline points="${points}" fill="none" stroke="currentColor" vector-effect="non-scaling-stroke"/>
  </svg>`;
}

// A half circle filled to a value from 0 to 100.
function gauge(value) {
  const arc = `d="M12 52 A40 40 0 0 1 92 52" fill="none" stroke-width="13" pathLength="100"`;
  return `<svg viewBox="0 0 104 54" aria-hidden="true">
    <path ${arc} stroke="var(--track)"/>
    <path ${arc} stroke="currentColor" stroke-dasharray="${value} 200"/>
  </svg>`;
}

// Tiles are { label, note, value, unit, color, trend, isGauge }; a missing value shows as a dash.
// `trend` lists values for a sparkline, `isGauge` draws a 0-100 value as a gauge.
function renderTiles(id, tiles) {
  document.getElementById(id).replaceChildren(...tiles.map(({ label, note = "", value, unit = "", color, trend, isGauge }) => {
    const tile = document.createElement("div");
    const hasValue = value !== null && value !== undefined;
    tile.className = `card tile ${isGauge ? "gauge" : trend ? "trend" : ""}`;
    tile.innerHTML = `<h2><span></span><span class="muted"></span></h2>
      <div class="figure">
        ${isGauge ? gauge(hasValue ? value : 0) : ""}
        <div class="tile-value"><span></span> <span class="tile-unit"></span></div>
        ${trend?.length > 1 ? sparkline(trend) : ""}
      </div>`;
    const [name, day] = tile.querySelectorAll("h2 span");
    name.textContent = label;
    day.textContent = note;
    if (hasValue && color) tile.querySelector(".figure").style.color = `var(${color})`;
    tile.querySelector(".tile-value span").textContent = hasValue ? value.toLocaleString() : "–";
    tile.querySelector(".tile-unit").textContent = hasValue ? unit : "";
    return tile;
  }));
}

// Adds an empty chart card per { key, title, tall } to a container.
function addChartCards(container, specs) {
  container.append(...specs.map(({ key, title, tall }) => {
    const card = document.createElement("div");
    card.className = `card ${tall ? "tall" : ""}`;
    card.innerHTML = `<h2></h2><div class="chart"><canvas id="${key}"></canvas></div>`;
    card.querySelector("h2").textContent = title;
    return card;
  }));
}

// The middle two thirds of the values, or null when there are too few to call anything usual.
const USUAL_RANGE_MIN_VALUES = 14;
function usualRange(values) {
  const sorted = values.filter(value => value !== undefined).sort((a, b) => a - b);
  if (sorted.length < USUAL_RANGE_MIN_VALUES) return null;
  return [1 / 6, 5 / 6].map(share => {
    const position = share * (sorted.length - 1);
    const below = sorted[Math.floor(position)];
    return below + (sorted[Math.ceil(position)] - below) * (position % 1);
  });
}

const usualRangeBand = {
  id: "usualRange",
  beforeDatasetsDraw({ ctx, chartArea, scales }, _, { range }) {
    if (!range) return;
    const [bottom, top] = range.map(value => scales.y.getPixelForValue(value));
    ctx.save();
    ctx.fillStyle = cssVar("--usual-range");
    ctx.fillRect(chartArea.left, top, chartArea.width, bottom - top);
    ctx.restore();
  },
};

// Chart.js draws on a canvas, so it needs the page's font and the theme's current colors.
function applyTheme() {
  const text = cssVar("--text-secondary");
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 11;
  Chart.defaults.color = text;
  Chart.defaults.animation = false;
  Chart.defaults.maintainAspectRatio = false;
  Object.assign(Chart.defaults.plugins.legend, { position: "bottom", align: "start" });
  Object.assign(Chart.defaults.plugins.legend.labels, { boxWidth: 14, boxHeight: 3 });
  Object.assign(Chart.defaults.plugins.tooltip, {
    backgroundColor: cssVar("--surface-0"),
    borderColor: cssVar("--border"),
    borderWidth: 1,
    cornerRadius: 2,
    titleColor: text,
    bodyColor: cssVar("--text-primary"),
  });
}

// A chart with one value per day. Each series is { values, label, color, reference, fill }. Several bar
// series are stacked, several series get a legend, and a reference series is a thin line to compare with,
// with `fill` shading the area to the series before it. `usual` shades the usual range of the first
// series. onSelect gets a clicked day.
function renderChart(id, type, days, series, { onSelect, usual } = {}) {
  clearChart(id);
  applyTheme();
  const stacked = type === "bar" && series.length > 1;
  charts[id] = new Chart(document.getElementById(id), {
    type,
    plugins: [usualRangeBand],
    data: {
      labels: days,
      datasets: series.map(({ values, label, color = "--blue", reference, fill }) => ({
        label,
        data: values,
        backgroundColor: cssVar(color) + (fill ? "24" : ""),
        // Stacked segments are separated by a gap in the card's color.
        borderColor: cssVar(stacked ? "--surface-1" : color),
        borderWidth: stacked ? { top: 1 } : type === "bar" ? 0 : reference ? 1 : 1.5,
        borderRadius: 1,
        maxBarThickness: 24,
        fill: fill ? "-1" : false,
        pointRadius: type === "line" && !reference && values.filter(value => value !== undefined).length <= 31 ? 2 : 0,
        pointBackgroundColor: cssVar(color),
        pointHoverRadius: 4,
        spanGaps: true,
      })),
    },
    options: {
      interaction: { mode: "index", intersect: false },
      onClick: (event, [element]) => element && onSelect?.(days[element.index]),
      onHover: (event, [element]) => { event.native.target.style.cursor = element && onSelect ? "pointer" : ""; },
      plugins: {
        usualRange: { range: usual ? usualRange(series[0].values) : null },
        legend: { display: series.length > 1 },
        tooltip: { callbacks: { title: ([item]) => item && formatDay(item.label) } },
      },
      scales: {
        x: {
          stacked,
          grid: { display: false },
          ticks: { maxTicksLimit: 6, maxRotation: 0, callback: index => formatDay(days[index]) },
        },
        y: { stacked, grid: { color: cssVar("--grid") }, border: { display: false }, ticks: { maxTicksLimit: 6 } },
      },
    },
  });
}

const STAGES = {
  awake: { label: "Awake", color: "--orange" },
  rem: { label: "REM", color: "--sleep-rem" },
  light: { label: "Light", color: "--sleep-light" },
  deep: { label: "Deep", color: "--sleep-deep" },
};

// The number of the heart rate zone for the zones' lower bounds.
function zoneOf(bpm, bounds) {
  return bounds.findLastIndex(bound => bpm >= bound);
}

// Colors a chart by height: each zone's color from its lower bound up to the next one.
function zoneGradient({ ctx, chartArea, scales }, bounds) {
  if (!chartArea) return undefined;
  const { top, bottom, height } = chartArea;
  const gradient = ctx.createLinearGradient(0, bottom, 0, top);
  const position = bpm => Math.min(Math.max((bottom - scales.y.getPixelForValue(bpm)) / height, 0), 1);
  bounds.forEach((bound, zone) => {
    const color = cssVar(`--zone-${zone}`);
    gradient.addColorStop(position(bound), color);
    gradient.addColorStop(zone + 1 < bounds.length ? position(bounds[zone + 1]) : 1, color);
  });
  return gradient;
}

// Shades the zones behind the line and names them in the right margin.
function drawZones(chart, bounds) {
  const { ctx, chartArea, scales } = chart;
  ctx.save();
  ctx.globalAlpha = Number(cssVar("--zone-shade"));
  ctx.fillStyle = zoneGradient(chart, bounds);
  ctx.fillRect(chartArea.left, chartArea.top, chartArea.width, chartArea.height);
  ctx.globalAlpha = 1;
  ctx.fillStyle = cssVar("--text-secondary");
  ctx.font = `10px ${Chart.defaults.font.family}`;
  ctx.textBaseline = "middle";
  bounds.forEach((bound, zone) => {
    const low = Math.min(scales.y.getPixelForValue(bound), chartArea.bottom);
    const high = zone + 1 < bounds.length ? Math.max(scales.y.getPixelForValue(bounds[zone + 1]), chartArea.top) : chartArea.top;
    if (low - high >= 9) ctx.fillText(`Z${zone}`, chartArea.right + 6, (low + high) / 2);
  });
  ctx.restore();
}

// Charts on a shared time axis: a crosshair follows the pointer in all of them, and bands shade periods.
let hoverTime = null;
const timeline = {
  id: "timeline",
  beforeDatasetsDraw(chart, _, { bands = [], zoneBounds }) {
    const { ctx, chartArea, scales } = chart;
    if (zoneBounds) drawZones(chart, zoneBounds);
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
// { x: [start, end], y: category, color, label }. `zoneBounds`, the lower bound of each heart rate zone,
// colors the line and background by zone.
function renderTimeChart(id, type, series, axis, { gap = 300, categories, zoneBounds, legend = series.length > 1 } = {}) {
  clearChart(id);
  applyTheme();
  const dots = type === "scatter";
  const zoneColor = ({ chart }) => zoneGradient(chart, zoneBounds);
  charts[id] = new Chart(document.getElementById(id), {
    type,
    plugins: [timeline],
    data: {
      datasets: series.map(({ points, label, color = "--blue" }) => ({
        label,
        data: points,
        backgroundColor: zoneBounds ? zoneColor : categories ? points.map(point => cssVar(point.color)) : cssVar(color),
        borderColor: zoneBounds ? zoneColor : cssVar(color),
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
      // Room for the zone names; the same in all charts to keep their time axes aligned.
      layout: { padding: { right: 24 } },
      indexAxis: categories ? "y" : "x",
      interaction: categories ? { mode: "nearest", intersect: true } : { mode: "nearest", axis: "x", intersect: false },
      plugins: {
        timeline: { bands: axis.bands, zoneBounds },
        legend: { display: legend },
        tooltip: {
          callbacks: {
            title: ([item]) => item && (categories ? item.raw.label : axis.format(item.parsed.x)),
            ...(zoneBounds && {
              labelColor: ({ parsed }) => {
                const color = cssVar(`--zone-${zoneOf(parsed.y, zoneBounds)}`);
                return { backgroundColor: color, borderColor: color };
              },
            }),
            label: item => categories
              ? `${axis.format(item.raw.x[0])} – ${axis.format(item.raw.x[1])}`
              : zoneBounds ? `${item.parsed.y} · Z${zoneOf(item.parsed.y, zoneBounds)}`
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
          ticks: { maxRotation: 0, callback: axis.format },
        },
        y: {
          ...(categories && { type: "category", labels: categories }),
          grid: { color: cssVar("--grid") },
          border: { display: false },
          ticks: { maxTicksLimit: 6 },
          // One width for all charts keeps their time axes aligned.
          afterFit: scale => { scale.width = 44; },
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
