"use strict";
/* Admin pages: Dashboard, Nodes, Users, Premium, API keys, Audit, Health, Settings. */

const HCOLORS = { cpu: "#8b5cf6", ram: "#22d3ee", disk: "#ff5fa2", load: "#ffc24b" };
const pushHist = (arr, v) => { arr.push(+v || 0); while (arr.length > 60) arr.shift(); };

function statTile(icon, label, color) {
  const num = h("b", { class: "snum" }), sub = h("small", { class: "ssub" }, " ");
  const el = h("div", { class: "card stat lift", style: `--c:${color}` }, h("span", { class: "sicon" }, ic(icon, 22)), h("div", { class: "sbody" }, h("small", { class: "slabel" }, label), num, sub));
  el.num = num; el.sub = sub;
  return el;
}

/* ------------------------------------------------------------------ health + fixes */
async function runFix(f) {
  const go = await ask({ title: f.title, text: `${f.note || ""} This runs on the host machine.`, confirm: "Apply fix", icon: "tool" });
  if (!go) return;
  const pending = toast("Applying fix…", "info");
  try {
    const r = await api("POST", `/api/admin/fix/${encodeURIComponent(f.key)}`, {});
    openModal({ title: r.rc === 0 ? "Fix applied" : `Fix finished with exit code ${r.rc}`, sub: f.title, cls: "wide", content: h("div", {}, h("div", { class: "note " + (r.rc === 0 ? "ok" : "warn") }, ic(r.rc === 0 ? "check" : "alert", 16), h("div", {}, r.rc === 0 ? "The command finished successfully." : "The command reported a problem. Read the output below.")), h("div", { class: "term", style: "margin-top:12px;max-height:340px" }, r.output || "(no output)")) });
  } catch (e) { toast(e.message, "bad"); }
  return pending;
}
function fixRow(f) {
  return h("div", { class: "fixrow" }, h("span", { class: "fi" }, ic("tool", 16)), h("div", { class: "grow" }, h("b", {}, f.title), h("small", { class: "mut" }, f.note || "")), btn("Apply", { cls: "pri sm", icon: "zap", onclick: () => runFix(f) }));
}
function healthPanel(full) {
  const el = h("div", { class: "card healthcard" + (full ? " full" : "") });
  async function load() {
    if (!el.firstChild) el.append(skeleton(4));
    const d = await api("GET", "/api/admin/health");
    const total = d.checks.length, okN = d.checks.filter((c) => c.ok).length, all = okN === total;
    const strip = h("div", { class: "hstrip " + (all ? "ok" : "warn") }, h("span", { class: "hbadge" }, ic(all ? "check" : "alert", 22)), h("div", { class: "grow" }, h("b", {}, all ? "Everything looks healthy" : `${total - okN} of ${total} checks need attention`), h("small", { class: "mut" }, `${okN}/${total} checks passing • ${d.errors.length} recent warning${d.errors.length === 1 ? "" : "s"}`)),
      btn("Re-check", { cls: "ghost sm", icon: "restart", onclick: (e) => act(e.currentTarget, load) }));
    const checks = h("div", { class: "checks" }, d.checks.map((c) => h("div", { class: "check " + (c.ok ? "ok" : "bad") }, ic(c.ok ? "check" : "x", 14), h("span", {}, c.text))));
    const errs = d.errors.length ? h("div", { class: "errs" }, h("h4", {}, "Recent errors"), d.errors.slice().reverse().slice(0, full ? 12 : 3).map((x) => h("div", { class: "errrow" }, h("div", { class: "row sp wrap cgap" }, h("span", { class: "row cgap" }, badge(x.level, x.level === "WARNING" ? "warn" : "bad"), h("span", { class: "mut small mono" }, x.logger)), h("small", { class: "mut", title: fullTime(x.ts) }, ago(x.ts))), h("div", { class: "emsg" }, x.msg),
      full && x.tb ? h("details", {}, h("summary", {}, "Traceback"), h("pre", { class: "tb" }, x.tb)) : null))) : null;
    const fixes = d.fixes && d.fixes.length ? h("div", { class: "fixes" }, h("h4", {}, "Fixes"), d.fixes.map(fixRow)) : null;
    el.replaceChildren(strip, checks, errs, fixes);
    return d;
  }
  return { el, load };
}

