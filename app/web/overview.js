/* The Overview chart and region table. Runs after common.js, inside overview.html. */
const HEIGHT = 270;
const PAD = { left: 40, right: 10, top: 26, bottom: 24 };
const chart = $("#chart");
const regions = DATA.regions;
let current = DATA.start;
try {
  // The address is the newest word on which region was picked.
  const wanted = new URL(window.parent.location.href).searchParams.get("region");
  const at = regions.findIndex((r) => r.code === wanted);
  if (at >= 0) current = at;
} catch { /* not embedded */ }
let shown = null;
let stop = () => {};
let shownShare = 0; // how much of the curve the first-load sweep has uncovered
let lastWidth = 0;
// A first visit opens with intro.js. Until it hands over, the curve, figure and table are held back.
const intro = window.parent.__gridIntro;
const opening = intro === undefined && introWanted();
const held = !reduce && (intro === "play" || opening);
const skipped = intro === "skipped";
const fading = reduce && (intro === "fade" || opening);
if (skipped || intro === "fade") window.parent.__gridIntro = "done";
if (held) document.documentElement.classList.add("hold-figure", "hold-board", "hold-line");
let rolling = entrance; // whether the digits roll or just appear
// Jumps every entrance to its end, leaving the page exactly as a load that had run them.
const finishEntrance = () => document.getAnimations().forEach((animation) => animation.finish());

const defs = node("defs", {}, chart);
const clip = node("rect", { x: 0, y: 0, width: 0, height: HEIGHT }, node("clipPath", { id: "reveal" }, defs));
const sunGradient = node("linearGradient", { id: "sunlight" }, defs);
const sun = node("rect", { fill: "url(#sunlight)", y: PAD.top, height: HEIGHT - PAD.top - PAD.bottom }, chart);
const gridLayer = node("g", {}, chart);
const data = node("g", { "clip-path": "url(#reveal)" }, chart);
const band = node("path", { class: "band" }, data);
const model = node("path", { class: "model" }, data);
const mark = node("g", { class: "peakmark" }, chart);
const ring = node("circle", { class: "ring", r: 7 }, mark);
const dot = node("circle", { class: "dot", r: 6 }, mark);
const label = node("text", { class: "peaklabel", "text-anchor": "middle" }, mark);
const cross = node("line", { class: "cross", y1: PAD.top, y2: HEIGHT - PAD.bottom, visibility: "hidden" }, chart);

const width = () => chart.clientWidth || 800;

function resample(values, count) {
  if (values.length === count) return values.slice();
  return Array.from({ length: count }, (_, i) => {
    const at = (i * (values.length - 1)) / (count - 1);
    const low = Math.floor(at);
    const high = Math.min(low + 1, values.length - 1);
    return values[low] + (values[high] - values[low]) * (at - low);
  });
}

function target(region) {
  const fill = (values) => values.map((v, i) => (v == null ? region.p50[i] : v));
  const low = fill(region.p10);
  const high = fill(region.p90);
  const sunny = Math.max(...region.sun.map((v) => v || 0), 1);
  return {
    p10: low, p50: region.p50.slice(), p90: high, sun: region.sun.map((v) => (v || 0) / sunny),
    lo: Math.min(...low) * 0.97, hi: Math.max(...high) * 1.03,
    peak: region.peak_index / (region.p50.length - 1),
    peakValue: region.p50[region.peak_index],
  };
}

function scales(state) {
  const right = width() - PAD.right;
  const count = state.p50.length;
  return {
    right,
    x: (i) => PAD.left + (i / (count - 1)) * (right - PAD.left),
    y: (v) => PAD.top + (1 - (v - state.lo) / (state.hi - state.lo)) * (HEIGHT - PAD.top - PAD.bottom),
  };
}

