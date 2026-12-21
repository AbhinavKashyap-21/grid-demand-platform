const DATA = __DATA__;
document.documentElement.classList.toggle("dark", Boolean(DATA.dark));
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (selector) => document.querySelector(selector);
const fmt = (v) => (v == null ? "none" : Math.round(v).toLocaleString("en-US"));
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function node(name, attrs = {}, parent) {
  const made = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) made.setAttribute(key, value);
  if (parent) parent.appendChild(made);
  return made;
}

/* Calls step(0..1) each frame. Returns a function that stops it. */
function tween(ms, curve, step, done) {
  if (reduce || ms === 0) { step(1); if (done) done(); return () => {}; }
  let start = null;
  let id = requestAnimationFrame(function frame(now) {
    if (start === null) start = now;
    const t = Math.min((now - start) / ms, 1);
    step(curve(t));
    if (t < 1) id = requestAnimationFrame(frame);
    else if (done) done();
  });
  return () => cancelAnimationFrame(id);
}

/* A line that lifts the pen over missing values. */
function linePath(values, x, y) {
  let d = "";
  let drawing = false;
  values.forEach((v, i) => {
    if (v == null) { drawing = false; return; }
    d += `${drawing ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    drawing = true;
  });
  return d;
}

function bandPath(low, high, x, y) {
  const at = low.map((v, i) => i).filter((i) => low[i] != null && high[i] != null);
  if (at.length < 2) return "";
  const top = at.map((i) => `${x(i).toFixed(1)} ${y(high[i]).toFixed(1)}`);
  const bottom = at.slice().reverse().map((i) => `${x(i).toFixed(1)} ${y(low[i]).toFixed(1)}`);
  return `M${top.join("L")}L${bottom.join("L")}Z`;
}

function ticks(lo, hi, wanted = 4) {
  const raw = (hi - lo) / wanted;
  const power = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
}

/* Axis labels in thousands, all with the same number of decimals. */
function thousands(marks) {
  const places = [0, 1].find((p) => marks.every((v) => v % (1000 / 10 ** p) === 0)) ?? 2;
  return (v) => `${(v / 1000).toFixed(places)}k`;
}

/* Crosshair and tooltip, by pointer or arrow keys. show(i) returns the tooltip's HTML and x. */
function inspect(chart, tip, geometry, show, hide) {
  let index = null;
  const set = (i) => {
    const { count, width } = geometry();
    index = Math.max(0, Math.min(count - 1, i));
    const { html, x } = show(index);
    tip.innerHTML = html;
    tip.classList.add("on");
    const left = x + 14 + tip.offsetWidth > width ? x - 14 - tip.offsetWidth : x + 14;
    tip.style.transform = `translate(${Math.max(0, left)}px, 8px)`;
  };
  const clear = () => { index = null; tip.classList.remove("on"); hide(); };
  chart.addEventListener("pointermove", (event) => {
    const { count, left, right } = geometry();
    const at = event.clientX - chart.getBoundingClientRect().left;
    set(Math.round(((at - left) / (right - left)) * (count - 1)));
  });
  chart.addEventListener("pointerleave", clear);
  chart.addEventListener("blur", clear);
  chart.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    set(index === null ? 0 : index + step);
  });
}

/* Lets the Streamlit frame take the height of its content. */
function fitFrame() {
  const frame = window.frameElement;
  if (!frame) return;
  frame.style.height = `${document.body.scrollHeight}px`;
  // Streamlit also reserves the first height on the element around the frame.
  Object.assign(frame.parentElement.style, { flex: "0 0 auto", height: "auto" });
}
new ResizeObserver(fitFrame).observe(document.body);