/* ------------------------------------------------------------------ Dashboard */
async function pgDashboard(ctx) {
  if (!S.me.is_admin) return pgDashLite(ctx);
  const T = { servers: statTile("server", "Servers", "#8b5cf6"), owners: statTile("users", "Owners", "#22d3ee"), nodes: statTile("nodes", "Nodes", "#ff5fa2"), lxd: statTile("cpu", "LXD version", "#34e5a0") };
  T.lxd.num.classList.add("txt");
  const charts = {}, vals = {};
  const defs = [["cpu", "CPU", "cpu", "pct", "%"], ["ram", "Memory", "layers", "pct", "%"], ["disk", "Disk", "disk", "pct", "%"], ["load", "Load average", "pulse", "", ""]];
  const chartCards = defs.map(([k, label, icon, pct, unit]) => {
    charts[k] = areaChart({ color: HCOLORS[k], height: 150, pct: !!pct, unit, top: pct ? 20 : 1, label: label + " history", fmt: (v) => v.toFixed(pct ? 1 : 2) + unit });
    vals[k] = { v: h("b", { class: "cval" }, "–"), s: h("small", { class: "mut" }, "") };
    charts[k].setData(S.hist[k]);
    return h("div", { class: "card chartcard lift", style: `--c:${HCOLORS[k]}` }, h("div", { class: "chead" }, h("span", { class: "cttl" }, ic(icon, 16), label), vals[k].v), charts[k].el, vals[k].s);
  });
  const dn = donut(150, 17), legend = h("div", { class: "legend" });
  const nodeList = h("div", { class: "nodebars" });
  const feed = h("div", { class: "feed" }, skeleton(5));
  const hp = healthPanel(false);
  const sub = h("span", {}, "Connecting…");
  const live = h("span", { class: "livepill" }, h("i", { class: "livedot" }), "Live • 5s");

  ctx.root.append(
    pageHead("Dashboard", sub, [live, btn("Deploy", { cls: "pri", icon: "plus", onclick: () => { location.hash = "#/create"; } }), btn("Users", { cls: "ghost", icon: "users", onclick: () => { location.hash = "#/users"; } }), btn("Ask AI", { cls: "ghost", icon: "sparkles", onclick: () => { location.hash = "#/ai"; } })]),
    h("div", { class: "stats stg" }, T.servers, T.owners, T.nodes, T.lxd),
    h("div", { class: "dgrid stg" },
      h("div", { class: "charts" }, chartCards),
      h("div", { class: "side2" },
        h("div", { class: "card lift" }, h("h3", { class: "ctitle" }, "Server status"), h("div", { class: "donutwrap" }, dn.el, legend)),
        h("div", { class: "card lift" }, h("h3", { class: "ctitle" }, "Node slots"), nodeList))),
    h("div", { class: "dgrid2 stg" },
      h("div", { class: "card lift" }, h("div", { class: "row sp" }, h("h3", { class: "ctitle" }, "Recent activity"), h("a", { class: "more", href: "#/audit" }, "View all")), feed),
      h("div", { class: "hwrap" }, h("div", { class: "row sp hh" }, h("h3", { class: "ctitle" }, "Health"), h("a", { class: "more", href: "#/health" }, "Details")), hp.el)));

  let nodeSig = "", nodeBars = {};
  async function poll() {
    const o = await api("GET", "/api/admin/overview"); if (!ctx.alive()) return;
    S.overview = o;
    const hs = o.host, ld = (hs.load || [0, 0, 0]);
    const vs = { cpu: hs.cpu, ram: hs.ram, disk: hs.disk, load: ld[0] };
    for (const k of Object.keys(vs)) { pushHist(S.hist[k], vs[k]); charts[k].push(vs[k]); countUp(vals[k].v, vs[k], { dec: k === "load" ? 2 : 1, suffix: k === "load" ? "" : "%" }); }
    vals.cpu.s.textContent = `${hs.cores} cores`;
    vals.ram.s.textContent = `${fmtBytes(hs.ram_used)} of ${fmtBytes(hs.ram_total)}`;
    vals.disk.s.textContent = `${fmtBytes(hs.disk_used)} of ${fmtBytes(hs.disk_total)}`;
    vals.load.s.textContent = `1m ${ld[0].toFixed(2)} • 5m ${ld[1].toFixed(2)} • 15m ${ld[2].toFixed(2)}`;
    sub.textContent = `Host up ${fmtDur(Date.now() / 1000 - hs.boot)} • ${hs.cores} cores`;
    countUp(T.servers.num, o.total); T.servers.sub.textContent = `${o.counts.running || 0} running`;
    countUp(T.owners.num, o.owners); T.owners.sub.textContent = "people with servers";
    const en = o.nodes.filter((n) => n.enabled).length, slots = o.nodes.reduce((a, n) => a + n.slots, 0), used = o.nodes.reduce((a, n) => a + n.used, 0);
    countUp(T.nodes.num, o.nodes.length); T.nodes.sub.textContent = `${en} enabled • ${used}/${slots} slots`;
    T.lxd.num.textContent = String(o.lxd || "n/a").replace(/^LXD\s*/i, ""); T.lxd.sub.textContent = "container engine";
    const run = o.counts.running || 0, stop = o.counts.stopped || 0, other = Math.max(0, o.total - run - stop);
    const segs = [{ label: "Running", value: run, color: "#34e5a0" }, { label: "Stopped", value: stop, color: "#ff5fa2" }, { label: "Other", value: other, color: "#ffc24b" }];
    dn.set(segs);
    legend.replaceChildren(...segs.map((s) => h("div", { class: "lg" }, h("i", { style: `background:${s.color};box-shadow:0 0 10px ${s.color}` }), h("span", {}, s.label), h("b", {}, String(s.value)))));
    const sig = o.nodes.map((n) => n.name).join("|");
    if (sig !== nodeSig) { nodeSig = sig; nodeBars = {}; nodeList.replaceChildren(...o.nodes.map((n) => { const m = meter(n.name, 0); nodeBars[n.name] = m; return h("div", { class: "nrow" }, m, h("small", { class: "mut" }, `${n.location || ""}${n.enabled ? "" : " • disabled"}`)); })); if (!o.nodes.length) nodeList.replaceChildren(h("div", { class: "mut small" }, "No nodes yet.")); }
    o.nodes.forEach((n) => nodeBars[n.name] && nodeBars[n.name].set(n.slots ? (n.used / n.slots) * 100 : 100, `${n.used}/${n.slots}`));
  }
  async function loadFeed() {
    const rows = await api("GET", "/api/admin/audit?limit=8"); if (!ctx.alive()) return;
    feed.replaceChildren(...(rows.length ? rows.map(feedItem) : [h("div", { class: "mut small" }, "Nothing happened yet.")]));
  }
  const errToast = (e) => { if (e.status !== 401) toast(e.message, "bad"); };
  poll().catch(errToast); loadFeed().catch(() => feed.replaceChildren(h("div", { class: "mut small" }, "Couldn't load activity.")));
  hp.load().catch((e) => hp.el.replaceChildren(emptyState("alert", "Health check failed", e.message)));
  ctx.every(() => poll().catch(() => 0), 5000); ctx.every(() => loadFeed().catch(() => 0), 30000); ctx.every(() => hp.load().catch(() => 0), 90000);
  ctx.onCleanup(() => Object.values(charts).forEach((c) => c.destroy()));
}
function actionKind(a) { return /ban|delete|revoke|remove|kill|fix/.test(a) ? "bad" : /deploy|create|add|give|grant/.test(a) ? "ok" : "vio"; }
function feedItem(r) {
  return h("div", { class: "fitem" }, h("i", { class: "fdot " + actionKind(r.action) }), h("div", { class: "grow" }, h("div", { class: "fa" }, h("span", { class: "acode" }, r.action), r.detail ? h("span", { class: "fd" }, r.detail) : null), h("small", { class: "mut" }, `by ${r.actor}`)), h("small", { class: "mut nowrap", title: fullTime(r.ts) }, ago(r.ts)));
}

