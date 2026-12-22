// Shared helpers for the dashboard pages; each page loads Chart.js before this file.
const charts = {};

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function renderChart(id, type, labels, values) {
  charts[id]?.destroy();
  const color = cssVar("--series-1");
  const grid = cssVar("--grid");
  const text = cssVar("--text-secondary");
  charts[id] = new Chart(document.getElementById(id), {
    type,
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: color,
        borderColor: color,
        borderWidth: 2,
        borderRadius: 4,
        maxBarThickness: 24,
        pointRadius: type === "line" && values.length <= 31 ? 3 : 0,
        pointHoverRadius: 5,
        tension: 0.2,
      }],
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: text, maxTicksLimit: 8, maxRotation: 0 } },
        y: { grid: { color: grid }, border: { display: false }, ticks: { color: text } },
      },
    },
  });
}

// Returns the parsed JSON, or null after showing the error on the page.
async function fetchJson(url) {
  const error = document.getElementById("error");
  try {
    const response = await fetch(url);
    const body = await response.json();
    if (!response.ok) throw new Error(body.error);
    error.hidden = true;
    return body;
  } catch (failure) {
    // fetch() itself only fails with a TypeError, when there is no server to answer.
    const reason = failure instanceof TypeError ? "The dashboard isn't running." : failure.message;
    error.textContent = `Could not load data: ${reason}`;
    error.hidden = false;
    return null;
  }
}
