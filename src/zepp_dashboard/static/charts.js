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

// Each series is { values, label, color }; several series are stacked and get a legend.
function renderChart(id, type, labels, series) {
  clearChart(id);
  const stacked = series.length > 1;
  const grid = cssVar("--grid");
  const text = cssVar("--text-secondary");
  charts[id] = new Chart(document.getElementById(id), {
    type,
    data: {
      labels,
      datasets: series.map(({ values, label, color = "--series-1" }) => ({
        label,
        data: values,
        backgroundColor: cssVar(color),
        // Stacked segments are separated by a gap in the card's color.
        borderColor: cssVar(stacked ? "--surface-1" : color),
        borderWidth: stacked ? { top: 2 } : 2,
        borderRadius: 4,
        maxBarThickness: 24,
        pointRadius: type === "line" && values.length <= 31 ? 3 : 0,
        pointHoverRadius: 5,
        tension: 0.2,
      })),
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: stacked, labels: { color: text, boxWidth: 12, boxHeight: 12 } } },
      scales: {
        x: { stacked, grid: { display: false }, ticks: { color: text, maxTicksLimit: 8, maxRotation: 0 } },
        y: { stacked, grid: { color: grid }, border: { display: false }, ticks: { color: text } },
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