/* ------------------------------------------------------------------ Nodes */
function pgNodes(ctx) {
  const grid = h("div", { class: "grid nodegrid stg" });
  const info = h("div", { class: "note info" }, ic("info", 18), h("div", {}, "Nodes are created on the host with ", h("code", {}, "sudo bash install.sh --create-node"), " (not from the website). Here you can tune slots, name, location and availability of existing nodes."));
  ctx.root.append(pageHead("Nodes", "Machines that run your servers"), info, grid);
  grid.append(h("div", { class: "card" }, skeleton(4)), h("div", { class: "card" }, skeleton(4)));
  const post = (id, body, msg) => api("POST", `/api/admin/nodes/${id}`, body).then(() => { if (msg) toast(msg); return load(); });
  function nodeCard(n) {
    const pct = n.slots ? (n.used / n.slots) * 100 : 100;
    const sw = toggle(n.enabled, (on) => act(null, () => post(n.id, { enabled: on }, on ? "Node enabled" : "Node disabled")).then(() => 0));
    return h("div", { class: "card node lift" + (n.enabled ? "" : " off") }, h("div", { class: "row sp" }, h("div", { class: "row cgap" }, h("span", { class: "nicon" }, ic("nodes", 20)), h("div", {}, h("b", { class: "nname" }, n.name), h("small", { class: "mut" }, n.location || "No location"))), sw),
      meter("Slots in use", pct, `${n.used} / ${n.slots}`),
      h("div", { class: "row wrap cgap", style: "margin-top:12px" }, badge(n.remote ? "remote node" : "local node", n.remote ? "vio" : ""), n.public_host ? badge(n.public_host, "cy", "globe") : badge("no public host", ""), n.enabled ? badge("accepting servers", "ok") : badge("disabled", "bad")),
      n.note ? h("p", { class: "mut small nnote" }, n.note) : null,
      h("div", { class: "row cgap", style: "margin-top:14px" }, btn("Edit", { cls: "ghost sm", icon: "sliders", onclick: () => editNode(n) })));
  }
  async function editNode(n) {
    const f = await ask({ title: `Edit ${n.name}`, confirm: "Save node", icon: "check", fields: [
      { key: "name", label: "Name", value: n.name }, { key: "location", label: "Location", value: n.location }, { key: "slots", label: "Slots (max servers)", type: "number", value: n.slots, min: 0, max: 500 },
      { key: "public_host", label: "Public host", value: n.public_host, hint: "Hostname or IP members use to connect." }, { key: "note", label: "Note", value: n.note, type: "textarea" }] });
    if (!f) return;
    act(null, () => post(n.id, { name: f.name, location: f.location, slots: +f.slots, public_host: f.public_host, note: f.note }, "Node saved"));
  }
  async function load() {
    const nodes = await api("GET", "/api/admin/nodes"); if (!ctx.alive()) return;
    grid.replaceChildren(...(nodes.length ? nodes.map(nodeCard) : [emptyState("nodes", "No nodes found", "Create one on the host with the install script, then refresh.")]));
  }
  return load().catch((e) => grid.replaceChildren(emptyState("alert", "Couldn't load nodes", e.message))).then(() => ctx.every(() => load().catch(() => 0), 20000));
}

