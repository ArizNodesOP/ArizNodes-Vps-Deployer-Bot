"use strict";
/* Hand-written SVG charts: sliding area chart, donut, ring gauge. No libraries. */
let chartUid = 0;

function smoothPath(pts) {
  if (!pts.length) return "";
  if (pts.length === 1) return `M${pts[0][0]},${pts[0][1]}`;
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += `C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}

/* opts: {color, height, max (points), pct (fixed 0-100 scale w/ auto-zoom), top (min y top), unit, step (seconds per point), fmt} */
function areaChart(opts) {
  const id = "ch" + (++chartUid), H = opts.height || 150, MAX = opts.max || 60;
  const pad = { l: 34, r: 10, t: 10, b: 20 };
  const vals = [];
  let W = 300, t = 1, raf = 0, ymaxShown = 0, ymaxTarget = 0, hover = -1, lastStamp = 0;
  const color = opts.color || "#8b5cf6";
  const stepSec = opts.step || 5;

  const grid = sv("g", { class: "cgrid" });
  const area = sv("path", { fill: `url(#${id}f)`, stroke: "none" });
  const line = sv("path", { fill: "none", stroke: color, "stroke-width": 2.4, "stroke-linejoin": "round", "stroke-linecap": "round", class: "cline" });
  const halo = sv("circle", { r: 4, fill: "none", stroke: color, "stroke-width": 1.5, class: "chalo" });
  const dot = sv("circle", { r: 4.2, fill: "#fff", stroke: color, "stroke-width": 2 });
  const vline = sv("line", { class: "cvline", y1: pad.t, y2: H - pad.b, opacity: 0 });
  const hdot = sv("circle", { r: 4.5, fill: color, stroke: "#fff", "stroke-width": 1.6, opacity: 0 });
  const clip = sv("clipPath", { id: id + "c" }, sv("rect", { x: pad.l, y: 0, width: 10, height: H }));
  const defs = sv("defs", {}, sv("linearGradient", { id: id + "f", x1: 0, y1: 0, x2: 0, y2: 1 }, sv("stop", { offset: 0, "stop-color": color, "stop-opacity": 0.42 }), sv("stop", { offset: 1, "stop-color": color, "stop-opacity": 0 })), clip);
  const plot = sv("g", { "clip-path": `url(#${id}c)` }, area, line);
  const xl = sv("text", { class: "clbl", y: H - 4, "text-anchor": "start" });
  const xr = sv("text", { class: "clbl", y: H - 4, "text-anchor": "end" });
  const hit = sv("rect", { x: 0, y: 0, width: 10, height: H, fill: "transparent" });
  const svg = sv("svg", { class: "chart", height: H, width: "100%", role: "img", "aria-label": opts.label || "chart" }, defs, grid, plot, vline, halo, dot, hdot, xl, xr, hit);
  const tip = h("div", { class: "ctip" });
  const el = h("div", { class: "chartbox", style: `height:${H}px` }, svg, tip);

  const fmt = opts.fmt || ((v) => v.toFixed(1) + (opts.unit || ""));
  const iw = () => W - pad.l - pad.r, ih = () => H - pad.t - pad.b;
  const yOf = (v) => pad.t + ih() * (1 - clamp(v / (ymaxShown || 1), 0, 1.05));

  function targetTop() {
    const vis = vals.length ? Math.max(...vals) : 0;
    if (opts.pct) return clamp(Math.ceil((vis * 1.35) / 10) * 10, opts.top || 20, 100);
    const top = Math.max(opts.top || 1, vis * 1.3);
    const mag = Math.pow(10, Math.floor(Math.log10(top))); return Math.ceil(top / (mag / 2)) * (mag / 2);
  }
  function positions() {
    const n = vals.length, step = iw() / (MAX - 1), out = [];
    if (n > MAX) { for (let i = 0; i < n; i++) out.push([pad.l + iw() - (n - 1 - i) * step + (1 - t) * step, yOf(vals[i])]); return out; }
    for (let i = 0; i < n; i++) {
      let x = pad.l + i * step, y = yOf(vals[i]);
      if (i === n - 1 && n >= 2 && t < 1) { const px = pad.l + (i - 1) * step, py = yOf(vals[i - 1]); x = px + (x - px) * t; y = py + (y - py) * t; }
      out.push([x, y]);
    }
    return out;
  }
  let gridKey = "";
  function drawGrid() {
    const k = `${W}|${ymaxTarget}`; if (k === gridKey) return; gridKey = k;
    grid.replaceChildren();
    for (let i = 0; i <= 3; i++) {
      const y = pad.t + (ih() * i) / 3, v = ymaxTarget * (1 - i / 3);
      grid.append(sv("line", { x1: pad.l, x2: W - pad.r, y1: y, y2: y, class: i === 3 ? "cax" : "cg" }));
      const lbl = sv("text", { x: pad.l - 6, y: y + 3.5, class: "clbl", "text-anchor": "end" }); lbl.textContent = opts.pct ? Math.round(v) + "%" : (v >= 10 ? Math.round(v) : v.toFixed(1)) + "";
      grid.append(lbl);
    }
  }
  function draw() {
    ymaxTarget = targetTop();
    if (!ymaxShown) ymaxShown = ymaxTarget;
    drawGrid();
    const pts = positions();
    if (pts.length) {
      const d = smoothPath(pts), last = pts[pts.length - 1], first = pts[0], base = H - pad.b;
      line.setAttribute("d", d);
      area.setAttribute("d", `${d}L${last[0].toFixed(1)},${base}L${first[0].toFixed(1)},${base}Z`);
      dot.setAttribute("cx", last[0]); dot.setAttribute("cy", last[1]); halo.setAttribute("cx", last[0]); halo.setAttribute("cy", last[1]);
      dot.style.opacity = halo.style.opacity = last[0] <= pad.l + iw() + 1 ? 1 : 0;
    } else { line.setAttribute("d", ""); area.setAttribute("d", ""); dot.style.opacity = halo.style.opacity = 0; }
    xl.setAttribute("x", pad.l); xr.setAttribute("x", W - pad.r);
    xl.textContent = vals.length > 1 ? `-${Math.min(vals.length - 1, MAX - 1) * stepSec >= 120 ? Math.round(Math.min(vals.length - 1, MAX - 1) * stepSec / 60) + "m" : Math.min(vals.length - 1, MAX - 1) * stepSec + "s"}` : "";
    xr.textContent = vals.length ? "now" : "";
  }
  function frame(now) {
    const dt = Math.min(48, now - (lastStamp || now)); lastStamp = now;
    if (t < 1) t = Math.min(1, t + dt / 750);
    const diff = ymaxTarget - ymaxShown;
    ymaxShown = Math.abs(diff) < 0.05 ? ymaxTarget : ymaxShown + diff * Math.min(1, dt / 160);
    draw();
    if (t < 1 || ymaxShown !== ymaxTarget) raf = requestAnimationFrame(frame); else { raf = 0; lastStamp = 0; }
  }
  function kick() { if (REDUCED) { t = 1; ymaxShown = 0; draw(); ymaxShown = ymaxTarget; draw(); return; } if (!raf) raf = requestAnimationFrame(frame); }
  function resize() {
    W = Math.max(120, el.clientWidth || 300);
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    clip.firstChild.setAttribute("width", Math.max(1, iw() + 2)); hit.setAttribute("x", pad.l); hit.setAttribute("width", Math.max(1, iw()));
    gridKey = ""; draw();
  }
  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
  if (ro) ro.observe(el);

  function onMove(ev) {
    if (!vals.length) return;
    const r = svg.getBoundingClientRect(), cx = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    const pts = positions(); let best = 0, bd = 1e9;
    pts.forEach((p, i) => { const d = Math.abs(p[0] - cx); if (d < bd) { bd = d; best = i; } });
    hover = best; const p = pts[best], v = vals[best], age = (vals.length - 1 - best) * stepSec;
    vline.setAttribute("x1", p[0]); vline.setAttribute("x2", p[0]); vline.setAttribute("opacity", 1);
    hdot.setAttribute("cx", p[0]); hdot.setAttribute("cy", p[1]); hdot.setAttribute("opacity", 1);
    tip.textContent = `${fmt(v)}  ·  ${age ? age + "s ago" : "now"}`;
    tip.style.opacity = 1; tip.style.left = clamp(p[0] - tip.offsetWidth / 2, 0, W - tip.offsetWidth) + "px"; tip.style.top = Math.max(0, p[1] - 34) + "px";
  }
  function onLeave() { hover = -1; vline.setAttribute("opacity", 0); hdot.setAttribute("opacity", 0); tip.style.opacity = 0; }
  hit.addEventListener("mousemove", onMove); hit.addEventListener("mouseleave", onLeave);
  hit.addEventListener("touchstart", onMove, { passive: true }); hit.addEventListener("touchmove", onMove, { passive: true }); hit.addEventListener("touchend", onLeave);

  requestAnimationFrame(resize);
  return {
    el,
    setData(arr) { vals.length = 0; vals.push(...arr.slice(-MAX)); t = 1; ymaxShown = 0; draw(); },
    push(v) { vals.push(v); while (vals.length > MAX + 1) vals.shift(); t = REDUCED ? 1 : 0; kick(); },
    destroy() { cancelAnimationFrame(raf); if (ro) ro.disconnect(); },
  };
}

/* donut: segs [{label,value,color}] */
function donut(size, thick) {
  size = size || 150; thick = thick || 16;
  const R = (size - thick) / 2, C = 2 * Math.PI * R;
  const track = sv("circle", { cx: size / 2, cy: size / 2, r: R, fill: "none", class: "dtrack", "stroke-width": thick });
  const g = sv("g", { transform: `rotate(-90 ${size / 2} ${size / 2})` });
  const svg = sv("svg", { viewBox: `0 0 ${size} ${size}`, width: size, height: size, class: "donut", role: "img", "aria-label": "Server status" }, track, g);
  const num = h("b", {}, "0"), cap = h("small", {}, "servers");
  const el = h("div", { class: "donutbox", style: `width:${size}px;height:${size}px` }, svg, h("div", { class: "dcenter" }, num, cap));
  let arcs = [];
  return {
    el,
    set(segs) {
      const total = segs.reduce((a, s) => a + s.value, 0);
      while (arcs.length < segs.length) { const c = sv("circle", { cx: size / 2, cy: size / 2, r: R, fill: "none", "stroke-width": thick, "stroke-linecap": "butt", class: "darc" }); c.style.strokeDasharray = `0 ${C}`; g.append(c); arcs.push(c); }
      arcs.forEach((c, i) => { if (!segs[i]) c.style.strokeDasharray = `0 ${C}`; });
      let acc = 0;
      requestAnimationFrame(() => requestAnimationFrame(() => segs.forEach((s, i) => {
        const len = total ? (s.value / total) * C : 0, gap = segs.length > 1 && len > 3 ? 3 : 0;
        arcs[i].setAttribute("stroke", s.color);
        arcs[i].style.strokeDasharray = `${Math.max(0, len - gap)} ${C - Math.max(0, len - gap)}`; arcs[i].style.strokeDashoffset = -acc;
        acc += len;
      })));
      countUp(num, total);
    },
  };
}

/* ring gauge */
function ring(size, thick, color) {
  size = size || 92; thick = thick || 9;
  const R = (size - thick) / 2, C = 2 * Math.PI * R;
  const arc = sv("circle", { cx: size / 2, cy: size / 2, r: R, fill: "none", "stroke-width": thick, "stroke-linecap": "round", class: "rarc", transform: `rotate(-90 ${size / 2} ${size / 2})` });
  arc.style.strokeDasharray = `0 ${C}`; arc.setAttribute("stroke", color);
  const num = h("b", {}, "0%"), lab = h("small", {}, "");
  const el = h("div", { class: "ringbox", style: `width:${size}px;height:${size}px;--rc:${color}` },
    sv("svg", { viewBox: `0 0 ${size} ${size}`, width: size, height: size }, sv("circle", { cx: size / 2, cy: size / 2, r: R, fill: "none", class: "rtrack", "stroke-width": thick }), arc), h("div", { class: "rcenter" }, num, lab));
  return {
    el,
    set(p, label, text) {
      p = clamp(p || 0, 0, 100);
      requestAnimationFrame(() => requestAnimationFrame(() => { arc.style.strokeDasharray = `${(p / 100) * C} ${C}`; }));
      arc.setAttribute("stroke", p > 85 ? "#ff5470" : p > 65 ? "#ffc24b" : color);
      countUp(num, p, { dec: 0, suffix: "%", dur: 700 });
      if (text !== undefined) { cancelAnimationFrame(num._raf); num.textContent = text; }
      lab.textContent = label || "";
    },
  };
}
