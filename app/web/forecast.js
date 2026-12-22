/* The Forecast chart. Runs after common.js, inside forecast.html. */
let HEIGHT = 380;
const PAD = { left: 40, top: 30, bottom: 24 };
const chart = $("#chart");
const count = DATA.labels.length;
const from = DATA.forecast_from;
const now = DATA.now;
const overlays = DATA.comparisons;
const seen = [DATA.actual, DATA.operator, DATA.p10, DATA.p50, DATA.p90, ...overlays.map((o) => o.values)]
  .flat().filter((v) => v != null);
const lo = Math.min(...seen) * 0.97;
const hi = Math.max(...seen) * 1.03;
const gapAt = DATA.p50.map((v, i) => (v != null && DATA.operator[i] ? (100 * (v - DATA.operator[i])) / DATA.operator[i] : null));
const hasTemp = DATA.temperature.some((v) => v != null);
const hasGap = gapAt.some((v) => v != null);
let finished = false;
let lastWidth = 0;
let geometry = null;

const defs = node("defs", {}, chart);
const clip = node("rect", { x: 0, y: 0, width: 0, height: HEIGHT }, node("clipPath", { id: "reveal" }, defs));
const hatch = node("pattern", { id: "hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
node("line", { class: "hatch", x1: 0, y1: 0, x2: 0, y2: 7 }, hatch);
const back = node("g", {}, chart);
const data = node("g", { "clip-path": "url(#reveal)" }, chart);
const band = node("path", { class: "band" }, data);
const older = overlays.map((o) => node("path", { class: o.key }, data));
const operator = node("path", { class: "operator" }, data);
const actual = node("path", { class: "actual" }, data);
const model = node("path", { class: "model" }, data);
const ends = node("g", {}, chart);
const cross = node("line", { class: "cross", y1: PAD.top, y2: HEIGHT - PAD.bottom, visibility: "hidden" }, chart);
const point = node("circle", { class: "point", r: 5, visibility: "hidden" }, chart);

const width = () => chart.clientWidth || 800;

/* The days before share one scale; the forecast day gets more room per hour. */
function axis() {
  const right = width() - (overlays.length ? 50 : 10);
  const inner = right - PAD.left;
  const past = inner * (width() < 520 ? 0.5 : 0.6);
  const split = PAD.left + past;
  const x = (i) => (i < from ? PAD.left + (i / from) * past : split + ((i - from) / (count - 1 - from)) * (right - split));
  const indexAt = (px) => (px < split ? Math.min(from, Math.round(((px - PAD.left) / past) * from))
    : from + Math.round(((px - split) / (right - split)) * (count - 1 - from)));
  return { right, x, indexAt };
}

function draw() {
  // A phone has no room beside the curve, so the value box gets its own space above it.
  const narrow = width() < 520;
  PAD.top = narrow ? 126 : 30;
  HEIGHT = narrow ? 476 : 380;
  clip.setAttribute("height", HEIGHT);
  cross.setAttribute("y1", PAD.top);
  cross.setAttribute("y2", HEIGHT - PAD.bottom);
  const { right, x, indexAt } = axis();
  const y = (v) => PAD.top + (1 - (v - lo) / (hi - lo)) * (HEIGHT - PAD.top - PAD.bottom);
  geometry = { x, y, right, indexAt };
  chart.setAttribute("viewBox", `0 0 ${width()} ${HEIGHT}`);
  chart.setAttribute("height", HEIGHT);
  const tall = HEIGHT - PAD.top - PAD.bottom;

  back.replaceChildren();
  node("rect", { class: "today", x: x(from), y: PAD.top, width: right - x(from), height: tall }, back);
  const marks = ticks(lo, hi, 5);
  const short = thousands(marks);
  for (const v of marks) {
    node("line", { class: "grid", x1: PAD.left, x2: right, y1: y(v), y2: y(v) }, back);
    node("text", { class: "axis", x: PAD.left - 8, y: y(v) + 4, "text-anchor": "end" }, back).textContent = short(v);
  }
  // A day is named only where the name does not run into the one before it or into the forecast day.
  let named = -Infinity;
  for (const [i, name] of DATA.days) {
    node("line", { class: "grid", x1: x(i), x2: x(i), y1: HEIGHT - PAD.bottom, y2: HEIGHT - PAD.bottom + 5 }, back);
    if (i >= from || x(i) - named < 48 || x(i) > x(from) - 44) continue;
    named = x(i);
    node("text", { class: "axis", x: x(i) + 2, y: HEIGHT - 4 }, back).textContent = name;
  }
  // The forecast day has room for its hours.
  DATA.hours.forEach((hour, i) => {
    if (i !== from && (i < from || hour % (narrow ? 12 : 6) !== 0 || i < from + 4)) return;
    node("text", { class: "axis", x: x(i), y: HEIGHT - 4, "text-anchor": i === from ? "start" : "middle" }, back).textContent =
      i === from ? DATA.ahead : `${String(hour).padStart(2, "0")}:00`;
  });
  if (now != null && now < from - 1) {
    node("rect", { class: "pending", x: x(now), y: PAD.top, width: x(from) - x(now), height: tall }, back);
    if (x(from) - x(now) > 104) {
      node("text", { class: "quiet", x: (x(now) + x(from)) / 2, y: HEIGHT - PAD.bottom - 8, "text-anchor": "middle" }, back)
        .textContent = "Not reported yet";
    }
  }
  if (now != null) {
    node("line", { class: "nowline", x1: x(now), x2: x(now), y1: PAD.top - 6, y2: HEIGHT - PAD.bottom }, back);
    node("text", { class: "nowlabel", x: x(now) - 5, y: PAD.top - 10, "text-anchor": "end" }, back).textContent = "Now";
  }
  node("line", { class: "divider", x1: x(from), x2: x(from), y1: PAD.top - 6, y2: HEIGHT - PAD.bottom }, back);
  node("text", { class: "dividerlabel", x: x(from) + 6, y: PAD.top - 10 }, back).textContent = "Forecast day";

  band.setAttribute("d", bandPath(DATA.p10, DATA.p90, x, y));
  operator.setAttribute("d", linePath(DATA.operator, x, y));
  actual.setAttribute("d", linePath(DATA.actual, x, y));
  model.setAttribute("d", linePath(DATA.p50, x, y));

  // Each earlier day is named at the right end of its line, kept apart from the others.
  ends.replaceChildren();
  const labels = overlays.map((o, k) => {
    older[k].setAttribute("d", linePath(o.values, x, y));
    let last = o.values.length - 1;
    while (last > 0 && o.values[last] == null) last -= 1;
    return { text: o.short, at: y(o.values[last]) + 4 };
  }).sort((a, b) => a.at - b.at);
  labels.forEach((label, k) => {
    if (k && label.at - labels[k - 1].at < 14) label.at = labels[k - 1].at + 14;
    node("text", { class: "endlabel", x: right + 4, y: label.at }, ends).textContent = label.text;
  });
  drawTemperature();
  drawGaps();
}

/* A small chart under the main one, on the same hours. */
function strip(svg, height) {
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${width()} ${height}`);
  svg.setAttribute("height", height);
}

function drawTemperature() {
  if (!hasTemp) return;
  const svg = $("#temp");
  const { x } = geometry;
  const values = DATA.temperature;
  const known = values.filter((v) => v != null);
  const [low, high] = [Math.min(...known), Math.max(...known)];
  const y = (v) => 16 + (1 - (v - low) / (high - low || 1)) * 30;
  strip(svg, 58);
  node("text", { class: "ahead", x: PAD.left, y: 26 }, svg).textContent = "Temperature, forecast day";
  node("text", { class: "quiet", x: PAD.left, y: 44 }, svg).textContent = `${Math.round(low)} to ${Math.round(high)} \u00b0C`;
  const line = linePath(values, x, y);
  const first = values.findIndex((v) => v != null);
  const last = values.length - 1 - [...values].reverse().findIndex((v) => v != null);
  node("path", { class: "temparea", d: `${line}L${x(last)} 52L${x(first)} 52Z` }, svg);
  node("path", { class: "temp", d: line }, svg);
  for (const at of [values.indexOf(low), values.indexOf(high)]) {
    node("text", { class: "quiet", x: x(at), y: y(values[at]) - 5, "text-anchor": at === first ? "start" : at === last ? "end" : "middle" }, svg)
      .textContent = `${Math.round(values[at])}\u00b0`;
  }
  svg.setAttribute("aria-label", `Forecast temperature, from ${Math.round(low)} to ${Math.round(high)} degrees Celsius.`);
}

function drawGaps() {
  if (!hasGap) return;
  const svg = $("#gap");
  const { x } = geometry;
  const biggest = Math.max(...gapAt.map((v) => Math.abs(v ?? 0)), 0.1);
  strip(svg, 84);
  node("text", { class: "ahead", x: PAD.left, y: 20 }, svg).textContent = "This model vs grid operator";
  node("line", { class: "zero", x1: x(from), x2: x(count - 1), y1: 46, y2: 46 }, svg);
  const step = x(from + 1) - x(from);
  gapAt.forEach((v, i) => {
    if (v == null || i < from) return;
    const tall = (Math.abs(v) / biggest) * 24;
    node("rect", { class: `gapbar${v < 0 ? " below" : ""}`, x: x(i) - step * 0.35, y: v >= 0 ? 46 - tall : 46,
      width: step * 0.7, height: Math.max(tall, 1), rx: 1 }, svg);
  });
  const text = DATA.gap ? `Biggest gap: ${DATA.gap.time}, model ${Math.abs(DATA.gap.pct).toFixed(1)}% ${DATA.gap.pct >= 0 ? "higher" : "lower"}` : "";
  node("text", { class: "quiet", x: PAD.left, y: 38 }, svg).textContent = text;
  svg.setAttribute("aria-label", text || "Difference between this model and the grid operator, hour by hour.");
}

/* At rest the box goes where it hides the least of the chart, and never the peak itself. */
function restingPlace(wide, tall) {
  const { x, y, right } = geometry;
  const at = x(DATA.peak);
  const top = DATA.p50[DATA.peak] == null ? null : y(DATA.p50[DATA.peak]);
  const lines = [DATA.actual, DATA.operator, DATA.p50, ...overlays.map((o) => o.values)];
  const covered = ([left, up]) => {
    const across = (px) => px >= left - 4 && px <= left + wide + 4;
    let hidden = top != null && across(at) && top >= up - 6 && top <= up + tall + 6 ? 1000 : 0;
    for (let i = 0; i < count; i++) {
      if (!across(x(i))) continue;
      for (const v of lines.map((values) => values[i])) if (v != null && y(v) >= up - 4 && y(v) <= up + tall + 4) hidden += 1;
      if (DATA.p10[i] != null && y(DATA.p90[i]) <= up + tall && y(DATA.p10[i]) >= up) hidden += 1;
    }
    return hidden;
  };
  const lefts = [x(from) - wide - 8, x(from) + 8, right - wide, at - wide - 14, at + 14];
  const ups = [...(PAD.top > 100 ? [4] : []), HEIGHT - PAD.bottom - tall - 6, PAD.top + 4];
  return lefts.flatMap((left) => ups.map((up) => [Math.max(PAD.left, Math.min(left, width() - wide)), up]))
    .reduce((best, place) => (covered(place) < covered(best) ? place : best));
}

const view = inspect(chart, $("#tip"),
  () => ({ count, left: PAD.left, right: geometry.right, width: width(), indexAt: geometry.indexAt }),
  (i) => {
    const { x, y } = geometry;
    cross.setAttribute("x1", x(i));
    cross.setAttribute("x2", x(i));
    cross.setAttribute("visibility", "visible");
    const value = DATA.p50[i] ?? DATA.actual[i];
    point.setAttribute("visibility", value == null ? "hidden" : "visible");
    if (value != null) { point.setAttribute("cx", x(i)); point.setAttribute("cy", y(value)); }
    const rows = [`${DATA.labels[i]}${DATA.peak === i ? " \u00b7 forecast peak" : ""}`];
    if (DATA.p50[i] != null) rows.push(`This model <b>${fmt(DATA.p50[i])}</b>`);
    if (DATA.p10[i] != null) rows.push(`Range ${fmt(DATA.p10[i])} to ${fmt(DATA.p90[i])}`);
    if (DATA.actual[i] != null) rows.push(`Actual <b>${fmt(DATA.actual[i])}</b>`);
    if (DATA.operator[i] != null) rows.push(`Grid operator ${fmt(DATA.operator[i])}`);
    for (const o of overlays) if (o.values[i] != null) rows.push(`${o.short} ${fmt(o.values[i])}`);
    if (DATA.temperature[i] != null) rows.push(`${Math.round(DATA.temperature[i])} \u00b0C`);
    return { x: x(i), html: rows.join("<br>"), rest: restingPlace };
  },
  () => { cross.setAttribute("visibility", "hidden"); point.setAttribute("visibility", "hidden"); },
  () => (finished ? DATA.peak : null));

/* First the past, as it happened; then, after a beat, the day we predict. */
function reveal() {
  $("#skeleton").remove();
  draw();
  lastWidth = width();
  const split = () => geometry.x(from);
  const done = () => { finished = true; view.rest(); };
  const second = () => tween(entrance ? 900 : 0, easeOut, (t) => clip.setAttribute("width", split() + t * (width() - split())), done);
  tween(entrance ? 1100 : 0, easeInOut, (t) => clip.setAttribute("width", t * split()), second);
  fitFrame();
}

/* The legend draws each line the way the chart does. */
const swatch = (name) => `<svg class="swatch" viewBox="0 0 24 12" aria-hidden="true">${name === "model"
  ? '<rect width="24" height="12" rx="2" class="band"/>' : ""}<line x1="1" y1="6" x2="23" y2="6" class="${name}"/></svg>`;
const legend = [["actual", "Actual demand"], ["model", "This model, with 80% range"],
  ["operator", "Grid operator's forecast (not ours)"], ...overlays.map((o) => [o.key, `${o.label}, ${o.short}`])];
$("#legend").innerHTML = legend.map(([name, text]) => `<span>${swatch(name)}${text}</span>`).join("");

if (!hasTemp) $("#strip").innerHTML = `<span class="chip empty">No weather forecast is loaded for this day</span>`;
if (!hasGap) {
  $("#gaps").innerHTML = `<span class="chip empty"></span>`;
  $("#gaps span").textContent = DATA.gap_empty;
}

const columns = () => [[`Local time (${DATA.zone})`, DATA.labels, ""], ["Actual", DATA.actual, UNIT],
  ["Grid operator", DATA.operator, UNIT], ["Forecast (P50)", DATA.p50, UNIT], ["Low (P10)", DATA.p10, UNIT],
  ["High (P90)", DATA.p90, UNIT], ...overlays.map((o) => [`${o.label} (${o.short})`, o.values, UNIT]),
  ["Temperature C", DATA.temperature, ""]];
exportMenu($("#export"), {
  png: () => savePng(`${DATA.file}.png`, [chart, ...(hasTemp ? [$("#temp")] : []), ...(hasGap ? [$("#gap")] : [])], {
    title: `${DATA.title}, ${UNIT}`,
    legend: [[css("stage-ink"), "Actual"], [css("model"), "This model"], [css("operator"), "Grid operator"],
      ...overlays.map((o) => [css("stage-muted"), o.short])],
    background: css("stage"), ink: css("stage-ink"),
  }),
  csv: () => {
    const table = columns();
    const scale = (unit, v) => (v == null ? "" : unit === "GW" ? v / 1000 : v);
    saveCsv(`${DATA.file}.csv`, [table.map(([name, , unit]) => `${name}${unit ? ` ${unit}` : ""}`),
      ...DATA.labels.map((_, i) => table.map(([, values, unit]) => scale(unit, values[i])))]);
  },
});

$("#name").textContent = DATA.title;
$("#accent").style.background = DATA.accent;
$("#sub").textContent = `${UNIT} per hour, ${DATA.zone === "UTC" ? "times in UTC" : `local time (${DATA.zone})`}`;
$("#badges").innerHTML = DATA.badges.map((b) => `<span class="chip ${b.kind}" title="${b.detail || ""}">${b.text}</span>`).join("");
$("#note").textContent = DATA.note;
$("#story").textContent = DATA.story;
chart.setAttribute("aria-label", `${DATA.title}: recent demand and the forecast day. Use arrow keys to read each hour.`);
document.fonts.ready.then(reveal);
// A new width only redraws. The observer also fires once on start, which must not end the sweep.
new ResizeObserver(() => {
  if (!geometry || width() === lastWidth) return;
  lastWidth = width();
  draw();
  if (finished) { clip.setAttribute("width", width()); view.rest(); }
}).observe($(".chart"));