/* ------------------------------------------------------------------ Users */
function userBadges(u) {
  return h("div", { class: "row wrap cgap" }, u.owner ? badge("owner", "pk", "shield") : null, u.admin && !u.owner ? badge("admin", "vio", "shield") : null, u.premium ? badge("premium", "gold", "gem") : null, u.banned ? badge("banned", "bad") : null, u.noprefix ? badge("no-prefix", "cy") : null);
}
async function userCall(body, msg) {
  await api("POST", "/api/admin/users", body); toast(msg);
}
function userMenu(u, reload) {
  const id = u.id, run = (b, msg) => act(null, async () => { await userCall({ user_id: id, ...b }, msg); await reload(); });
  return [
    u.banned ? { label: "Unban user", icon: "check", fn: () => run({ action: "unban" }, "User unbanned") } : (u.owner ? null : { label: "Ban user…", icon: "x", cls: "danger", fn: async () => { const f = await ask({ title: `Ban ${u.name || id}?`, text: "They are signed out right away and can't log in.", confirm: "Ban", danger: true, fields: [{ key: "reason", label: "Reason (optional)", placeholder: "Why are they banned?" }] }); if (f) run({ action: "ban", reason: f.reason }, "User banned"); } }),
    { sep: true },
    u.premium ? { label: "Revoke premium", icon: "gem", fn: () => run({ action: "premium_revoke" }, "Premium revoked") } : { label: "Give premium…", icon: "gem", fn: () => givePremium(id, u.name, reload) },
    u.noprefix ? { label: "Revoke no-prefix", icon: "terminal", fn: () => run({ action: "noprefix_revoke" }, "No-prefix revoked") } : { label: "Grant no-prefix", icon: "terminal", fn: () => run({ action: "noprefix_give" }, "No-prefix granted") },
    { sep: true },
    u.admin ? (u.owner ? null : { label: "Remove admin", icon: "shield", cls: "danger", fn: () => run({ action: "admin_remove" }, "Admin removed") }) : { label: "Make admin", icon: "shield", fn: () => run({ action: "admin_add" }, "Admin added") },
    { label: "Copy user ID", icon: "copy", fn: () => copyText(id) },
  ];
}
async function givePremium(id, name, reload) {
  const f = await ask({ title: `Give premium${name ? " to " + name : ""}`, text: "Premium unlocks 15 snapshots, auto-renew and premium tools.", confirm: "Give premium", icon: "gem", fields: [{ key: "days", label: "Days (0 = lifetime)", type: "number", value: 30, min: 0, max: 3650, inputmode: "numeric" }] });
  if (!f) return;
  act(null, async () => { await userCall({ action: "premium_give", user_id: id, days: +f.days }, "Premium given"); await reload(); });
}
function avatarDot(name) { return h("span", { class: "adot" }, initial(name)); }

