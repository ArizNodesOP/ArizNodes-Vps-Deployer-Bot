"use strict";
/* Pages for everyone: Dashboard-lite, AI assistant, Commands, Account. */

/* ------------------------------------------------------------------ Dashboard-lite (members) */
async function pgDashLite(ctx) {
  const tiles = { n: statTile("server", "My servers", "#8b5cf6"), up: statTile("zap", "Running", "#34e5a0"), soon: statTile("clock", "Next expiry", "#ffc24b"), tier: statTile("gem", "Plan", "#ff5fa2") };
  const list = h("div", { class: "grid vgrid" }, skeleton(3));
  ctx.root.append(pageHead(`Welcome back, ${S.me.name}`, "Here is how your servers are doing."), h("div", { class: "stats stg" }, tiles.n, tiles.up, tiles.soon, tiles.tier),
    h("div", { class: "row sp", style: "margin:22px 0 12px" }, h("h2", { class: "sech", style: "margin:0" }, "Your servers"), h("a", { class: "more", href: "#/servers" }, "View all")), list,
    h("div", { class: "quick stg" }, [["terminal", "Commands", "#/commands", "Every bot command, searchable."], ["sparkles", "AI assistant", "#/ai", "Ask anything about ArizNodes."], ["user", "Account", "#/account", "Your profile and plan."]].map(([i, t, href, d]) => h("a", { class: "card lift qlink", href }, h("span", { class: "sicon" }, ic(i, 22)), h("div", {}, h("b", {}, t), h("small", { class: "mut" }, d))))));
  const cards = new Map();
  function paint() {
    const up = S.vps.filter(isUp).length, exp = S.vps.filter((v) => v.expires_at && !v.suspended).sort((a, b) => a.expires_at - b.expires_at)[0];
    countUp(tiles.n.num, S.vps.length); tiles.n.sub.textContent = "owned or shared with you";
    countUp(tiles.up.num, up); tiles.up.sub.textContent = `${S.vps.length - up} offline`;
    tiles.soon.num.classList.add("txt"); tiles.soon.num.textContent = exp ? fmtLife(exp) : "Never"; tiles.soon.sub.textContent = exp ? exp.container : "nothing expires";
    tiles.tier.num.classList.add("txt"); tiles.tier.num.textContent = S.tier ? (S.tier.premium ? "Premium" : "Member") : "Member"; tiles.tier.sub.textContent = S.tier && S.tier.premium ? "all perks unlocked" : "standard plan";
    if (!S.vps.length) { cards.clear(); list.replaceChildren(emptyState("server", "No servers yet", "An administrator creates servers and gives them to members.")); return; }
    if (!list.querySelector(".vcard") && !cards.size) list.replaceChildren();
    S.vps.slice(0, 4).forEach((v) => { let c = cards.get(v.id); if (!c) { c = vcard(v, openServer); cards.set(v.id, c); list.append(c); } else c.upd(v, S.stats[v.id]); });
  }
  async function load() { await refreshVps(); await refreshStats(); if (ctx.alive()) paint(); }
  await load().catch((e) => toast(e.message, "bad"));
  ctx.every(() => load().catch(() => 0), 8000);
}

