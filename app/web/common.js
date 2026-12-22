const DATA = __DATA__;
document.documentElement.classList.toggle("dark", Boolean(DATA.dark));
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
// DATA.animate is false when only a setting changed, so the page does not replay its entrance.
const entrance = !reduce && DATA.animate !== false;
if (!entrance) document.documentElement.classList.add("still");
const $ = (selector) => document.querySelector(selector);
const UNIT = DATA.unit || "MWh";
const fmt = (v) => {
  if (v == null) return "none";
  if (UNIT === "GW") return (v / 1000).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return Math.round(v).toLocaleString("en-US");
};
const signed = (v) => `${v >= 0 ? "+" : "\u2212"}${Math.abs(v).toFixed(1)}%`;
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/* Whether this visit should open with the intro: the first of the browser session, unless the address says.
   Each page that opens with one keeps its own note of having played it. */
function introWanted(key = "grid-intro") {
  const asked = new URL(window.parent.location.href).searchParams.get("intro");
  return asked === "1" || (asked !== "0" && !sessionStorage.getItem(key));
}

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

/* Axis labels: thousands of MWh, or plain GW, all with the same number of decimals. */
function thousands(marks) {
  const places = [0, 1].find((p) => marks.every((v) => v % (1000 / 10 ** p) === 0)) ?? 2;
  return (v) => `${(v / 1000).toFixed(places)}${UNIT === "GW" ? "" : "k"}`;
}

/* Crosshair and value box, by pointer or arrow keys. show(i) returns the box's HTML and x.
   With `home`, the box rests on that position instead of hiding; show may then say where with
   `rest(width, height)`, so that it does not cover the curve. */
function inspect(chart, tip, geometry, show, hide, home) {
  let index = null;
  const set = (i, resting) => {
    const { count, width } = geometry();
    index = Math.max(0, Math.min(count - 1, i));
    const { html, x, rest } = show(index);
    tip.innerHTML = html;
    tip.classList.add("on");
    const beside = x + 14 + tip.offsetWidth > width ? x - 14 - tip.offsetWidth : x + 14;
    const [left, top] = resting && rest ? rest(tip.offsetWidth, tip.offsetHeight) : [beside, 8];
    tip.style.transform = `translate(${Math.max(0, left)}px, ${top}px)`;
  };
  const clear = () => {
    if (home && home() != null) { set(home(), true); return; }
    index = null;
    tip.classList.remove("on");
    hide();
  };
  const step = (by) => set(index === null ? 0 : index + by);
  chart.addEventListener("pointermove", (event) => {
    const { count, left, right, indexAt } = geometry();
    const at = event.clientX - chart.getBoundingClientRect().left;
    set(indexAt ? indexAt(at) : Math.round(((at - left) / (right - left)) * (count - 1)));
  });
  chart.addEventListener("pointerleave", clear);
  chart.addEventListener("blur", clear);
  chart.addEventListener("keydown", (event) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!by) return;
    event.preventDefault();
    step(by);
  });
  window.gridStep = step;
  return { rest: clear };
}

/* ---- Export: the chart as drawn (PNG) and the numbers behind it (CSV). ---- */

const STYLES = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap",
  "stroke-linejoin", "stroke-opacity", "opacity", "visibility", "display", "font-family", "font-size",
  "font-weight", "text-anchor", "stop-color", "stop-opacity"];

/* A copy of an SVG that looks the same on its own, with computed styles written into it. */
function standalone(svg) {
  const copy = svg.cloneNode(true);
  const view = svg.ownerDocument.defaultView;
  const from = [svg, ...svg.querySelectorAll("*")];
  const to = [copy, ...copy.querySelectorAll("*")];
  from.forEach((element, i) => {
    const computed = view.getComputedStyle(element);
    for (const name of STYLES) to[i].style.setProperty(name, computed.getPropertyValue(name));
    to[i].style.animation = "none";
  });
  const box = svg.getBoundingClientRect();
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  copy.setAttribute("width", box.width);
  copy.setAttribute("height", box.height);
  return { markup: new XMLSerializer().serializeToString(copy), box };
}