function pgUsers(ctx) {
  let users = [], filter = "all";
  const q = h("input", { type: "search", placeholder: "Search name or Discord ID…" });
  const body = h("tbody", {}), count = h("span", {});
  const chips = h("div", { class: "fchips" });
  const FILTERS = [["all", "All"], ["admin", "Admins"], ["premium", "Premium"], ["banned", "Banned"], ["noprefix", "No-prefix"]];
  const tbl = h("table", { class: "tbl rt" }, h("thead", {}, h("tr", {}, ["User", "Discord ID", "Servers", "Roles", ""].map((t) => h("th", {}, t)))), body);
  function paint() {
    chips.replaceChildren(...FILTERS.map(([k, l]) => h("button", { class: "fchip" + (filter === k ? " on" : ""), type: "button", onclick: () => { filter = k; paint(); } }, l, h("em", {}, String(k === "all" ? users.length : users.filter((u) => u[k]).length)))));
    const term = q.value.trim().toLowerCase();
    const rows = users.filter((u) => (filter === "all" || u[filter]) && (!term || (u.name || "").toLowerCase().includes(term) || u.id.includes(term)));
    count.textContent = `${rows.length} of ${users.length} users`;
    body.replaceChildren(...rows.map((u) => h("tr", {}, h("td", { "data-l": "User" }, h("div", { class: "row cgap" }, avatarDot(u.name), h("div", {}, h("b", {}, u.name || "Unknown user"), u.banned && u.ban_reason ? h("div", { class: "mut small" }, "Reason: " + u.ban_reason) : null, u.premium ? h("div", { class: "mut small" }, u.premium_until ? "Premium until " + new Date(toMs(u.premium_until)).toLocaleDateString() : "Premium for life") : null))),
      h("td", { "data-l": "Discord ID" }, copyable(u.id)), h("td", { "data-l": "Servers" }, String(u.servers)), h("td", { "data-l": "Roles" }, userBadges(u)),
      h("td", { class: "ta" }, h("button", { class: "btn icon ghost", type: "button", "aria-label": "Actions", onclick: (e) => popMenu(e.currentTarget, userMenu(u, load)) }, ic("more", 18))))));
    if (!rows.length) body.replaceChildren(h("tr", {}, h("td", { colSpan: 5 }, emptyState("users", "No users found", "Try another search or filter."))));
  }
  async function load() { users = await api("GET", "/api/admin/users"); if (ctx.alive()) paint(); }
  q.addEventListener("input", paint);
  const manage = btn("Manage by ID", { cls: "pri", icon: "plus", onclick: async () => {
    const f = await ask({ title: "Manage a user by ID", confirm: "Apply", icon: "check", fields: [
      { key: "user_id", label: "Discord user ID", inputmode: "numeric", placeholder: "e.g. 123456789012345678" },
      { key: "action", label: "Action", type: "select", options: [["premium_give", "Give premium"], ["premium_revoke", "Revoke premium"], ["noprefix_give", "Grant no-prefix"], ["noprefix_revoke", "Revoke no-prefix"], ["ban", "Ban"], ["unban", "Unban"], ["admin_add", "Make admin (owner only)"], ["admin_remove", "Remove admin (owner only)"]].map(([value, label]) => ({ value, label })) },
      { key: "days", label: "Days (premium only, 0 = lifetime)", type: "number", value: 30 }] });
    if (!f) return;
    act(null, async () => { await userCall({ action: f.action, user_id: f.user_id, days: +f.days, reason: "" }, "Done"); await load(); });
  } });
  ctx.root.append(pageHead("Users", count, [manage]), h("div", { class: "toolbar" }, h("div", { class: "searchbox" }, ic("search", 16), q), chips), h("div", { class: "card tablecard" }, tbl));
  body.append(h("tr", {}, h("td", { colSpan: 5 }, skeleton(4))));
  return load().catch((e) => toast(e.message, "bad"));
}