/* ------------------------------------------------------------------ AI assistant */
const SUGGESTED = ["How do I deploy a server?", "My container has no internet. How do I fix it?", "What does premium give me?", "How do I add a node?", "How do I use the API?", "How do snapshots work?"];
async function pgAI(ctx) {
  const status = h("div", { class: "aistat" }), warn = h("div", {});
  const log = h("div", { class: "chatlog" }), input = h("textarea", { rows: 1, placeholder: "Ask about servers, commands, errors…", maxlength: 1500 });
  let busy = false;
  const send = h("button", { class: "btn pri icon sendbtn", type: "button", "aria-label": "Send", onclick: () => ask1(input.value) }, ic("send", 18));
  function bubble(role, content) {
    const b = h("div", { class: "msg " + role }, h("span", { class: "mav" }, role === "user" ? initial(S.me.name) : ic("sparkles", 16)), h("div", { class: "mb" }, content));
    log.append(b); log.scrollTo({ top: log.scrollHeight, behavior: REDUCED ? "auto" : "smooth" }); return b;
  }
  function drawAll() {
    log.replaceChildren();
    if (!S.chat.length) { log.append(h("div", { class: "aihello" }, h("div", { class: "aiorb" }, ic("sparkles", 34)), h("h2", {}, "Ask the ArizNodes assistant"), h("p", { class: "mut" }, "It has read the bot's source code and can explain commands, errors and setup."), h("div", { class: "sugg" }, SUGGESTED.map((s) => h("button", { class: "chip btnchip", type: "button", onclick: () => ask1(s) }, ic("sparkles", 13), s))))); return; }
    S.chat.forEach((m) => bubble(m.role, m.role === "user" ? m.text : renderMd(m.text)));
  }
  async function ask1(text) {
    text = (text || "").trim(); if (!text || busy) return;
    busy = true; send.disabled = true; input.value = ""; input.style.height = "";
    if (!S.chat.length) log.replaceChildren();
    S.chat.push({ role: "user", text }); bubble("user", text);
    const typing = bubble("bot", h("span", { class: "typing" }, h("i", {}), h("i", {}), h("i", {})));
    try { const r = await api("POST", "/api/ai", { question: text }); S.chat.push({ role: "bot", text: r.answer || "(no answer)" }); typing.remove(); if (ctx.alive()) bubble("bot", renderMd(r.answer || "(no answer)")); }
    catch (e) { typing.remove(); S.chat.push({ role: "bot", text: "Sorry, that failed: " + e.message }); if (ctx.alive()) bubble("bot", renderMd("Sorry, that failed: " + e.message)); toast(e.message, "bad"); }
    busy = false; send.disabled = false; if (ctx.alive()) input.focus();
  }
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask1(input.value); } });
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(140, input.scrollHeight) + "px"; });
  ctx.root.append(pageHead("AI assistant", "Answers grounded in the bot's own code", [status]), warn, h("div", { class: "card chat" }, log, h("div", { class: "composer" }, input, send)));
  drawAll();
  api("GET", "/api/ai/status").then((a) => {
    if (!ctx.alive()) return;
    const ready = a.state === "ready";
    status.replaceChildren(h("span", { class: "badge " + (ready ? "ok" : a.state === "training" ? "warn" : "") }, h("i", { class: "livedot" }), ready ? `Trained on ${(a.chunks || 0).toLocaleString()} code chunks` : a.state === "training" ? "Training…" : `Status: ${a.state}`), a.model ? badge(a.model, "cy") : null);
    if (!a.key) warn.replaceChildren(h("div", { class: "note warn", style: "margin-bottom:14px" }, ic("alert", 18), h("div", {}, "Local mode: no AI key is configured, so answers come from the built-in knowledge base only.")));
  }).catch(() => status.replaceChildren(badge("status unavailable", "")));
  input.focus();
}

