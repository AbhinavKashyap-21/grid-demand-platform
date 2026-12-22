/* The opening of a first visit: tomorrow's five curves draw themselves, and the one furthest from normal
   becomes the Overview's chart. Runs inside intro.html, draws in the page around it, then removes itself.
   Everything shown is read from the Overview (window.gridHero), so nothing is loaded or worked out twice. */
const host = window.parent;
const doc = host.document;
const E = "cubic-bezier(0.2, 0.8, 0.2, 1)"; // settles
const M = "cubic-bezier(0.45, 0, 0.2, 1)"; // travels

function open() {
  const root = doc.createElement("div");
  root.id = "grid-intro";
  root.className = "gi-waiting";
  root.appendChild(doc.importNode($("#overlay").content, true));
  const { stage, sun: amber, model: blue, "stage-ink": ink, "stage-muted": muted } = DATA.tokens;
  const tokens = { bg: DATA.dark ? "#000" : stage, ink, muted, sun: amber, model: blue };
  for (const [name, value] of Object.entries(tokens)) root.style.setProperty(`--gi-${name}`, value);
  doc.body.appendChild(root);

  const part = (name) => root.querySelector(`.gi-${name}`);
  const art = part("art");
  const animations = [];
  const width = host.innerWidth;
  let hero = null;
  let over = false;

  /* One clock: every move is an animation with a delay, so skipping is just removing them all. */
  const run = (element, frames, from, to, easing, fill = "both") => {
    animations.push(element.animate(frames, { delay: from, duration: to - from, easing, fill }));
  };
  const at = (ms, then) => {
    const clock = root.animate([], { duration: ms });
    animations.push(clock);
    clock.finished.then(then).catch(() => {});
  };
  const fadeOut = (element, from, to) => run(element, [{ opacity: 1 }, { opacity: 0 }], from, to, E, "forwards");

  function finish(early) {
    if (over) return;
    over = true;
    animations.forEach((animation) => animation.cancel());
    root.remove();
    host.removeEventListener("keydown", onKey, true);
    host.removeEventListener("resize", onResize);
    host.__gridIntro = early && !hero ? "skipped" : "done";
    if (hero && early) hero.settle();
    // The Overview takes it from here, once it is there to.
    let tries = 0;
    (function arrive() {
      const ready = hero || doc.querySelector(".st-key-overview iframe")?.contentWindow?.gridHero;
      if (ready) ready.arrive();
      else if (tries++ < 200) host.setTimeout(arrive, 50);
    })();
  }

  function onKey(event) {
    // Left to the browser: its own shortcuts and function keys (reload, developer tools), and moving focus.
    if (event.ctrlKey || event.metaKey || event.altKey || /^(F\d+|Tab|Shift)$/.test(event.key)) return;
    // Nothing else reaches the page underneath, or a shortcut could rerun it mid-way.
    event.preventDefault();
    event.stopImmediatePropagation();
    if (["Escape", "Enter", " "].includes(event.key)) finish(true);
  }
  const onResize = () => { if (host.innerWidth !== width) finish(true); };
  host.addEventListener("keydown", onKey, true);
  host.addEventListener("resize", onResize);
  root.addEventListener("click", () => finish(true));
  window.addEventListener("pagehide", () => finish(true));

  function play(frame) {
    const height = host.innerHeight;
    const phone = width < 640;
    const origin = frame.getBoundingClientRect();
    const box = (element) => {
      const r = element.getBoundingClientRect();
      return { x: origin.x + r.x, y: origin.y + r.y, width: r.width, height: r.height };
    };
    const { regions, title, summary } = hero.data;
    const chosen = hero.current();
    const seen = Number(host.getComputedStyle(part("line")).opacity);
    root.classList.remove("gi-waiting");

    /* The real title and summary, copied to exactly where they are, so they never move. */
    const copy = (element, name, colour) => {
      const style = frame.contentWindow.getComputedStyle(element);
      const where = box(element);
      const made = doc.createElement("div");
      made.className = `gi-${name}`;
      Object.assign(made.style, {
        left: `${where.x}px`, top: `${where.y}px`, width: `${where.width}px`, font: style.font,
        letterSpacing: style.letterSpacing, color: DATA.dark ? style.color : colour,
      });
      art.appendChild(made);
      return made;
    };

    /* Room for the five curves: below the summary, above the Skip button. */
    const summaryBox = box(hero.el.summary);
    const bottom = height - (phone ? 76 : 88);
    let top = summaryBox.y + summaryBox.height + (phone ? 20 : 48);
    if (bottom - top < 250) top = Math.max(bottom - 250, height * 0.2);
    const rowHeight = (bottom - top) / regions.length;
    const left = phone ? 20 : Math.round(Math.max(width * 0.18, 150));
    const right = width - left;
    const head = phone ? 16 : 22; // room for the label above each curve
    const xAt = (i, count) => left + (i / (count - 1)) * (right - left);

    const heading = copy(hero.el.title, "title", ink);
    const words = title.split(" "); // the date holds together: it has no ordinary spaces
    words.forEach((word, i) => {
      const span = doc.createElement("span");
      span.textContent = word;
      heading.append(span, i < words.length - 1 ? " " : "");
    });
    const said = copy(hero.el.summary, "summary", muted);
    said.textContent = summary;

    const chart = box(hero.el.chart);
    const rows = regions.map((region, i) => {
      const values = region.p50;
      const low = Math.min(...values);
      const high = Math.max(...values);
      // The chosen curve is the chart's own line. The others are drawn to the same height, to compare shapes.
      const d = i === chosen ? hero.path() : linePath(values, (k) => (k / (values.length - 1)) * 1000,
        (v) => 100 - ((v - low) / (high - low || 1)) * 100);
      const row = doc.createElement("div");
      row.className = "gi-row";
      const svg = node("svg", {});
      const group = node("g", {}, svg);
      const colour = DATA.accents[region.code];
      const path = (name, stroke) => node("path", { class: name, d, ...(stroke ? { style: `stroke:${stroke}` } : {}) }, group);
      const halo = (name, stroke, widths) => {
        const layers = node("g", { class: name }, group);
        for (const thick of widths) node("path", { d, style: `stroke:${stroke};stroke-width:${thick}` }, layers);
        return layers;
      };
      const made = { row, group, soft: halo("gi-soft", colour, [11, 6]), line: path("gi-line-path", colour) };
      if (i === chosen) Object.assign(made, { glow: halo("gi-glow", blue, [18, 12, 7]), model: path("gi-model") });
      row.appendChild(svg);
      art.appendChild(row);
      const bounds = made.line.getBBox();
      /* Puts the curve's own bounding box onto a box on the screen. */
      made.place = (x, y, w, h) => {
        const sx = w / (bounds.width || 1);
        const sy = h / (bounds.height || 1);
        return `translate(${x - bounds.x * sx}px, ${y - bounds.y * sy}px) scale(${sx}, ${sy})`;
      };
      const rowTop = top + i * rowHeight;
      made.flat = made.place(left, height / 2, right - left, 0.01);
      made.spread = made.place(left, rowTop + head, right - left, rowHeight - head - 6);
      const label = doc.createElement("div");
      label.className = "gi-label";
      label.textContent = `${region.short} \u00b7 ${region.peak_time}`;
      label.style.color = colour;
      art.appendChild(label);
      const half = label.offsetWidth / 2;
      const peakX = xAt(region.peak_index, values.length);
      label.style.left = `${Math.min(Math.max(peakX - half, 8), width - 2 * half - 8)}px`;
      label.style.top = `${rowTop + head - label.offsetHeight - 3}px`;
      made.label = label;
      return made;
    });

    /* Tomorrow's sunlight for that region, in the strengths the chart uses. */
    const light = regions[chosen].sun;
    const lit = light.map((v, i) => [v || 0, i]).filter(([v]) => v > 0).map(([, i]) => i);
    const sun = part("sun");
    if (lit.length > 1) {
      const strongest = Math.max(...light.map((v) => v || 0));
      const stops = light.map((v, i) =>
        `color-mix(in srgb, var(--gi-sun) ${(((v || 0) / strongest) * 20).toFixed(1)}%, transparent) ${xAt(i, light.length)}px`);
      Object.assign(sun.style, { top: `${top}px`, height: `${bottom - top}px`, background: `linear-gradient(90deg, ${stops})` });
      const clip = (x) => ({ clipPath: `inset(0px ${width - x}px 0px 0px)` });
      // The shading starts to fade in an hour either side of the sunlit ones, so the sweep covers those too.
      const dawn = xAt(Math.max(lit[0] - 1, 0), light.length);
      const dusk = xAt(Math.min(lit[lit.length - 1] + 1, light.length - 1), light.length);
      run(sun, [clip(dawn), clip(dusk + 1)], 1400, 2050, M);
      fadeOut(sun, 2500, 2800);
    }

    /* 1. The line. */
    const line = part("line");
    run(line, [{ opacity: seen, transform: "scaleX(0.4)" }, { opacity: 1, transform: "scaleX(1)" }], 0, 400, E);
    fadeOut(line, 450, 850); // it stays while the five split away from it
    run(part("dots"), [{ transform: "translate(0px, 0px)" }, { transform: "translate(12px, 8px)" }], 0, 3200, "ease-in-out");

    /* 2. Five curves split from it, draw from midnight to midnight and sharpen. */
    rows.forEach((made, i) => {
      run(made.row, [{ opacity: 0 }, { opacity: 1 }], 350, 850, E);
      run(made.group, [{ transform: made.flat }, { transform: made.spread }], 350, 850, E);
      const reveal = (x) => ({ clipPath: `inset(0px ${width - x}px 0px 0px)` });
      run(made.row, [reveal(left - 6), reveal(right + 6)], 450 + i * 60, 1110 + i * 60, M);
      run(made.soft, [{ opacity: 0.9 }, { opacity: 0 }], 550, 1250, E);
      run(made.line, [{ opacity: 0.3 }, { opacity: 1 }], 550, 1250, E);
      run(made.label, [{ opacity: 0, transform: "translateY(4px)" }, { opacity: 1, transform: "none" }], 1150, 1450, E);
      fadeOut(made.label, 2500, 2800);
      if (i !== chosen) fadeOut(made.row, 2500, 2800);
    });

    /* 4. The headline. */
    const spans = [...heading.children];
    const step = Math.min(50, 200 / Math.max(spans.length - 1, 1));
    spans.forEach((span, i) => run(span, [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
      1900 + i * step, 2150 + i * step, E));
    run(said, [{ opacity: 0 }, { opacity: 1 }], 2200, 2550, E);

    /* 5. The handover: the curve travels onto the chart, then the page shows through. */
    const curve = rows[chosen];
    const uncovered = { clipPath: "inset(0px 0px 0px 0px)" };
    run(curve.row, [uncovered, uncovered], 2500, 2501, "linear", "forwards");
    run(curve.group, [{ transform: curve.spread }, { transform: `translate(${chart.x}px, ${chart.y}px) scale(1, 1)` }],
      2550, 3100, M, "forwards");
    run(curve.glow, [{ opacity: 0 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }], 2550, 3100, M, "forwards");
    run(curve.line, [{ opacity: 1 }, { opacity: 0 }], 2600, 3050, M, "forwards");
    run(curve.model, [{ opacity: 0 }, { opacity: 1 }], 2600, 3050, M, "forwards");
    fadeOut(part("bg"), 2750, 3200);
    fadeOut(part("dots"), 2750, 3200);
    fadeOut(heading, 2750, 3200); // in step with the background, as the real ones show through
    fadeOut(said, 2750, 3200);
    fadeOut(part("skip"), 2900, 3200);
    at(2700, () => hero.figure());
    at(2750, () => hero.table());
    at(3100, () => {
      hero.land(); // the chart's own line appears exactly under this one
      curve.row.style.visibility = "hidden";
    });
    at(3200, () => finish(false));
  }

  /* Hold the single line until the Overview has its figures. */
  const began = host.performance.now();
  (function wait() {
    if (over) return;
    const frame = doc.querySelector(".st-key-overview iframe");
    const ready = frame?.contentWindow?.gridHero;
    if (ready && !doc.hidden) {
      hero = ready;
      // Two frames, so the Overview has taken its final height before anything is measured.
      host.requestAnimationFrame(() => host.requestAnimationFrame(() => { if (!over) play(frame); }));
    } else if (doc.querySelector(".empty-state") || host.performance.now() - began > 45000) {
      finish(true);
    } else {
      host.setTimeout(wait, 50);
    }
  })();
}

doc.getElementById("grid-intro")?.remove(); // left behind if this frame was reloaded
if (host.__gridIntro === undefined) {
  const wanted = introWanted();
  host.__gridIntro = wanted ? (reduce ? "fade" : "play") : "done";
  sessionStorage.setItem("grid-intro", "seen");
  if (wanted && !reduce) open();
}