/* ------------------------------------------------------------------ Premium */
function pgPremium(ctx) {
  const list = h("div", { class: "plist2" }), tot = h("b", { class: "snum" }, "0"), info = h("p", { class: "mut" }, "");
  const uid = h("input", { placeholder: "Discord user ID", inputmode: "numeric" }), days = h("input", { type: "number", min: 0, max: 3650, value: 30 });
  let users = [];
  function paint() {
    const p = users.filter((u) => u.premium);
    countUp(tot, p.length);
    list.replaceChildren(...(p.length ? p.map((u) => h("div", { class: "prow2" }, avatarDot(u.name), h("div", { class: "grow" }, h("b", {}, u.name || "Unknown user"), h("small", { class: "mut mono" }, u.id)),
      badge(u.premium_until ? "until " + new Date(toMs(u.premium_until)).toLocaleDateString() : "lifetime", "gold", "gem"),
      btn("Extend", { cls: "ghost sm", onclick: () => givePremium(u.id, u.name, load) }), btn("Revoke", { cls: "ghost sm", onclick: () => act(null, async () => { await userCall({ action: "premium_revoke", user_id: u.id }, "Premium revoked"); await load(); }) }))) : [emptyState("gem", "No premium members yet", "Give premium to a member with the form on the right.")]));
  }
  async function load() { users = await api("GET", "/api/admin/users"); if (ctx.alive()) paint(); }
  const perks = [["camera", "15 snapshots", "Premium members keep 15 snapshots per server instead of 5."], ["restart", "Auto-renew", "Servers renew themselves before they expire."], ["tool", "Premium tools", "Extra bot commands and installers unlock."]];
  ctx.root.append(pageHead("Premium", "Reward your community with perks"),
    h("div", { class: "perks stg" }, perks.map(([i, t, d]) => h("div", { class: "card perk lift" }, h("span", { class: "sicon gold" }, ic(i, 22)), h("div", {}, h("b", {}, t), h("small", { class: "mut" }, d)))), h("div", { class: "card perk lift" }, h("span", { class: "sicon gold" }, ic("gem", 22)), h("div", {}, h("small", { class: "slabel" }, "Premium members"), tot))),
    h("div", { class: "split rev" },
      h("div", { class: "card" }, h("h3", { class: "ctitle" }, "Premium members"), list),
      h("div", { class: "card form" }, h("h3", { class: "ctitle" }, "Give premium"), field("Discord user ID", uid), field("Days (0 = lifetime)", days),
        btn("Give premium", { cls: "pri", icon: "gem", onclick: (e) => act(e.currentTarget, async () => { await userCall({ action: "premium_give", user_id: uid.value.trim(), days: +days.value }, "Premium given"); uid.value = ""; await load(); }) }), info)));
  api("GET", "/api/admin/settings").then((s) => { if (ctx.alive() && s.premium_info) { info.textContent = "Shown to members: " + s.premium_info; } }).catch(() => 0);
  return load().catch((e) => toast(e.message, "bad"));
}

