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

function isoDay(date) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(part => String(part).padStart(2, "0")).join("-");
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

const usualRangeLines = {
  id: "usualRange",
  beforeDatasetsDraw({ ctx, chartArea, scales }, _, { range }) {
    if (!range) return;
    ctx.save();
    ctx.strokeStyle = cssVar("--text-secondary");
    ctx.setLineDash([2, 4]);
    for (const value of range) {
      const y = scales.y.getPixelForValue(value);
      ctx.beginPath();
      ctx.moveTo(chartArea.left, y);
      ctx.lineTo(chartArea.right, y);
      ctx.stroke();
    }
    ctx.restore();
  },
};

// Shades the background by rating. The limits can differ by day, so each day's column is drawn on its own,
// on whole pixels to leave no seams.
const ratingBackground = {
  id: "ratingBackground",
  beforeDatasetsDraw({ ctx, chartArea, scales }, _, { bandsByDay }) {
    if (!bandsByDay) return;
    const { left, right, top, bottom } = chartArea;
    const edge = index => {
      const middle = (scales.x.getPixelForValue(index - 1) + scales.x.getPixelForValue(index)) / 2;
      return Math.round(index === 0 ? left : index === bandsByDay.length ? right : middle);
    };
    const height = value => Math.min(Math.max(scales.y.getPixelForValue(value), top), bottom);
    ctx.save();
    ctx.globalAlpha = Number(cssVar("--zone-shade"));
    bandsByDay.forEach((bands, day) => bands?.forEach(([lowest, color], index) => {
      const lower = index === 0 ? bottom : height(lowest);
      const upper = index + 1 < bands.length ? height(bands[index + 1][0]) : top;
      ctx.fillStyle = cssVar(color);
      ctx.fillRect(edge(day), upper, edge(day + 1) - edge(day), lower - upper);
    }));
    ctx.restore();
  },
};

// Bars stand close together, so their numbers are short: 8.94 becomes 8.9 and 11170 becomes 11k.
function shortNumber(value) {
  if (value >= 1000) return `${shortNumber(value / 1000)}k`;
  return String(value < 10 ? Math.round(value * 10) / 10 : Math.round(value));
}

// Whether a chart's days are too close together for level numbers.
const isCrowded = chart => chart.width / chart.data.labels.length < 16;