/* ------------------------------------------------------------------ Commands */
async function pgCommands(ctx) {
  const q = h("input", { type: "search", placeholder: "Search commands…" }), chips = h("div", { class: "fchips scroll" }), out = h("div", {}), count = h("span", {});
  ctx.root.append(pageHead("Commands", count), h("div", { class: "toolbar" }, h("div", { class: "searchbox" }, ic("search", 16), q)), chips, out);
  out.append(h("div", { class: "grid cmdgrid" }, [1, 2, 3, 4, 5, 6].map(() => h("div", { class: "card" }, skeleton(3)))));
  const d = await api("GET", "/api/commands"); if (!ctx.alive()) return;
  const cats = new Map(); d.commands.forEach((c) => { if (!cats.has(c.category)) cats.set(c.category, { icon: c.icon, list: [] }); cats.get(c.category).list.push(c); });
  const names = [...cats.keys()].sort((a, b) => (a === "Admin" ? -1 : b === "Admin" ? 1 : 0));
  let cat = "";
  function cmdCard(c) {
    const usage = d.prefix + c.name + (c.usage ? " " + c.usage : "");
    return h("button", { class: "card cmd lift", type: "button", title: "Click to copy", onclick: () => copyText(usage) }, h("div", { class: "row sp" }, h("code", { class: "cname" }, d.prefix + c.name), c.slash ? badge("/slash", "cy") : null), h("div", { class: "cusage" }, usage),
      h("p", { class: "chelp" }, c.help || "No description."), c.aliases && c.aliases.length ? h("div", { class: "row wrap cgap" }, c.aliases.map((a) => h("span", { class: "chip" }, d.prefix + a))) : null);
  }
  function paint() {
    const term = q.value.trim().toLowerCase();
    chips.replaceChildren(h("button", { class: "fchip" + (!cat ? " on" : ""), type: "button", onclick: () => { cat = ""; paint(); } }, "All", h("em", {}, String(d.total))), ...names.map((n) => h("button", { class: "fchip" + (cat === n ? " on" : ""), type: "button", onclick: () => { cat = n; paint(); } }, cats.get(n).icon + " " + n, h("em", {}, String(cats.get(n).list.length)))));
    let shown = 0; const secs = [];
    for (const n of names) {
      if (cat && cat !== n) continue;
      const list = cats.get(n).list.filter((c) => !term || [c.name, c.help, c.category, ...(c.aliases || [])].join(" ").toLowerCase().includes(term));
      if (!list.length) continue; shown += list.length;
      secs.push(h("section", { class: "cmdsec" }, h("h3", { class: "sech" }, cats.get(n).icon + " " + n, h("em", {}, String(list.length))), h("div", { class: "grid cmdgrid" }, list.map(cmdCard))));
    }
    count.textContent = `${shown} of ${d.total} commands • prefix ${d.prefix}`;
    out.replaceChildren(...(secs.length ? secs : [emptyState("search", "No commands found", "Try a different word.")]));
  }
  q.addEventListener("input", debounce(paint, 120)); paint();
}

/* ------------------------------------------------------------------ Account */
function pgAccount(ctx) {
  const t = S.tier || { tier: "member", premium: false };
  const av = S.me.avatar ? h("img", { class: "bigav", src: S.me.avatar, alt: "" }) : h("span", { class: "bigav ph" }, initial(S.me.name));
  if (av.tagName === "IMG") av.addEventListener("error", () => av.replaceWith(h("span", { class: "bigav ph" }, initial(S.me.name))));
  ctx.root.append(pageHead("Account", "Your profile on ArizNodes"),
    h("div", { class: "grid2 stg" }, h("div", { class: "card profile lift" }, av, h("h2", {}, S.me.name), h("div", { class: "row wrap cgap center" }, badge(S.me.is_admin ? "Administrator" : "Member", S.me.is_admin ? "vio" : "", "shield"), t.premium ? badge("Premium", "gold", "gem") : badge("Standard plan", "")), h("div", { style: "margin-top:16px" }, copyable(String(S.me.id), "Discord ID"))),
      h("div", { class: "card" }, h("h3", { class: "ctitle" }, "Your plan"), h("div", { class: "facts one" },
        h("div", { class: "fact" }, h("span", { class: "fi" }, ic("gem", 16)), h("div", {}, h("small", {}, "Tier"), h("b", {}, t.tier))), h("div", { class: "fact" }, h("span", { class: "fi" }, ic("server", 16)), h("div", {}, h("small", {}, "Server limit when self-deploying"), h("b", {}, String(S.me.self_limit || 0))))),
        h("p", { class: "mut small", style: "margin:14px 0" }, t.premium ? "Premium is active: 15 snapshots per server, auto-renew and premium tools." : "Premium gives 15 snapshots instead of 5, auto-renew and premium tools. Ask an administrator."),
        btn("Sign out", { cls: "dng", icon: "logout", onclick: (e) => act(e.currentTarget, async () => { await api("POST", "/api/logout", {}).catch(() => 0); S.me = null; window.showLogin(); }) }))));
}
