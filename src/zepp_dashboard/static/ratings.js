// Rules of thumb for coloring a day's value: good, fair, poor or bad. `labels` names the four ranges in that
// order. Some limits are personal and differ by day; `limits` is the data key that holds them.
const RATING_COLORS = ["--good", "--fair", "--poor", "--bad"];
const [GOOD, FAIR, POOR, BAD] = RATING_COLORS;

// `bands` lists [lowest value, color] upwards. A limit that still belongs to the band below it is nudged up.
const above = limit => limit + 1e-6;

const highIsGood = ([good, fair, poor]) => ({
  bands: () => [[-Infinity, BAD], [poor, POOR], [fair, FAIR], [good, GOOD]],
  labels: [`${good.toLocaleString()}+`, `${fair.toLocaleString()}+`, `${poor.toLocaleString()}+`, `under ${poor.toLocaleString()}`],
});
const lowIsGood = ([fair, poor, bad]) => ({
  bands: () => [[-Infinity, GOOD], [fair, FAIR], [poor, POOR], [bad, BAD]],
  labels: [`under ${fair}`, `under ${poor}`, `under ${bad}`, `${bad}+`],
});
// Three nested [low, high] ranges, the good one first.
const middleIsGood = ([good, fair, poor], labels) => ({
  bands: () => [
    [-Infinity, BAD], [poor[0], POOR], [fair[0], FAIR], [good[0], GOOD],
    [above(good[1]), FAIR], [above(fair[1]), POOR], [above(poor[1]), BAD],
  ],
  labels,
});

// The bar charts have a scale of their own: deep green, green, blue and grey.
const BAR_COLORS = ["--deep-green", "--mid-green", "--blue", "--text-secondary"];
const barColors = rating => ({
  ...rating,
  colors: BAR_COLORS,
  bands: limits => rating.bands(limits)?.map(([lowest, color]) => [lowest, BAR_COLORS[RATING_COLORS.indexOf(color)]]),
});

const RATINGS = {
  // The bands Garmin and Fitbit use for their sleep scores.
  sleepScore: highIsGood([90, 80, 60]),
  sleepHours: barColors(highIsGood([7, 6, 5])),
  // The National Sleep Foundation counts up to 20 minutes awake as good sleep.
  awake: barColors(lowIsGood([20, 40, 60])),
  // Naps of an hour or more go along with a higher risk of heart disease.
  napMinutes: barColors(lowIsGood([30, 60, 90])),
  readiness: highIsGood([85, 70, 60]),
  spo2: highIsGood([95, 93, 90]),
  // Zepp's own bands: relaxed, normal, medium, high.
  stress: lowIsGood([40, 60, 80]),
  // The bands sleep clinics use for breathing pauses per hour, which cause most dips.
  oxygenDips: lowIsGood([5, 15, 30]),
  pai: highIsGood([100, 75, 50]),
  // Tudor-Locke's activity levels: active, somewhat active, low active, sedentary.
  steps: { ...barColors(highIsGood([10000, 7500, 5000])), addsUp: true },
  // About the same limits as for steps, at 0.8 m each.
  distance: { ...barColors(highIsGood([8, 6, 4])), addsUp: true },
  // There is no common rule for these.
  calories: { ...barColors(highIsGood([1000, 600, 300])), addsUp: true },
  respiratoryRate: middleIsGood([[12, 20], [10, 22], [8, 25]], ["12–20", "10–22", "8–25", "outside"]),
  skinTemperature: middleIsGood([[-0.3, 0.3], [-0.6, 0.6], [-1, 1]], ["within ±0.3", "±0.6", "±1", "beyond"]),
  hrv: {
    limits: "hrvBaseline",
    bands: ({ value: baseline }) => [[-Infinity, BAD], [baseline * 0.65, POOR], [baseline * 0.8, FAIR], [baseline, GOOD]],
    labels: ["your baseline or higher", "80%+", "65%+", "lower"],
  },
  restingHeartRate: {
    limits: "restingHeartRateBaseline",
    bands: ({ value: baseline }) =>
      [[-Infinity, GOOD], [above(baseline), FAIR], [above(baseline + 5), POOR], [above(baseline + 10), BAD]],
    labels: ["your baseline or lower", "up to +5", "up to +10", "higher"],
  },
  // Zepp's optimal range for seven days.
  weeklyTrainingLoad: {
    limits: "weeklyTrainingLoad",
    bands: ({ optimalMin, optimalMax }) =>
      optimalMax && [[-Infinity, FAIR], [optimalMin, GOOD], [above(optimalMax), POOR], [above(optimalMax * 1.5), BAD]],
    labels: ["optimal", "below", "above", "over 1.5× the top"],
  },
  // The day's effort, compared with a seventh of that range. Whether it adds up to too much shows in the sum.
  trainingLoad: barColors({
    limits: "weeklyTrainingLoad",
    addsUp: true,
    bands: ({ optimalMin, optimalMax }) =>
      optimalMax && [[-Infinity, BAD], [optimalMin / 7, POOR], [above(optimalMax / 7), FAIR], [above(optimalMax * 2 / 7), GOOD]],
    labels: ["very hard", "hard", "solid", "easy or rest"],
  }),
};

// A metric's bands on one day, or undefined without a rule or without that day's limits.
function ratingBands(key, day, data) {
  const rating = RATINGS[key];
  if (!rating?.limits) return rating?.bands();
  const limits = data[rating.limits].find(point => point.day === day);
  return limits && rating.bands(limits);
}

// Undefined without bands or on a day without a value. A total that is still growing today isn't rated yet and
// gets the text color: black, or white on the dark theme.
function ratingColor(key, day, value, bands) {
  // Swedish dates are written like the data's: 2026-01-31.
  if (RATINGS[key]?.addsUp && day === new Date().toLocaleDateString("sv")) return "--text-primary";
  return bands?.findLast(([lowest]) => value >= lowest)?.[1];
}