// Writes each day's value above its point or bar, turned upwards when days are close together. If another
// number is in the way, a point's goes below it. If that doesn't help, the later day keeps its number. A
// number that would cover a neighboring bar is left out.
const valueLabels = {
  id: "valueLabels",
  afterDatasetsDraw(chart, _, { values, colors }) {
    const top = chart.getSortedVisibleDatasetMetas().at(-1);
    if (!colors || !top) return;
    const { ctx } = chart;
    const isBar = chart.config.type === "bar";
    const turned = isCrowded(chart);
    ctx.save();
    ctx.font = `600 ${isBar || turned ? 9 : 10}px ${Chart.defaults.font.family}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const labels = [];
    for (let index = values.length - 1; index >= 0; index--) {
      if (values[index] === undefined) continue;
      const point = top.data[index];
      const text = isBar ? shortNumber(values[index]) : String(values[index]);
      const halfLength = ctx.measureText(text).width / 2 + (isBar ? 0 : 1);
      const halfLine = isBar ? 4 : 5;
      const [halfWidth, halfHeight] = turned ? [3, halfLength] : [halfLength, halfLine];
      const distance = halfHeight + (isBar ? 4 : 6);
      const x = Math.min(point.x, chart.width - halfWidth);
      const isFree = y =>
        !labels.some(other => Math.abs(other.x - x) < other.halfWidth + halfWidth && Math.abs(other.y - y) < other.halfHeight + halfHeight)
        && !(isBar && top.data.some(bar =>
          bar !== point && Math.abs(bar.x - x) < bar.width / 2 + halfWidth && bar.y < y + halfHeight));
      const y = (isBar ? [point.y - distance] : [point.y - distance, point.y + distance]).find(isFree);
      if (y !== undefined) labels.push({ text, x, y, halfWidth, halfHeight, color: colors[index] });
    }
    const write = (method, { text, x, y }) => {
      ctx.save();
      ctx.translate(x, y);
      if (turned) ctx.rotate(-Math.PI / 2);
      ctx[method](text, 0, 0);
      ctx.restore();
    };
    // An outline in the card's color keeps the numbers readable on top of the line. All outlines come first,
    // so that none covers a number.
    ctx.lineWidth = turned ? 2 : 3;
    ctx.lineJoin = "round";
    ctx.strokeStyle = cssVar("--surface-1");
    for (const label of labels) write("strokeText", label);
    for (const label of labels) {
      ctx.fillStyle = label.color;
      write("fillText", label);
    }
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

// A chart with one value per day. Each series is { values, label, color }. Several series are stacked bars
// with a legend. `usual` marks the usual range of the first series. onSelect gets a clicked day.
// `rating` has one entry per day in each of its lists: `values` are written into the chart, `colors` are for
// those numbers and for points and unstacked bars, and `bandsByDay` shades the background with
// [lowest value, color] bands. A missing color is grey.
function renderChart(id, type, days, series, { onSelect, usual, rating = {} } = {}) {
  clearChart(id);
  applyTheme();
  const stacked = type === "bar" && series.length > 1;
  const labelColors = rating.colors?.map(color => cssVar(color ?? "--text-secondary"));
  const shown = series[0].values.filter(value => value != null);
  const lowest = Math.min(...shown);
  const nearZero = lowest >= 0 && lowest < 0.15 * Math.max(...shown);
  charts[id] = new Chart(document.getElementById(id), {
    type,
    plugins: [ratingBackground, usualRangeLines, valueLabels],
    data: {
      labels: days,
      datasets: series.map(({ values, label, color = "--blue" }) => ({
        label,
        data: values,
        backgroundColor: type === "bar" && !stacked && labelColors || cssVar(color),
        // Stacked segments are separated by a gap in the card's color.
        borderColor: cssVar(stacked ? "--surface-1" : color),
        borderWidth: stacked ? { top: 1 } : type === "bar" ? 0 : 1.5,
        borderRadius: 1,
        maxBarThickness: 24,
        pointRadius: days.length <= 31 ? 3.5 : 2.5,
        pointBackgroundColor: labelColors ?? cssVar(color),
        pointBorderWidth: 0,
        pointHoverRadius: 4,
        spanGaps: true,
      })),
    },
    options: {
      // Numbers turned upwards need more room above the highest value.
      layout: { padding: { top: ({ chart }) => labelColors && isCrowded(chart) ? 16 : 0 } },
      interaction: { mode: "index", intersect: false },
      onClick: (event, [element]) => element && onSelect?.(days[element.index]),
      onHover: (event, [element]) => { event.native.target.style.cursor = element && onSelect ? "pointer" : ""; },
      plugins: {
        valueLabels: { values: rating.values, colors: labelColors },
        ratingBackground: { bandsByDay: rating.bandsByDay },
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
        y: {
          stacked,
          // Room for the numbers above the highest and below the lowest point.
          grace: !labelColors ? 0 : type === "bar" ? "5%" : "15%",
          // That room must not take the axis below zero when no value is. Bars always start at zero.
          beginAtZero: type === "bar" || nearZero,
          grid: { color: cssVar("--grid") },
          border: { display: false },
          ticks: { maxTicksLimit: 6 },
        },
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

// Colors a chart by height: each zone's color from its lower bound up to the next one. `alpha` is two hex digits.
function zoneGradient({ ctx, chartArea, scales }, bounds, alpha = "") {
  if (!chartArea) return undefined;
  const { top, bottom, height } = chartArea;
  const gradient = ctx.createLinearGradient(0, bottom, 0, top);
  const position = bpm => Math.min(Math.max((bottom - scales.y.getPixelForValue(bpm)) / height, 0), 1);
  bounds.forEach((bound, zone) => {
    const color = cssVar(`--zone-${zone}`) + alpha;
    gradient.addColorStop(position(bound), color);
    gradient.addColorStop(zone + 1 < bounds.length ? position(bounds[zone + 1]) : 1, color);
  });
  return gradient;
}

// Names the zones in the right margin and, unless the area below the line is filled, shades them behind it.
function drawZones(chart, bounds, shade) {
  const { ctx, chartArea, scales } = chart;
  ctx.save();
  if (shade) {
    ctx.globalAlpha = Number(cssVar("--zone-shade"));
    ctx.fillStyle = zoneGradient(chart, bounds);
    ctx.fillRect(chartArea.left, chartArea.top, chartArea.width, chartArea.height);
    ctx.globalAlpha = 1;
  }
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

const BAND_ICON_SIZE = 18;
const TRACE_FILL_ALPHA = "38";

// Marks the shaded periods with their icon just below the top edge. Icons of short periods close together move apart.
function drawBandIcons({ ctx, chartArea, scales }, bands) {
  const scale = BAND_ICON_SIZE / 24;
  let nextFree = chartArea.left;
  ctx.save();
  ctx.fillStyle = cssVar("--text-primary");
  // An outline in the card's color keeps the icons readable on top of the data.
  ctx.strokeStyle = cssVar("--surface-1");
  ctx.lineWidth = 4 / scale;
  ctx.lineJoin = "round";
  for (const { start, end, icon } of bands) {
    if (!icon) continue;
    const middle = scales.x.getPixelForValue((Math.max(start, scales.x.min) + Math.min(end, scales.x.max)) / 2);
    const left = Math.max(Math.min(middle - BAND_ICON_SIZE / 2, chartArea.right - BAND_ICON_SIZE), nextFree);
    nextFree = left + BAND_ICON_SIZE + 2;
    const path = new Path2D(icon);
    ctx.save();
    ctx.translate(left, chartArea.top + 4);
    ctx.scale(scale, scale);
    ctx.stroke(path);
    ctx.fill(path);
    ctx.restore();
  }
  ctx.restore();
}

// Charts on a shared time axis: a crosshair follows the pointer in all of them, and bands shade periods,
// with an icon if they have an `icon`, an SVG path on a 24 x 24 grid. Dashed lines stand at the times in `marks`.
// A "hovertime" event on the window tells the page that `hoverTime` changed.
let hoverTime = null;
const timeline = {
  id: "timeline",
  beforeDatasetsDraw(chart, _, { bands = [], marks = [], zoneBounds, trace }) {
    const { ctx, chartArea, scales } = chart;
    if (zoneBounds) drawZones(chart, zoneBounds, !trace);
    ctx.save();
    ctx.globalAlpha = 0.15;
    for (const { start, end, color } of bands) {
      const left = scales.x.getPixelForValue(Math.max(start, scales.x.min));
      const right = scales.x.getPixelForValue(Math.min(end, scales.x.max));
      ctx.fillStyle = cssVar(color);
      ctx.fillRect(left, chartArea.top, right - left, chartArea.height);
    }
    ctx.globalAlpha = 0.6;
    ctx.strokeStyle = cssVar("--text-secondary");
    ctx.setLineDash([3, 3]);
    for (const time of marks) {
      const x = scales.x.getPixelForValue(time);
      ctx.beginPath();
      ctx.moveTo(x, chartArea.top);
      ctx.lineTo(x, chartArea.bottom);
      ctx.stroke();
    }
    ctx.restore();
  },
  afterEvent(chart, { event }) {
    const inside = event.type !== "mouseout" && chart.isPointInArea(event);
    hoverTime = inside ? chart.scales.x.getValueForPixel(event.x) : null;
    for (const other of Object.values(charts)) if (other !== chart && other.options.plugins.timeline) other.draw();
    window.dispatchEvent(new Event("hovertime"));
  },
  afterDatasetsDraw(chart, _, { bands = [] }) {
    const { ctx, chartArea, scales } = chart;
    drawBandIcons(chart, bands);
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

// Each series is { points: [{ x, y }], label, color }; `axis` is { start, end, ticks, format, bands, marks }.
// Lines break where points are more than `gap` seconds apart. `categories` turns points into spans,
// { x: [start, end], y: category, color, label }. `zoneBounds`, the lower bound of each heart rate zone,
// colors the line and background by zone. `trace` is for one of several charts stacked in a card: it fills the area
// below the line and leaves the hovered value to the page; { showTimes, beginAtZero } are its options.
function renderTimeChart(id, type, series, axis, { gap = 300, categories, zoneBounds, trace, legend = series.length > 1 } = {}) {
  clearChart(id);
  applyTheme();
  const dots = type === "scatter";
  const zoneColor = ({ chart }) => zoneGradient(chart, zoneBounds);
  const zoneFill = ({ chart }) => zoneGradient(chart, zoneBounds, TRACE_FILL_ALPHA);
  const fillColor = color => cssVar(color) + (trace ? TRACE_FILL_ALPHA : "");
  charts[id] = new Chart(document.getElementById(id), {
    type,
    plugins: [timeline],
    data: {
      datasets: series.map(({ points, label, color = "--blue" }) => ({
        label,
        data: points,
        fill: trace ? "start" : false,
        backgroundColor: zoneBounds ? (trace ? zoneFill : zoneColor) : categories ? points.map(point => cssVar(point.color)) : fillColor(color),
        borderColor: zoneBounds ? zoneColor : cssVar(color),
        borderWidth: type === "line" ? 1.5 : 0,
        borderSkipped: false,
        barPercentage: categories ? 1 : 0.9,
        categoryPercentage: 1,
        pointRadius: dots ? 2.5 : 0,
        pointHoverRadius: trace ? 0 : 4,
        spanGaps: gap,
      })),
    },
    options: {
      // Room for the zone names; the same in all charts to keep their time axes aligned.
      layout: { padding: { right: 24 } },
      indexAxis: categories ? "y" : "x",
      interaction: categories ? { mode: "nearest", intersect: true } : { mode: "nearest", axis: "x", intersect: false },
      plugins: {
        timeline: { bands: axis.bands, marks: axis.marks, zoneBounds, trace },
        legend: { display: legend },
        tooltip: {
          enabled: !trace,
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
          display: !trace || trace.showTimes,
          grid: { display: false },
          afterBuildTicks: scale => { scale.ticks = axis.ticks.map(value => ({ value })); },
          ticks: { maxRotation: 0, callback: axis.format },
        },
        y: {
          ...(categories && { type: "category", labels: categories }),
          beginAtZero: trace?.beginAtZero ?? false,
          grid: { color: cssVar("--grid") },
          border: { display: false },
          ticks: { maxTicksLimit: trace ? 5 : 6 },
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