function draw(state) {
  const { x, y, right } = scales(state);
  chart.setAttribute("viewBox", `0 0 ${width()} ${HEIGHT}`);
  chart.setAttribute("height", HEIGHT);

  sun.setAttribute("x", PAD.left);
  sun.setAttribute("width", right - PAD.left);
  sunGradient.replaceChildren();
  state.sun.forEach((strength, i) => node("stop", {
    offset: i / (state.sun.length - 1), "stop-color": css("sun"), "stop-opacity": (strength * 0.2).toFixed(3),
  }, sunGradient));

  gridLayer.replaceChildren();
  const marks = ticks(state.lo, state.hi);
  const short = thousands(marks);
  for (const v of marks) {
    node("line", { class: "grid", x1: PAD.left, x2: right, y1: y(v), y2: y(v) }, gridLayer);
    node("text", { class: "axis", x: PAD.left - 8, y: y(v) + 4, "text-anchor": "end" }, gridLayer).textContent = short(v);
  }
  const hours = regions[current].hours;
  const every = width() < 520 ? 6 : 3;
  hours.forEach((hour, i) => {
    if (hour % every !== 0) return;
    const at = PAD.left + (i / (hours.length - 1)) * (right - PAD.left);
    node("text", { class: "axis", x: at, y: HEIGHT - 4, "text-anchor": "middle" }, gridLayer).textContent =
      `${String(hour).padStart(2, "0")}:00`;
  });

  band.setAttribute("d", bandPath(state.p10, state.p90, x, y));
  model.setAttribute("d", linePath(state.p50, x, y));

  const px = PAD.left + state.peak * (right - PAD.left);
  const py = y(state.peakValue);
  for (const circle of [dot, ring]) { circle.setAttribute("cx", px); circle.setAttribute("cy", py); }
  label.setAttribute("x", Math.min(Math.max(px, PAD.left + 16), right - 16));
  label.setAttribute("y", py - 14);
  label.textContent = "Peak";
}

