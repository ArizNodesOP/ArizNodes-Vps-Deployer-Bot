"use strict";
/* ArizNodes panel - shared helpers. Every piece of dynamic text goes through textContent / text nodes (h()), never innerHTML. */
const SVGNS = "http://www.w3.org/2000/svg";
const S = { me: null, meta: null, tier: null, vps: [], stats: {}, hist: { cpu: [], ram: [], disk: [], load: [] }, chat: [], overview: null };
const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(3)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
function sv(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v);
  for (const kid of kids.flat(3)) if (kid) el.append(kid);
  return el;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

/* ------------------------------------------------------------------ icons (static path data only) */
const ICONS = {
  dashboard: "M3 3h7v9H3z M14 3h7v5h-7z M14 12h7v9h-7z M3 16h7v5H3z",
  server: "M4 4h16v6H4z M4 14h16v6H4z M8 7h.01 M8 17h.01 M12 7h4 M12 17h4",
  plus: "M12 5v14 M5 12h14",
  create: "M12 3a9 9 0 100 18 9 9 0 000-18z M12 8v8 M8 12h8",
  layers: "M12 3l9 5-9 5-9-5z M3 12.5l9 5 9-5 M3 16.5l9 5 9-5",
  nodes: "M12 2l8 4.5v9L12 20l-8-4.5v-9z M12 11v9 M4 6.5l8 4.5 8-4.5",
  users: "M16 11a3 3 0 100-6 3 3 0 000 6z M8 12a3.5 3.5 0 100-7 3.5 3.5 0 000 7z M2 20c0-3 3-5 6-5s6 2 6 5 M14 15c3 0 8 1 8 5",
  gem: "M6 3h12l4 6-10 12L2 9z M2 9h20 M12 21L8 9l4-6 4 6z",
  key: "M8 11a4 4 0 100 8 4 4 0 000-8z M11 12l9-9 M17 6l3 3 M14 9l2 2",
  list: "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01",
  pulse: "M3 12h4l3-8 4 16 3-8h4",
  sliders: "M4 6h10 M18 6h2 M4 12h2 M10 12h10 M4 18h12 M20 18h0 M14 4v4 M6 10v4 M16 16v4",
  sparkles: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z",
  terminal: "M4 5h16v14H4z M7 10l3 2-3 2 M12 15h5",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8z M4 21c0-4 4-6 8-6s8 2 8 6",
  logout: "M9 4H5v16h4 M16 8l4 4-4 4 M20 12H9",
  x: "M6 6l12 12 M18 6L6 18",
  check: "M5 12l5 5 9-10",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14z M20 20l-4-4",
  play: "M7 4l13 8-13 8z",
  stop: "M6 6h12v12H6z",
  restart: "M20 12a8 8 0 11-3-6.2 M20 4v5h-5",
  power: "M12 3v9 M6.3 6.8a8 8 0 1011.4 0",
  zap: "M13 2L4 14h7l-1 8 9-12h-7z",
  copy: "M9 9h11v11H9z M5 15V5h10",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13",
  camera: "M4 8h4l2-3h4l2 3h4v11H4z M12 11a3 3 0 100 6 3 3 0 000-6z",
  share: "M16 8a3 3 0 100-6 3 3 0 000 6z M6 15a3 3 0 100-6 3 3 0 000 6z M16 22a3 3 0 100-6 3 3 0 000 6z M8.6 10.5l5-3 M8.6 13.5l5 3",
  globe: "M12 3a9 9 0 100 18 9 9 0 000-18z M3 12h18 M12 3c3 3 3 15 0 18 M12 3c-3 3-3 15 0 18",
  plug: "M9 3v5 M15 3v5 M6 8h12v4a6 6 0 01-12 0z M12 18v3",
  clock: "M12 3a9 9 0 100 18 9 9 0 000-18z M12 7v5l3 2",
  menu: "M4 6h16 M4 12h16 M4 18h16",
  send: "M4 12l16-8-6 16-3-7z",
  tool: "M14 6a4 4 0 004.9 4.9L21 13l-2 2-2.1-2.1A4 4 0 0113 8z M3 21l9-9",
  alert: "M12 3l10 18H2z M12 10v4 M12 17h.01",
  info: "M12 3a9 9 0 100 18 9 9 0 000-18z M12 11v5 M12 8h.01",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  cpu: "M7 7h10v10H7z M9 3v4 M15 3v4 M9 17v4 M15 17v4 M3 9h4 M3 15h4 M17 9h4 M17 15h4",
  more: "M5 12h.01 M12 12h.01 M19 12h.01",
  chev: "M9 6l6 6-6 6",
  ext: "M14 4h6v6 M20 4l-9 9 M18 14v6H4V6h6",
  note: "M5 3h10l4 4v14H5z M8 12h8 M8 16h8",
  link: "M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1 M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1",
  disk: "M12 3c5 0 9 1.3 9 3s-4 3-9 3-9-1.3-9-3 4-3 9-3z M3 6v6c0 1.7 4 3 9 3s9-1.3 9-3V6 M3 12v6c0 1.7 4 3 9 3s9-1.3 9-3v-6",
  bolt: "M3 14l9-11 1 7h8l-9 11-1-7z",
  lock: "M6 11h12v9H6z M8 11V8a4 4 0 018 0v3",
  discord: "M7 8c3-1.5 7-1.5 10 0 1.5 3 2 6 1.5 9-1.5 1-3 1.7-4.5 2l-1-2c-1 .2-2 .2-3 0l-1 2c-1.5-.3-3-1-4.5-2C5 14 5.5 11 7 8z M9.5 13h.01 M14.5 13h.01",
};
function ic(name, size) {
  const s = sv("svg", { viewBox: "0 0 24 24", width: size || 18, height: size || 18, fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", class: "ic", "aria-hidden": "true" });
  s.append(sv("path", { d: ICONS[name] || ICONS.info }));
  return s;
}

/* ------------------------------------------------------------------ formatting */
const fmtDur = (s) => { s = Math.floor(s || 0); const d = Math.floor(s / 86400), hr = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d}d ${hr}h` : hr ? `${hr}h ${m}m` : `${m}m`; };
const fmtBytes = (n) => { const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; n = n || 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return `${n.toFixed(i ? 1 : 0)} ${u[i]}`; };
const fmtLife = (v) => { if (v.suspended) return "Suspended"; if (!v.expires_at) return "Never expires"; const d = Math.ceil((v.expires_at * 1000 - Date.now()) / 864e5); return d > 0 ? `${d}d left` : "Expired"; };
const toMs = (ts) => (ts > 1e12 ? ts : ts * 1000);
function ago(ts) {
  if (!ts) return "never";
  const s = Math.round((Date.now() - toMs(ts)) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return new Date(toMs(ts)).toLocaleDateString();
}
const fullTime = (ts) => (ts ? new Date(toMs(ts)).toLocaleString() : "never");
const isUp = (v) => v.status === "running";
const statusKey = (v) => (v.suspended ? "suspended" : v.status || "unknown");
const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : null);
const initial = (name) => (String(name || "?").trim()[0] || "?").toUpperCase();

/* ------------------------------------------------------------------ network */
async function api(method, path, body) {
  const opt = { method, headers: { "X-AZ": "1" }, credentials: "same-origin" };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, opt); } catch (e) { throw new Error("Can't reach the server. Check your connection."); }
  let data = {};
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (res.status === 401) {
    if (S.me) { S.me = null; if (window.showLogin) window.showLogin(); }
    const err = new Error(data.error || "Please sign in."); err.status = 401; throw err;
  }
  if (!res.ok) { const err = new Error(data.error || `Error ${res.status}`); err.status = res.status; throw err; }
  return data;
}

/* ------------------------------------------------------------------ toasts */
function toast(msg, kind) {
  kind = kind === true ? "bad" : kind || "ok";
  const box = document.getElementById("toasts");
  while (box.children.length >= 4) box.firstChild.remove();
  const t = h("div", { class: "toast " + kind, role: "status" }, h("span", { class: "ti" }, ic(kind === "bad" ? "alert" : kind === "info" ? "info" : "check", 16)), h("span", { class: "tm" }, msg), h("i", { class: "tp" }));
  box.append(t);
  const kill = () => { t.classList.add("out"); setTimeout(() => t.remove(), 300); };
  t.addEventListener("click", kill);
  setTimeout(kill, kind === "bad" ? 6500 : 4000);
}
async function act(btn, fn, okMsg) {
  if (btn) { btn.disabled = true; btn.classList.add("busy"); }
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; }
  catch (e) { toast(e.message, "bad"); }
  finally { if (btn) { btn.disabled = false; btn.classList.remove("busy"); } }
}
function copyText(text) {
  const done = () => toast("Copied to clipboard", "info");
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => toast("Copy failed. Select the text manually.", "bad"));
  else toast("Copy isn't available here. Select the text manually.", "bad");
}
function copyable(text, label) {
  return h("button", { class: "copy", type: "button", title: "Click to copy", onclick: () => copyText(text) }, h("span", { class: "ct" }, text), ic("copy", 15), label ? h("small", {}, label) : null);
}
function codeBlock(text) {
  return h("div", { class: "codeblk" }, h("button", { class: "btn xs ghost", type: "button", onclick: () => copyText(text) }, ic("copy", 13), "Copy"), h("pre", {}, text));
}

/* ------------------------------------------------------------------ small components */
function countUp(el, to, opt) {
  opt = opt || {};
  const dec = opt.dec || 0, suf = opt.suffix || "", pre = opt.prefix || "";
  const fmt = (v) => pre + (opt.fmt ? opt.fmt(v) : v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec })) + suf;
  const from = typeof el._v === "number" ? el._v : 0;
  cancelAnimationFrame(el._raf);
  if (REDUCED || from === to) { el._v = to; el.textContent = fmt(to); return; }
  const t0 = performance.now(), dur = opt.dur || 900;
  const step = (now) => {
    const p = clamp((now - t0) / dur, 0, 1), e = 1 - Math.pow(1 - p, 3);
    el._v = from + (to - from) * e; el.textContent = fmt(el._v);
    if (p < 1) el._raf = requestAnimationFrame(step); else { el._v = to; el.textContent = fmt(to); }
  };
  el._raf = requestAnimationFrame(step);
}
function pillEl(key, text) { return h("span", { class: "pill " + key }, h("i", { class: "dot" }), text || key); }
function setPill(el, key, text) { el.className = "pill " + key; el.lastChild.textContent = text || key; }
function badge(text, kind, icon) { return h("span", { class: "badge " + (kind || ""), }, icon ? ic(icon, 12) : null, text); }
function chip(text, icon) { return h("span", { class: "chip" }, icon ? ic(icon, 13) : null, text); }
function meter(label, pct, right) {
  const p = clamp(pct || 0, 0, 100);
  const fill = h("i", { style: "width:0%" });
  const bar = h("div", { class: "bar" + (p > 85 ? " hot" : p > 65 ? " warm" : "") }, fill);
  const r = h("span", {}, right || `${p.toFixed(1)}%`);
  requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.width = p + "%"; }));
  const el = h("div", { class: "meter" }, h("div", { class: "t" }, h("span", {}, label), r), bar);
  el.set = (np, nr) => { const q = clamp(np || 0, 0, 100); fill.style.width = q + "%"; bar.className = "bar" + (q > 85 ? " hot" : q > 65 ? " warm" : ""); r.textContent = nr || `${q.toFixed(1)}%`; };
  return el;
}
function skeleton(lines, cls) { return h("div", { class: "skwrap " + (cls || "") }, Array.from({ length: lines || 3 }, (_, i) => h("div", { class: "sk", style: `width:${90 - i * 14}%` }))); }
function emptyState(icon, title, text, action) {
  return h("div", { class: "empty" }, h("div", { class: "eicon" }, ic(icon, 30)), h("h3", {}, title), h("p", {}, text), action || null);
}
function pageHead(title, sub, actions) {
  return h("div", { class: "ph" }, h("div", {}, h("h1", {}, title), sub ? h("p", { class: "sub" }, sub) : null), actions ? h("div", { class: "pha" }, actions) : null);
}
function btn(label, opts) {
  opts = opts || {};
  return h("button", { class: "btn " + (opts.cls || ""), type: opts.type || "button", title: opts.title, disabled: opts.disabled, onclick: opts.onclick }, opts.icon ? ic(opts.icon, opts.size || 16) : null, label ? h("span", {}, label) : null);
}
function toggle(on, onchange) {
  const i = h("input", { type: "checkbox" });
  i.checked = !!on;
  i.addEventListener("change", () => onchange && onchange(i.checked));
  const el = h("label", { class: "switch" }, i, h("span", { class: "knob" }));
  el.input = i;
  return el;
}
function field(label, input, hint) { return h("div", { class: "fld" }, h("label", {}, label), input, hint ? h("small", { class: "hint" }, hint) : null); }
function slider(label, min, max, val, unit) {
  const num = h("input", { type: "number", min, max, value: val, inputmode: "numeric" });
  const rng = h("input", { type: "range", min, max, value: val });
  const paint = () => { const p = ((+rng.value - min) / (max - min)) * 100; rng.style.setProperty("--p", p + "%"); };
  rng.addEventListener("input", () => { num.value = rng.value; paint(); });
  num.addEventListener("input", () => { rng.value = clamp(+num.value || min, min, max); paint(); });
  paint();
  const el = h("div", { class: "fld slid" }, h("label", {}, label, h("em", {}, unit)), h("div", { class: "srow" }, rng, num));
  el.get = () => +num.value; el.set = (v) => { num.value = v; rng.value = clamp(v, min, max); paint(); };
  return el;
}

/* ------------------------------------------------------------------ modals, dialogs, menus */
const modals = [];
function openModal(opt) {
  opt = opt || {};
  const body = h("div", { class: "mbody" });
  const head = h("div", { class: "mhead" }, opt.header || [h("h2", {}, opt.title || ""), opt.sub ? h("p", { class: "sub" }, opt.sub) : null]);
  const closeBtn = h("button", { class: "btn icon ghost mclose", type: "button", "aria-label": "Close", onclick: () => api2.close() }, ic("x", 18));
  const panel = h("div", { class: "modal " + (opt.cls || ""), role: "dialog", "aria-modal": "true" }, closeBtn, head, body);
  const overlay = h("div", { class: "overlay" }, panel);
  overlay.addEventListener("mousedown", (e) => { overlay._down = e.target === overlay; });
  overlay.addEventListener("click", (e) => { if (e.target === overlay && overlay._down && !opt.sticky) api2.close(); });
  const api2 = {
    el: panel, body, head, overlay,
    close() {
      if (overlay._closed) return; overlay._closed = true;
      modals.splice(modals.indexOf(api2), 1);
      if (opt.onClose) opt.onClose();
      overlay.classList.add("out"); setTimeout(() => overlay.remove(), 220);
      if (!modals.length) document.body.classList.remove("noscroll");
    },
  };
  if (opt.content) body.append(opt.content);
  document.body.append(overlay); document.body.classList.add("noscroll"); modals.push(api2);
  const first = panel.querySelector("input:not([type=checkbox]),textarea,select");
  if (first && opt.focus !== false) setTimeout(() => first.focus({ preventScroll: true }), 60);
  return api2;
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && modals.length) modals[modals.length - 1].close(); });

/* ask(): themed replacement for confirm()/prompt(). fields: [{key,label,type,value,placeholder,options,hint}] -> Promise<values|null> */
function ask(o) {
  return new Promise((resolve) => {
    let done = false;
    const inputs = {};
    const fl = (o.fields || []).map((f) => {
      let inp;
      if (f.type === "select") inp = h("select", {}, f.options.map((op) => h("option", { value: op.value }, op.label)));
      else if (f.type === "textarea") inp = h("textarea", { rows: 3, placeholder: f.placeholder || "" });
      else inp = h("input", { type: f.type || "text", placeholder: f.placeholder || "", inputmode: f.inputmode, autocomplete: "off", min: f.min, max: f.max });
      if (f.value !== undefined) inp.value = f.value;
      inputs[f.key] = inp;
      return field(f.label, inp, f.hint);
    });
    const finish = (v) => { if (done) return; done = true; m.close(); resolve(v); };
    const submit = h("button", { class: "btn " + (o.danger ? "dng" : "pri"), type: "button", onclick: () => {
      const vals = {}; for (const k of Object.keys(inputs)) vals[k] = inputs[k].value.trim();
      finish(vals);
    } }, o.icon ? ic(o.icon, 16) : null, o.confirm || "Confirm");
    const m = openModal({ title: o.title, cls: "small " + (o.danger ? "danger" : ""), onClose: () => { if (!done) { done = true; resolve(null); } },
      content: h("div", {}, o.text ? h("p", { class: "mtext" }, o.text) : null, fl, h("div", { class: "mfoot" }, h("button", { class: "btn ghost", type: "button", onclick: () => finish(null) }, "Cancel"), submit)) });
    m.el.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName !== "TEXTAREA") { e.preventDefault(); submit.click(); } });
  });
}

let openMenu = null;
function closeMenu() { if (openMenu) { openMenu.remove(); openMenu = null; } }
document.addEventListener("click", (e) => { if (openMenu && !openMenu.contains(e.target) && !(openMenu._anchor && openMenu._anchor.contains(e.target))) closeMenu(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
window.addEventListener("scroll", closeMenu, true);
function popMenu(anchor, items) {
  closeMenu();
  const m = h("div", { class: "menu", role: "menu" }, items.filter(Boolean).map((it) => it.sep ? h("hr", {}) :
    h("button", { class: "mi " + (it.cls || ""), type: "button", role: "menuitem", onclick: () => { closeMenu(); it.fn(); } }, it.icon ? ic(it.icon, 15) : null, it.label)));
  document.body.append(m);
  const r = anchor.getBoundingClientRect(), mh = m.offsetHeight, mw = m.offsetWidth;
  m.style.left = clamp(r.right - mw, 8, innerWidth - mw - 8) + "px";
  m.style.top = (r.bottom + mh + 12 > innerHeight ? Math.max(8, r.top - mh - 6) : r.bottom + 6) + "px";
  m._anchor = anchor; openMenu = m;
}

/* ------------------------------------------------------------------ safe markdown-ish formatter (DOM nodes only) */
function inlineMd(text) {
  const frag = document.createDocumentFragment();
  for (const part of String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
    if (!part) continue;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) frag.append(h("strong", {}, part.slice(2, -2)));
    else if (part.startsWith("`") && part.endsWith("`") && part.length > 2) frag.append(h("code", {}, part.slice(1, -1)));
    else frag.append(document.createTextNode(part));
  }
  return frag;
}
function renderMd(text) {
  const root = h("div", { class: "md" });
  const segs = String(text || "").split(/```/);
  segs.forEach((seg, i) => {
    if (i % 2 === 1) {
      const nl = seg.indexOf("\n");
      const first = nl >= 0 ? seg.slice(0, nl).trim() : "";
      const code = (nl >= 0 && /^[\w+-]{0,12}$/.test(first) ? seg.slice(nl + 1) : seg).replace(/\n$/, "");
      root.append(codeBlock(code));
      return;
    }
    let list = null;
    for (const raw of seg.split("\n")) {
      const line = raw.trimEnd();
      const li = /^\s*(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line);
      if (li) {
        const ordered = /^\s*\d/.test(line);
        if (!list || list.tagName !== (ordered ? "OL" : "UL")) { list = h(ordered ? "ol" : "ul", {}); root.append(list); }
        list.append(h("li", {}, inlineMd(li[1])));
        continue;
      }
      list = null;
      if (!line.trim()) { continue; }
      const hd = /^#{1,4}\s+(.*)$/.exec(line);
      root.append(hd ? h("div", { class: "mdh" }, inlineMd(hd[1])) : h("p", {}, inlineMd(line)));
    }
  });
  return root;
}