/* ------------------------------------------------------------------ API keys */
function pgApiKeys(ctx) {
  const body = h("tbody", {}), links = h("div", { class: "grid linkgrid" });
  const origin = location.origin;
  const tbl = h("table", { class: "tbl rt" }, h("thead", {}, h("tr", {}, ["Name", "Key", "Scopes", "Uses", "Last used", "Created", "Status", ""].map((t) => h("th", {}, t)))), body);
  async function load() {
    const keys = await api("GET", "/api/admin/apikeys"); if (!ctx.alive()) return;
    body.replaceChildren(...(keys.length ? keys.map((k) => h("tr", { class: k.revoked ? "dim" : "" }, h("td", { "data-l": "Name" }, h("b", {}, k.name)), h("td", { "data-l": "Key" }, h("code", { class: "kp" }, k.prefix + "…")),
      h("td", { "data-l": "Scopes" }, h("div", { class: "row wrap cgap" }, String(k.scopes).split(",").map((s) => badge(s, s === "deploy" ? "bad" : s === "manage" ? "vio" : "cy")))), h("td", { "data-l": "Uses" }, k.uses.toLocaleString()),
      h("td", { "data-l": "Last used", title: fullTime(k.last_used) }, k.last_used ? ago(k.last_used) : "Never"), h("td", { "data-l": "Created", title: fullTime(k.created_at) }, ago(k.created_at)),
      h("td", { "data-l": "Status" }, k.revoked ? badge("revoked", "bad") : badge("active", "ok")),
      h("td", { class: "ta" }, k.revoked ? "" : btn("Revoke", { cls: "ghost sm", icon: "trash", onclick: async (e) => { const b = e.currentTarget; if (await ask({ title: `Revoke "${k.name}"?`, text: "Anything using this key stops working immediately.", confirm: "Revoke", danger: true })) act(b, async () => { await api("DELETE", `/api/admin/apikeys/${k.id}`); await load(); }, "Key revoked"); } })))) :
      [h("tr", {}, h("td", { colSpan: 8 }, emptyState("key", "No API keys yet", "Create a key so another bot or script can talk to ArizNodes."))) ]));
  }
  async function loadLinks() {
    const ls = await api("GET", "/api/admin/links"); if (!ctx.alive()) return;
    links.replaceChildren(...(ls.length ? ls.map((l) => h("div", { class: "card lift linkcard" }, h("div", { class: "row sp" }, h("b", {}, l.name), l.last_ok ? badge("seen " + ago(l.last_ok), "ok") : badge("never seen", "")), h("div", { class: "mut small mono wrapany" }, l.url))) : [h("div", { class: "mut small" }, "No linked bots yet.")]));
  }
  async function create() {
    const name = h("input", { placeholder: "e.g. Backup bot", maxlength: 40 });
    const scopes = { read: toggle(true), manage: toggle(false), deploy: toggle(false) };
    const desc = { read: "Read servers, nodes and stats", manage: "Start, stop and restart servers", deploy: "Create servers (bot owner only)" };
    const m = openModal({ title: "Create API key", sub: "Keys are shown once. Store them somewhere safe.", cls: "small" });
    const go = btn("Create key", { cls: "pri", icon: "key", onclick: (e) => act(e.currentTarget, async () => {
      const sc = Object.keys(scopes).filter((k) => scopes[k].input.checked); if (!sc.length) throw new Error("Pick at least one scope.");
      const r = await api("POST", "/api/admin/apikeys", { name: name.value.trim() || "key", scopes: sc.join(",") });
      m.close(); showKey(r); await load();
    }) });
    m.body.append(field("Name", name), h("div", { class: "scopes" }, Object.keys(scopes).map((k) => h("div", { class: "scoperow" }, h("div", {}, h("b", {}, k), h("small", { class: "mut" }, desc[k])), scopes[k]))), h("div", { class: "mfoot" }, btn("Cancel", { cls: "ghost", onclick: () => m.close() }), go));
    name.focus();
  }
  function showKey(r) {
    openModal({ title: "Your new API key", cls: "small", sticky: true, content: h("div", {}, h("div", { class: "note warn" }, ic("alert", 18), h("div", {}, r.note || "Copy it now. It is never shown again.")), h("label", { class: "lbl", style: "margin-top:14px" }, "Secret key"), copyable(r.key),
      h("p", { class: "mut small" }, "Scopes: " + (r.scopes || []).join(", ")), h("div", { class: "mfoot" }, btn("I saved it", { cls: "pri", icon: "check", onclick: (e) => e.currentTarget.closest(".overlay").querySelector(".mclose").click() }))) });
  }
  const endpoints = [
    ["GET", "/api/v1/ping", "read", "Check that the API and your key work.", `curl -H "Authorization: Bearer YOUR_KEY" ${origin}/api/v1/ping`],
    ["GET", "/api/v1/stats", "read", "Totals: servers, running, nodes, slots, owners.", `curl -H "Authorization: Bearer YOUR_KEY" ${origin}/api/v1/stats`],
    ["GET", "/api/v1/nodes", "read", "List nodes with slot usage.", `curl -H "Authorization: Bearer YOUR_KEY" ${origin}/api/v1/nodes`],
    ["GET", "/api/v1/vps", "read", "List every server (never includes passwords).", `curl -H "Authorization: Bearer YOUR_KEY" ${origin}/api/v1/vps`],
    ["GET", "/api/v1/vps/{id}", "read", "One server by ID.", `curl -H "Authorization: Bearer YOUR_KEY" ${origin}/api/v1/vps/12`],
    ["POST", "/api/v1/vps/{id}/power", "manage", "Power a server. action: start, stop or restart.", `curl -X POST -H "Authorization: Bearer YOUR_KEY" -H "Content-Type: application/json" \\\n  -d '{"action":"restart"}' ${origin}/api/v1/vps/12/power`],
  ];
  const docs = h("div", { class: "docs stg" }, endpoints.map(([m, p, sc, d, c]) => h("div", { class: "card ep lift" }, h("div", { class: "row sp wrap cgap" }, h("div", { class: "row cgap" }, h("span", { class: "meth " + m.toLowerCase() }, m), h("code", { class: "epath" }, p)), badge("scope: " + sc, sc === "manage" ? "vio" : "cy")), h("p", { class: "mut small" }, d), codeBlock(c))));
  ctx.root.append(pageHead("API keys", "Let other bots and scripts use ArizNodes", [btn("Create key", { cls: "pri", icon: "plus", onclick: create })]),
    h("div", { class: "card tablecard" }, tbl),
    h("h2", { class: "sech" }, "Linked bots"), links,
    h("h2", { class: "sech" }, "API reference"), h("p", { class: "mut" }, `Base URL: ${origin}  •  Send the key as a Bearer token  •  120 requests per minute per key.`), docs);
  body.append(h("tr", {}, h("td", { colSpan: 8 }, skeleton(3))));
  loadLinks().catch(() => links.replaceChildren(h("div", { class: "mut small" }, "Couldn't load linked bots.")));
  return load().catch((e) => toast(e.message, "bad"));
}

