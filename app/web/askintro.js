/* The opening of the Ask page: a real question types itself, tomorrow's forecast for it draws, the answer
   appears with its numbers checked, and the question settles into the first example. Runs inside
   askintro.html, draws in the page around it, then removes itself. Everything shown was read from the data
   by the page (DATA.example) and the sentence was checked by the assistant's own number checker, so
   nothing here is made up. With no example the page simply opens. */
const host = window.parent;
const doc = host.document;
const E = "cubic-bezier(0.2, 0.8, 0.2, 1)"; // settles
const M = "cubic-bezier(0.45, 0, 0.2, 1)"; // travels
const D = DATA.example;
const TYPE = [250, 1250]; // the question types itself
const PLOT = [1100, 1850]; // the forecast draws
const FIGURE = [1650, 2350]; // the figure counts up
const PROOF = 2150; // the check appears
const HAND = 2650; // the question moves to its place and the page comes in
const END = 3350;

const clock = (hour) => `${hour % 12 || 12} ${hour < 12 ? "AM" : "PM"}`;

function open() {
  const root = doc.createElement("div");
  root.id = "ask-intro";
  root.appendChild(doc.importNode($("#overlay").content, true));
  const t = DATA.tokens;
  const colours = {
    bg: DATA.dark ? "#000" : t.stage, ink: t["stage-ink"], muted: t["stage-muted"], rule: t["stage-rule"],
    chip: t["stage-chip"], sun: t.sun, good: t.good, accent: DATA.accent,
  };
  for (const [name, value] of Object.entries(colours)) root.style.setProperty(`--ai-${name}`, value);
  doc.body.appendChild(root);

  const part = (name) => root.querySelector(`.ai-${name}`);
  const animations = []; // the overlay's own
  const arrival = []; // the page's, started under the overlay
  const stops = []; // frame loops
  const width = host.innerWidth;
  let over = false;

  /* One clock: every move is an animation with a delay, so skipping is just removing them all. */
  const run = (element, frames, from, to, easing, fill = "both") => {
    animations.push(element.animate(frames, { delay: from, duration: to - from, easing, fill }));
  };
  const at = (ms, then) => {
    const timer = root.animate([], { duration: ms });
    animations.push(timer);
    timer.finished.then(then).catch(() => {});
  };
  const rise = (element, from, to, by = 8) =>
    run(element, [{ opacity: 0, transform: `translateY(${by}px)` }, { opacity: 1, transform: "none" }], from, to, E);
  const fadeOut = (element, from, to) => run(element, [{ opacity: 1 }, { opacity: 0 }], from, to, E, "forwards");

  function finish(early) {
    if (over) return;
    over = true;
    animations.forEach((animation) => animation.cancel());
    if (early) arrival.forEach((animation) => animation.cancel());
    stops.forEach((stop) => stop());
    root.remove();
    host.removeEventListener("keydown", onKey, true);
    host.removeEventListener("resize", onResize);
    host.__askIntro = "done";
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
  root.addEventListener("wheel", (event) => event.preventDefault(), { passive: false });
  window.addEventListener("pagehide", () => finish(true));
  // The stage comes up over the page in a blink rather than a cut.
  run(part("bg"), [{ opacity: 0 }, { opacity: 1 }], 0, 160, E);
  run(part("dots"), [{ opacity: 0 }, { opacity: 1 }], 0, 160, E);

  /* The question, one letter at a time, kept in words so that a line breaks only between words. */
  const question = part("question");
  const caret = part("caret");
  const letters = [];
  D.question.split(" ").forEach((word, i, words) => {
    const unit = doc.createElement("span");
    unit.className = "ai-word";
    for (const letter of word) {
      const made = doc.createElement("span");
      made.textContent = letter;
      unit.appendChild(made);
      letters.push(made);
    }
    part("chars").append(unit, i < words.length - 1 ? " " : "");
  });
  const place = (count) => {
    const box = question.getBoundingClientRect();
    const at = letters[Math.max(count - 1, 0)].getBoundingClientRect();
    caret.style.transform = `translate(${(count ? at.right : at.left) - box.left}px, ${at.top - box.top}px)`;
  };

  part("tag-text").textContent = `Example \u00b7 ${D.name} \u00b7 ${D.day_label}`;
  part("when").textContent = `peak at ${D.peak_label} local time`;
  const number = part("number");
  const show = (value) => { number.textContent = Math.round(value).toLocaleString("en-US"); };
  show(0);
  const words = D.answer.split(" ").map((word) => {
    const made = doc.createElement("span");
    made.textContent = word;
    part("sentence").append(made, " ");
    return made;
  });
  /* The check is shown only if the page's own checker passed it. */
  let proof = part("proof");
  if (D.checked) {
    D.chips.forEach((name) => {
      const chip = doc.createElement("span");
      chip.className = "ai-chip";
      chip.textContent = `Source: ${name}`;
      proof.querySelector(".ai-chips").appendChild(chip);
    });
  } else {
    proof.remove();
    proof = null;
  }

  /* The forecast: its 80% range as a band, the middle line, the peak. */
  function plot() {
    const holder = part("plot");
    const { width: W, height: H } = holder.getBoundingClientRect();
    if (W < 80 || H < 80) { holder.remove(); return null; }
    const n = D.p50.length;
    const top = 30;
    const bottom = 24;
    const values = [...D.p10, ...D.p90].filter((v) => v != null);
    const low = Math.min(...values);
    const high = Math.max(...values);
    const pad = (high - low) * 0.06 || 1;
    const x = (i) => (i / (n - 1)) * W;
    const y = (v) => top + (1 - (v - low + pad) / (high - low + 2 * pad)) * (H - top - bottom);
    const view = { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none" };
    const curve = node("svg", view, part("draw"));
    node("path", { d: bandPath(D.p10, D.p90, x, y), style: "fill: var(--ai-accent); fill-opacity: 0.22" }, curve);
    node("path", {
      d: linePath(D.p50, x, y),
      style: "fill: none; stroke: var(--ai-accent); stroke-width: 2.5; stroke-linejoin: round; stroke-linecap: round",
    }, curve);

    const marks = node("svg", view, holder);
    const floor = H - bottom + 0.5;
    node("line", { x1: 0, x2: W, y1: floor, y2: floor, style: "stroke: var(--ai-rule); stroke-width: 1" }, marks);
    D.hours.forEach((hour, i) => {
      if (hour % 6 !== 0) return;
      node("line", { x1: x(i), x2: x(i), y1: floor, y2: floor + 4, style: "stroke: var(--ai-rule)" }, marks);
      const text = node("text", { x: x(i), y: H - 5, "text-anchor": i === 0 ? "start" : "middle" }, marks);
      text.textContent = clock(hour);
    });
    const px = x(D.peak_index);
    const py = y(D.p50[D.peak_index]);
    const peak = node("g", {}, marks);
    node("line", { x1: px, x2: px, y1: py, y2: floor, style: "stroke: var(--ai-muted); stroke-dasharray: 2 4" }, peak);
    const dot = node("circle", { cx: px, cy: py, r: 5.5, style: "fill: var(--ai-sun); stroke: var(--ai-bg); stroke-width: 2" }, peak);
    dot.style.transformBox = "fill-box";
    dot.style.transformOrigin = "center";
    const label = node("text", {
      x: Math.min(Math.max(px, 20), W - 20), y: py - 12, "text-anchor": "middle", class: "ai-peak-label",
    }, peak);
    label.textContent = clock(D.hours[D.peak_index]);
    return { W, curve: part("draw"), marks, peak, dot };
  }

  /* The question's way to the first example: same typeface, a size up, so it settles at its real size. */
  function journey(label) {
    if (!label) return null;
    const style = host.getComputedStyle(label);
    const size = parseFloat(style.fontSize);
    const lift = host.innerWidth < 640 ? 1.4 : 2;
    Object.assign(question.style, {
      fontFamily: style.fontFamily, fontWeight: style.fontWeight, letterSpacing: style.letterSpacing,
      fontSize: `${size * lift}px`,
      lineHeight: style.lineHeight === "normal" ? "normal" : String(parseFloat(style.lineHeight) / size),
    });
    const there = label.getBoundingClientRect();
    const here = question.getBoundingClientRect();
    // One line each, or the two would not match: then the question just fades away.
    if (there.height > size * 2 || here.height > size * lift * 1.9) return null;
    return { dx: there.left - here.left, dy: there.top - here.top, scale: 1 / lift, colour: style.color };
  }

  function play(first) {
    const journeyTo = journey(first.querySelector("p"));
    place(0);
    const drawn = plot();

    run(part("tag"), [{ opacity: 0 }, { opacity: 1 }], 0, 300, E);
    at(TYPE[0], () => stops.push(tween(TYPE[1] - TYPE[0], (u) => u, (u) => {
      const count = Math.round(u * letters.length);
      letters.forEach((letter, i) => { letter.style.opacity = i < count ? "1" : "0"; });
      place(count);
    })));
    fadeOut(caret, TYPE[1] + 250, TYPE[1] + 450);

    if (drawn) {
      run(part("plot"), [{ opacity: 0 }, { opacity: 1 }], PLOT[0] - 100, PLOT[0] + 200, E);
      const reveal = (x) => ({ clipPath: `inset(-10px ${drawn.W - x}px -10px -10px)` });
      run(drawn.curve, [reveal(0), reveal(drawn.W)], PLOT[0], PLOT[1], M);
      run(drawn.peak, [{ opacity: 0 }, { opacity: 1 }], PLOT[1] - 150, PLOT[1] + 150, E);
      run(drawn.dot, [{ transform: "scale(0.3)" }, { transform: "scale(1)" }], PLOT[1] - 150, PLOT[1] + 200, E);
    }

    rise(part("figure"), FIGURE[0], FIGURE[0] + 250);
    at(FIGURE[0], () => stops.push(tween(FIGURE[1] - FIGURE[0], easeOut, (u) => show(u * D.peak))));
    const step = Math.min(24, 450 / words.length);
    words.forEach((word, i) => rise(word, FIGURE[0] + 250 + i * step, FIGURE[0] + 500 + i * step, 5));
    if (proof) {
      rise(proof, PROOF, PROOF + 300, 6);
      run(proof.querySelector("path"), [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], PROOF + 100, PROOF + 450, E);
    }

    /* The handover: the question travels to the first example while the page comes in under the overlay. */
    [part("tag"), part("plot"), part("figure"), part("sentence"), proof].forEach((element) => {
      if (element) fadeOut(element, HAND, HAND + 300);
    });
    if (journeyTo) {
      const { dx, dy, scale, colour } = journeyTo;
      run(question, [{ transform: "none", color: colours.ink }, { transform: `translate(${dx}px, ${dy}px) scale(${scale})`, color: colour }],
        HAND, HAND + 600, M, "forwards");
      fadeOut(question, HAND + 560, HAND + 680);
    } else {
      fadeOut(question, HAND, HAND + 300);
    }
    fadeOut(part("bg"), HAND + 200, END - 50);
    fadeOut(part("dots"), HAND + 200, END - 50);
    fadeOut(part("skip"), HAND + 350, END - 50);
    [".page-head", '[data-testid="stCaptionContainer"]', "p.lead"].map((selector) => doc.querySelector(selector))
      .concat([...doc.querySelectorAll(".st-key-examples button")])
      .filter(Boolean)
      .forEach((element, i) => arrival.push(element.animate(
        [{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }],
        { delay: HAND + 100 + i * 55, duration: 420, easing: E, fill: "backwards" })));
    at(END, () => finish(false));
  }

  /* Hold on the blinking caret until the page has its examples and its fonts. */
  const began = host.performance.now();
  const ready = Promise.all([
    doc.fonts.load('500 16px "Barlow"'), doc.fonts.load('700 16px "Barlow Semi Condensed"'),
  ]).catch(() => {});
  place(0);
  ready.then(function wait() {
    if (over) return;
    const first = doc.querySelector(".st-key-examples button");
    if (first && !doc.hidden) {
      // Two frames, so the page has taken its final shape before anything is measured.
      host.requestAnimationFrame(() => host.requestAnimationFrame(() => { if (!over) play(first); }));
    } else if (host.performance.now() - began > 20000) {
      finish(true);
    } else {
      host.setTimeout(wait, 50);
    }
  });
}

doc.getElementById("ask-intro")?.remove(); // left behind if this frame was reloaded
if (host.__askIntro === undefined) {
  const wanted = Boolean(D) && !reduce && introWanted("grid-ask-intro");
  host.__askIntro = wanted ? "play" : "done";
  if (wanted) {
    sessionStorage.setItem("grid-ask-intro", "seen");
    open();
  }
}