function meter(value) {
  const box = $("#meter");
  const text = fmt(value);
  box.setAttribute("aria-label", `${text} ${UNIT}`);
  const wanted = [...text].reverse();
  const have = [...box.children].reverse();
  wanted.forEach((char, fromRight) => {
    const digit = /[0-9]/.test(char);
    let slot = have[fromRight];
    if (!slot || slot.classList.contains("digit") !== digit) {
      const made = document.createElement("span");
      made.setAttribute("aria-hidden", "true");
      made.className = digit ? "digit" : "comma";
      if (digit) made.innerHTML = `<span class="strip">${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<i>${n}</i>`).join("")}</span>`;
      if (slot) slot.replaceWith(made);
      else box.prepend(made);
      slot = made;
    }
    if (digit) {
      const strip = slot.firstChild;
      if (!rolling) strip.style.transition = "none";
      strip.getBoundingClientRect(); // so a new digit rolls from zero instead of jumping
      strip.style.transitionDelay = `${fromRight * 45}ms`;
      strip.style.transform = `translateY(-${char}em)`;
    } else {
      slot.textContent = char;
    }
  });
  have.slice(wanted.length).forEach((extra) => extra.remove());
}

function badge(risk) {
  if (!risk || risk.level === "unknown") return `<span class="chip empty">Peak risk: not enough history</span>`;
  if (risk.level === "normal") return `<span class="chip" title="${risk.detail}">Peak risk: normal \u00b7 ${risk.label}</span>`;
  return `<span class="chip risk" title="${risk.detail}">\u25b2 ${risk.label}</span>`;
}

function words(region) {
  $("#name").textContent = region.name;
  $("#accent").style.background = region.accent;
  meter(region.peak);
  const delta = $("#delta");
  delta.textContent = region.change == null ? "" : `${signed(region.change)} vs 28-day average`;
  delta.className = `delta ${region.change >= 0 ? "up" : "down"}`;
  $("#badge").innerHTML = badge(region.risk);
  $("#when").textContent = `${region.peak_time} ${region.tz}`;
  $("#range").textContent = region.low == null ? "none for a fallback" : `${fmt(region.low)} to ${fmt(region.high)}`;
  $("#temp").textContent = region.temp_low == null ? "not loaded" : `${region.temp_low} to ${region.temp_high} \u00b0C`;
  const source = region.method === "model" ? "" : " This region shows a copy of earlier demand, not the model.";
  const times = region.tz === "UTC" ? "Times are UTC." : `Times are local (${region.tz}).`;
  $("#note").textContent = `Forecast uses data up to ${region.issued}. ${times}${source}`;
  chart.setAttribute("aria-label",
    `Hourly forecast for ${region.name}, peaking at ${fmt(region.peak)} ${UNIT} at ${region.peak_time}. Use arrow keys to read each hour.`);
  $("#story").textContent = `${region.name}: demand is forecast to range from ${fmt(Math.min(...region.p50))} to `
    + `${fmt(region.peak)} ${UNIT} over the day, peaking in the hour starting ${region.peak_time} ${region.tz}.`;
}

function select(index, remember) {
  if (index < 0 || index >= regions.length) return;
  if (remember) {
    try {
      const url = new URL(window.parent.location.href);
      url.searchParams.set("region", regions[index].code);
      window.parent.history.replaceState(window.parent.history.state, "", url);
    } catch { /* not embedded */ }
  }
  if (index === current && shown) return;
  current = index;
  document.querySelectorAll("button.row").forEach((row, i) => row.setAttribute("aria-pressed", i === index));
  const region = regions[index];
  rolling = !reduce;
  words(region);
  stop();
  const to = target(region);
  const from = shown;
  const count = to.p50.length;
  const start = { ...from, p10: resample(from.p10, count), p50: resample(from.p50, count),
    p90: resample(from.p90, count), sun: resample(from.sun, count) };
  const mix = (a, b, t) => a + (b - a) * t;
  shownShare = 1;
  clip.setAttribute("width", width());
  mark.classList.add("on");
  stop = tween(650, easeInOut, (t) => {
    const blend = (key) => to[key].map((v, i) => mix(start[key][i], v, t));
    shown = { p10: blend("p10"), p50: blend("p50"), p90: blend("p90"), sun: blend("sun"),
      lo: mix(start.lo, to.lo, t), hi: mix(start.hi, to.hi, t), peak: mix(start.peak, to.peak, t),
      peakValue: mix(start.peakValue, to.peakValue, t) };
    draw(shown);
  });
}

// Every sparkline uses one scale: its share of the region's own peak, from the same floor up.
const floor = Math.floor(Math.min(...regions.map((r) => Math.min(...r.p50) / Math.max(...r.p50))) * 10) / 10;

function sparkline(region) {
  const top = Math.max(...region.p50);
  const x = (i) => (i / (region.p50.length - 1)) * 200;
  const y = (v) => 32 - ((v / top - floor) / (1 - floor || 1)) * 28;
  return { d: linePath(region.p50, x, y), px: x(region.peak_index), py: y(region.p50[region.peak_index]) };
}

function board() {
  $("#sparkhead").textContent = `Shape of the day, from ${Math.round(floor * 100)}% of each peak`;
  $("#peakhead").textContent = `Peak ${UNIT}`;
  const biggest = Math.max(...regions.map((r) => Math.abs(r.change || 0)), 1);
  regions.forEach((region, i) => {
    const spark = sparkline(region);
    const change = region.change;
    const way = change >= 0 ? "up" : "down";
    const row = document.createElement("button");
    row.type = "button";
    row.className = "row";
    row.style.setProperty("--marker", region.accent);
    row.setAttribute("aria-pressed", i === current);
    const bar = change == null ? "" : `<i class="${way}" style="width:${(Math.abs(change) / biggest) * 50}%"></i>`;
    const level = region.risk && region.risk.level;
    const flag = level === "near" || level === "upper"
      ? `<span class="chip risk" title="${region.risk.label}">\u25b2 ${level === "near" ? "Near record" : "Range above high"}</span>` : "";
    const delay = 0.15 + i * 0.09;
    row.innerHTML = `
      <span class="name"><i class="accent" style="background:${region.accent}"></i><span class="wide">${region.name}</span><span class="narrow">${region.short}</span>${flag}</span>
      <svg class="spark" viewBox="0 0 200 36" preserveAspectRatio="xMinYMid meet" aria-hidden="true">
        <line x1="0" y1="32" x2="200" y2="32"></line>
        <path d="${spark.d}" pathLength="1" style="animation-delay:${delay}s"></path>
        <circle cx="${spark.px}" cy="${spark.py}" r="3.5" style="animation-delay:${delay + 0.6}s"></circle>
      </svg>
      <span class="number">${fmt(region.peak)}</span>
      <span class="number">${region.peak_time}</span>
      <span class="change"><span class="diverge">${bar}</span>
        <span class="number ${change == null ? "" : way}">${change == null ? "n/a" : signed(change)}</span></span>`;
    row.addEventListener("click", () => select(i, true));
    $("#board").appendChild(row);
  });
}

inspect(chart, $("#tip"),
  () => ({ count: regions[current].p50.length, left: PAD.left, right: width() - PAD.right, width: width() }),
  (i) => {
    const region = regions[current];
    const { x } = scales(target(region));
    cross.setAttribute("x1", x(i));
    cross.setAttribute("x2", x(i));
    cross.setAttribute("visibility", "visible");
    const spread = region.p10[i] == null ? "" : `<br>Range ${fmt(region.p10[i])} to ${fmt(region.p90[i])}`;
    return { x: x(i), html: `${String(region.hours[i]).padStart(2, "0")}:00 ${region.tz}<br><b>${fmt(region.p50[i])} ${UNIT}</b>${spread}` };
  },
  () => cross.setAttribute("visibility", "hidden"));
window.gridSelect = (i) => select(i, true);

exportMenu($("#export"), {
  png: () => {
    const region = regions[current];
    savePng(`forecast-${region.code}.png`, [chart], {
      title: `${region.name}: hourly forecast, ${UNIT}`,
      legend: [[css("model"), "Forecast demand and 80% range"], [css("sun"), "Forecast sunlight"]],
      background: css("stage"), ink: css("stage-ink"),
    });
  },
  csv: () => {
    const region = regions[current];
    const scale = (v) => (v == null ? "" : UNIT === "GW" ? v / 1000 : v);
    saveCsv(`forecast-${region.code}.csv`, [
      [`Hour (${region.tz})`, `Forecast ${UNIT}`, `Low (P10) ${UNIT}`, `High (P90) ${UNIT}`, "Sunlight W/m2"],
      ...region.p50.map((v, i) => [`${String(region.hours[i]).padStart(2, "0")}:00`, scale(v), scale(region.p10[i]),
        scale(region.p90[i]), region.sun[i]]),
    ]);
  },
});

$("#title").textContent = DATA.title;
$("#summary").textContent = DATA.summary;
$("#unit").textContent = `${UNIT} in the peak hour`;
for (const [id, term] of [["#tip-peak", "Peak hour"], ["#tip-range", "80% range"], ["#tip-iso", "ISO/RTO"]]) {
  $(id).dataset.tip = DATA.glossary[term];
  $(id).setAttribute("aria-label", `${term}: ${DATA.glossary[term]}`);
}

/* The one orchestrated moment: the day draws itself from midnight, the meter rolls up, the peak lands. */
function reveal() {
  $("#skeleton").remove();
  words(regions[current]);
  shown = target(regions[current]);
  draw(shown);
  lastWidth = width();
  if (held) {
    shownShare = 1;
    clip.setAttribute("width", width());
  } else {
    stop = tween(entrance && !skipped ? 1500 : 0, easeInOut, (t) => {
      shownShare = t;
      clip.setAttribute("width", t * width());
      if (t * width() >= PAD.left + shown.peak * (width() - PAD.right - PAD.left)) mark.classList.add("on");
    });
  }
  fitFrame();
  if (skipped) finishEntrance();
  if (fading) document.body.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 });
  window.gridHero = handover;
  if (held) setTimeout(handover.settle, 20000); // in case the intro never gets here
}

/* What intro.js reads and releases. */
const handover = {
  data: DATA,
  current: () => current,
  path: () => model.getAttribute("d"),
  el: { title: $("#title"), summary: $("#summary"), chart },
  figure: () => document.documentElement.classList.remove("hold-figure"),
  table: () => {
    document.documentElement.classList.remove("hold-board");
    $("#board").animate([{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }],
      { duration: 450, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
  },
  land: () => {
    document.documentElement.classList.remove("hold-line");
    mark.classList.add("on");
  },
  settle: () => {
    const root = document.documentElement.classList;
    if (!["hold-figure", "hold-board", "hold-line"].some((name) => root.contains(name))) return;
    root.remove("hold-figure", "hold-board", "hold-line");
    mark.classList.add("on");
    finishEntrance();
  },
  // The overlay has gone. Paint the chart afresh, as what was painted under it blends a shade differently,
  // and put the focus on the heading.
  arrive: () => {
    // Two frames on, once the screen has been painted without the overlay.
    requestAnimationFrame(() => requestAnimationFrame(() => draw(shown)));
    const heading = $("#title");
    heading.tabIndex = -1;
    window.parent.gridFocus?.(".st-key-overview iframe"); // the frame first, or the page keeps the focus
    heading.focus({ preventScroll: true });
  },
};

board();
document.fonts.ready.then(reveal);
// A new width only redraws. The observer also fires once on start, which must not end the sweep.
new ResizeObserver(() => {
  if (!shown || width() === lastWidth) return;
  lastWidth = width();
  draw(shown);
  clip.setAttribute("width", shownShare * width());
}).observe($(".chart"));