/* ------------------------------------------------------------------ Audit log */
function pgAudit(ctx) {
  const q = h("input", { type: "search", placeholder: "Search actions and details…" }), body = h("tbody", {}), count = h("span", {});
  const tbl = h("table", { class: "tbl rt" }, h("thead", {}, h("tr", {}, ["When", "Actor", "Action", "Detail"].map((t) => h("th", {}, t)))), body);
  let seq = 0;
  async function load() {
    const my = ++seq, rows = await api("GET", `/api/admin/audit?limit=200&q=${encodeURIComponent(q.value.trim())}`);
    if (!ctx.alive() || my !== seq) return;
    count.textContent = `${rows.length} entr${rows.length === 1 ? "y" : "ies"}${q.value.trim() ? " matching" : ""}`;
    body.replaceChildren(...(rows.length ? rows.map((r) => h("tr", {}, h("td", { "data-l": "When", title: fullTime(r.ts), class: "nowrap" }, ago(r.ts)), h("td", { "data-l": "Actor", class: "mono" }, r.actor), h("td", { "data-l": "Action" }, h("span", { class: "acode " + actionKind(r.action) }, r.action)), h("td", { "data-l": "Detail", class: "wrapany" }, r.detail || ""))) :
      [h("tr", {}, h("td", { colSpan: 4 }, emptyState("list", "No entries", q.value.trim() ? "Nothing matches that search." : "The audit log is empty.")))]));
  }
  q.addEventListener("input", debounce(() => load().catch((e) => toast(e.message, "bad")), 300));
  ctx.root.append(pageHead("Audit log", count, [btn("Refresh", { cls: "ghost", icon: "restart", onclick: (e) => act(e.currentTarget, load) })]), h("div", { class: "toolbar" }, h("div", { class: "searchbox" }, ic("search", 16), q)), h("div", { class: "card tablecard" }, tbl));
  body.append(h("tr", {}, h("td", { colSpan: 4 }, skeleton(5))));
  return load().catch((e) => toast(e.message, "bad")).then(() => ctx.every(() => { if (!q.value.trim()) load().catch(() => 0); }, 20000));
}

/* ------------------------------------------------------------------ Health & AI fixes */
function pgHealth(ctx) {
  const hp = healthPanel(true);
  ctx.root.append(pageHead("Health & fixes", "Checks run on the host. Known problems come with a one-click fix."), hp.el);
  return hp.load().catch((e) => hp.el.replaceChildren(emptyState("alert", "Health check failed", e.message)));
}

/* ------------------------------------------------------------------ Settings */
async function pgSettings(ctx) {
  const s = await api("GET", "/api/admin/settings"); if (!ctx.alive()) return;
  const maint = toggle(s.maintenance), npf = toggle(s.noprefix_free);
  const status = h("input", { maxlength: 300, placeholder: "e.g. Watching your servers" }); status.value = s.status_text || "";
  const pinfo = h("textarea", { rows: 4, maxlength: 300, placeholder: "What members see about premium" }); pinfo.value = s.premium_info || "";
  const row = (title, text, sw) => h("div", { class: "setrow" }, h("div", {}, h("b", {}, title), h("small", { class: "mut" }, text)), sw);
  const save = btn("Save settings", { cls: "pri", icon: "check", onclick: (e) => act(e.currentTarget, async () => { await api("POST", "/api/admin/settings", { maintenance: maint.input.checked, noprefix_free: npf.input.checked, status_text: status.value, premium_info: pinfo.value }); }, "Settings saved") });
  const ro = (label, val) => h("div", { class: "fact" }, h("div", {}, h("small", {}, label), h("b", { class: "wrapany" }, val)));
  const fixBox = h("div", {}, skeleton(2));
  ctx.root.append(pageHead("Settings", "Changes apply right away", [save]),
    h("div", { class: "grid2 stg" },
      h("div", { class: "card" }, h("h3", { class: "ctitle" }, "Bot behavior"),
        row("Maintenance mode", "Only admins can sign in while this is on.", maint), row("Free no-prefix commands", "Let everyone use commands without the prefix.", npf), field("Bot status text", status), field("Premium info", pinfo)),
      h("div", { class: "card" }, h("h3", { class: "ctitle" }, "Read-only"), h("div", { class: "facts one" }, ro("Command prefix", s.prefix), ro("Dashboard URL", s.dash_url || "not set"), ro("AI model", (s.ai && s.ai.model) || "n/a"), ro("AI key", s.ai && s.ai.key ? "configured" : "not set (local mode)"), ro("AI auto-fix", s.ai && s.ai.autofix ? "on" : "off")),
        h("p", { class: "mut small", style: "margin-top:12px" }, "These are set in the .env file on the host.")),
      h("div", { class: "card span2" }, h("h3", { class: "ctitle" }, ic("tool", 17), "Network repair & fixes"), h("p", { class: "mut small" }, "One-click repairs that run on the host, such as restoring container internet or starting LXD."), fixBox)));
  api("GET", "/api/admin/health").then((d) => { if (!ctx.alive()) return; fixBox.replaceChildren(...(d.fixes && d.fixes.length ? d.fixes.map(fixRow) : [h("div", { class: "mut small" }, "No fixes available.")])); }).catch((e) => fixBox.replaceChildren(h("div", { class: "mut small" }, e.message)));
}