const picture = (markup) => new Promise((done, fail) => {
  const image = new Image();
  image.onload = () => done(image);
  image.onerror = fail;
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(markup)}`;
});

function download(name, blob) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

/* Draws the SVGs on a card with a title and a one-line legend. With `overlay` they sit on each
   other (Plotly draws a chart in layers); otherwise one under another. */
async function savePng(name, svgs, { title, legend = [], background, ink, overlay = false }) {
  const parts = svgs.map(standalone);
  const pad = 20;
  const top = 52 + (legend.length ? 22 : 0);
  const width = Math.max(...parts.map((p) => p.box.width)) + pad * 2;
  const tall = overlay ? parts[0].box.height : parts.reduce((sum, p) => sum + p.box.height + 8, 0);
  const height = top + pad + tall;
  const canvas = document.createElement("canvas");
  canvas.width = width * 2;
  canvas.height = height * 2;
  const draw = canvas.getContext("2d");
  draw.scale(2, 2);
  draw.fillStyle = background;
  draw.fillRect(0, 0, width, height);
  draw.fillStyle = ink;
  draw.font = "600 20px 'Barlow Semi Condensed', Barlow, sans-serif";
  draw.fillText(title, pad, 32);
  draw.font = "13px Barlow, sans-serif";
  let at = pad;
  for (const [colour, label] of legend) {
    draw.fillStyle = colour;
    draw.fillRect(at, 47, 16, 4);
    draw.fillStyle = ink;
    draw.fillText(label, at + 22, 54);
    at += 44 + draw.measureText(label).width;
  }
  let y = top;
  for (const part of parts) {
    draw.drawImage(await picture(part.markup), pad, y, part.box.width, part.box.height);
    if (!overlay) y += part.box.height + 8;
  }
  canvas.toBlob((blob) => download(name, blob), "image/png");
}

function toCsv(rows) {
  const cell = (v) => {
    const text = v == null ? "" : String(v);
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return rows.map((row) => row.map(cell).join(",")).join("\r\n");
}

const saveCsv = (name, rows) => download(name, new Blob(["\ufeff", toCsv(rows)], { type: "text/csv" }));

/* An "Export" button with a small menu. */
function exportMenu(host, { png, csv }) {
  host.classList.add("export");
  host.innerHTML = `<button type="button" aria-haspopup="true" aria-expanded="false">Export \u25be</button>
    <div class="menu" role="menu"><button type="button" role="menuitem">PNG image</button>
    <button type="button" role="menuitem">CSV data</button></div>`;
  const [open, asPng, asCsv] = host.querySelectorAll("button");
  const show = (on) => { host.classList.toggle("open", on); open.setAttribute("aria-expanded", on); };
  open.addEventListener("click", () => show(!host.classList.contains("open")));
  asPng.addEventListener("click", () => { show(false); png(); });
  asCsv.addEventListener("click", () => { show(false); csv(); });
  document.addEventListener("click", (event) => { if (!host.contains(event.target)) show(false); });
  host.addEventListener("keydown", (event) => { if (event.key === "Escape") { show(false); open.focus(); } });
}

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

/* The page-wide shortcuts also work while this frame has the focus. */
document.addEventListener("keydown", (event) => {
  try { window.parent.gridKey?.(event); } catch { /* not embedded */ }
});

/* Lets the Streamlit frame take the height of its content. */
function fitFrame() {
  const frame = window.frameElement;
  if (!frame) return;
  frame.style.height = `${document.body.scrollHeight}px`;
  // Streamlit also reserves the first height on the element around the frame.
  Object.assign(frame.parentElement.style, { flex: "0 0 auto", height: "auto" });
}
if (DATA.fit !== false) new ResizeObserver(fitFrame).observe(document.body);
