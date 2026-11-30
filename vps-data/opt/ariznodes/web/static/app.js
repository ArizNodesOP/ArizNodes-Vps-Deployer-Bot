"use strict";
/* ArizNodes panel: router, shell, login. Page code lives in servers.js, admin.js, misc.js. */
const $app = document.getElementById("app");

const ROUTES = [
  { id: "dashboard", label: "Dashboard", icon: "dashboard", group: "Workspace", mount: pgDashboard },
  { id: "servers", label: "My servers", icon: "server", group: "Workspace", mount: pgServers },
  { id: "create", label: "Create server", icon: "create", group: "Workspace", admin: true, mount: pgCreate },
  { id: "all", label: "All servers", icon: "layers", group: "Administration", admin: true, mount: pgAll },
  { id: "nodes", label: "Nodes", icon: "nodes", group: "Administration", admin: true, mount: pgNodes },
  { id: "users", label: "Users", icon: "users", group: "Administration", admin: true, mount: pgUsers },
  { id: "premium", label: "Premium", icon: "gem", group: "Administration", admin: true, mount: pgPremium },
  { id: "apikeys", label: "API keys", icon: "key", group: "Administration", admin: true, mount: pgApiKeys },
  { id: "audit", label: "Audit log", icon: "list", group: "Administration", admin: true, mount: pgAudit },
  { id: "health", label: "Health & fixes", icon: "pulse", group: "Administration", admin: true, mount: pgHealth },
  { id: "settings", label: "Settings", icon: "sliders", group: "Administration", admin: true, mount: pgSettings },
  { id: "commands", label: "Commands", icon: "terminal", group: "Help", mount: pgCommands },
  { id: "ai", label: "AI assistant", icon: "sparkles", group: "Help", mount: pgAI },
  { id: "account", label: "Account", icon: "user", group: "Help", mount: pgAccount },
];
let cur = null, navTok = 0, shellEls = null;

function routeFromHash() {
  const id = (location.hash.replace(/^#\/?/, "").split(/[/?]/)[0] || "").toLowerCase();
  const r = ROUTES.find((x) => x.id === id);
  return r && (!r.admin || S.me.is_admin) ? r : ROUTES[0];
}

function navigate() {
  if (!S.me || !shellEls) return;
  const r = routeFromHash();
  if (location.hash !== "#/" + r.id) history.replaceState(null, "", "#/" + r.id);
  if (cur) { cur.cleanups.forEach((f) => { try { f(); } catch (e) { /* ignore */ } }); }
  closeMenu();
  const tok = ++navTok, timers = [];
  const ctx = {
    root: shellEls.view, alive: () => tok === navTok,
    onCleanup(fn) { this_c.push(fn); },
    every(fn, ms) { const t = setInterval(() => { if (tok === navTok && !document.hidden) fn(); }, ms); this_c.push(() => clearInterval(t)); },
  };
  const this_c = [() => timers.forEach(clearTimeout)];
  cur = { id: r.id, cleanups: this_c };
  shellEls.view.replaceChildren();
  shellEls.view.classList.remove("enter"); void shellEls.view.offsetWidth; shellEls.view.classList.add("enter");
  shellEls.nav.querySelectorAll(".nav").forEach((n) => n.classList.toggle("on", n.dataset.id === r.id));
  shellEls.tabs.querySelectorAll(".tabbtn").forEach((n) => n.classList.toggle("on", n.dataset.id === r.id));
  document.title = `${r.label} • ArizNodes`;
  document.body.classList.remove("drawer");
  window.scrollTo(0, 0);
  Promise.resolve().then(() => r.mount(ctx)).catch((e) => { if (tok === navTok && e.status !== 401) { shellEls.view.replaceChildren(emptyState("alert", "This page couldn't load", e.message || String(e))); } });
}

function userChip() {
  const av = S.me.avatar ? h("img", { src: S.me.avatar, alt: "" }) : h("span", { class: "adot" }, initial(S.me.name));
  if (av.tagName === "IMG") av.addEventListener("error", () => av.replaceWith(h("span", { class: "adot" }, initial(S.me.name))));
  return h("div", { class: "me" }, av, h("div", { class: "grow" }, h("b", {}, S.me.name), h("small", {}, S.me.is_admin ? "Administrator" : S.tier && S.tier.premium ? "Premium member" : "Member")),
    h("button", { class: "btn icon ghost", type: "button", title: "Sign out", "aria-label": "Sign out", onclick: async () => { await api("POST", "/api/logout", {}).catch(() => 0); S.me = null; showLogin(); } }, ic("logout", 17)));
}

function buildShell() {
  const nav = h("nav", { class: "side-nav" });
  let group = "";
  ROUTES.filter((r) => !r.admin || S.me.is_admin).forEach((r, i) => {
    if (r.group !== group) { group = r.group; nav.append(h("div", { class: "ngroup" }, r.group)); }
    nav.append(h("a", { class: "nav", href: "#/" + r.id, "data-id": r.id, style: `--i:${i}` }, ic(r.icon, 18), h("span", {}, r.label)));
  });
  const side = h("aside", { class: "side" }, h("a", { class: "logo", href: "#/" + (S.me.is_admin ? "dashboard" : "servers") }, h("img", { src: "/logo.svg", alt: "", width: 40, height: 40 }), h("div", {}, h("b", {}, "ArizNodes"), h("small", {}, "Control panel"))), nav, userChip());
  const view = h("main", { class: "view", id: "view" });
  const top = h("header", { class: "topbar" }, h("button", { class: "btn icon ghost", type: "button", "aria-label": "Menu", onclick: () => document.body.classList.toggle("drawer") }, ic("menu", 20)), h("a", { class: "logo sm", href: "#/dashboard" }, h("img", { src: "/logo.svg", alt: "", width: 30, height: 30 }), h("b", {}, "ArizNodes")), h("a", { class: "adot lnk", href: "#/account", "aria-label": "Account" }, initial(S.me.name)));
  const tabIds = ["dashboard", "servers", "ai", "commands"];
  const tabs = h("nav", { class: "tabbar" }, tabIds.map((id) => { const r = ROUTES.find((x) => x.id === id); return h("a", { class: "tabbtn", href: "#/" + id, "data-id": id }, ic(r.icon, 20), h("span", {}, r.label.replace("My ", ""))); }),
    h("button", { class: "tabbtn", type: "button", onclick: () => document.body.classList.toggle("drawer") }, ic("menu", 20), h("span", {}, "Menu")));
  const scrim = h("div", { class: "scrim", onclick: () => document.body.classList.remove("drawer") });
  $app.replaceChildren(h("div", { class: "shell" }, top, side, scrim, view, tabs));
  shellEls = { nav, view, tabs };
}

function showLogin() {
  if (cur) { cur.cleanups.forEach((f) => { try { f(); } catch (e) { /* ignore */ } }); cur = null; }
  navTok++; shellEls = null; modals.slice().forEach((m) => m.close());
  const q = new URLSearchParams(location.search).get("error");
  const msgs = { state: "Your login expired. Please try again.", discord: "Discord login failed. Please try again.", banned: "This account is banned.", maintenance: "Maintenance mode is on. Try again soon." };
  document.title = "Sign in • ArizNodes";
  const feats = [["server", "Servers on demand"], ["pulse", "Live stats"], ["terminal", "Browser console"], ["sparkles", "AI helper"]];
  $app.replaceChildren(h("div", { class: "hero" }, h("div", { class: "card login" },
    h("div", { class: "lgwrap" }, h("i", { class: "orbit o1" }), h("i", { class: "orbit o2" }), h("img", { src: "/logo.svg", alt: "ArizNodes", width: 120, height: 120 })),
    h("h1", { class: "gtext" }, "ArizNodes"), h("p", { class: "sub" }, "Your servers, one click away. Sign in with Discord to manage the servers you own or were given."),
    q ? h("div", { class: "note bad", role: "alert" }, ic("alert", 16), h("div", {}, msgs[q] || "Something went wrong.")) : null,
    h("a", { class: "btn discord big", href: "/login" }, ic("discord", 20), h("span", {}, "Continue with Discord")),
    h("p", { class: "mut small", style: "margin-top:16px" }, "We only read your Discord name and avatar."),
    h("div", { class: "lfeats" }, feats.map(([i, t], n) => h("span", { class: "chip", style: `--i:${n}` }, ic(i, 13), t))))));
}
window.showLogin = showLogin;

(async function init() {
  try { S.me = await api("GET", "/api/me"); } catch (e) { S.me = null; }
  if (!S.me) { showLogin(); return; }
  S.meta = null; refreshMeta();
  api("GET", "/api/tier").then((t) => { S.tier = t; const old = document.querySelector(".side .me"); if (old && shellEls) old.replaceWith(userChip()); }).catch(() => 0);
  buildShell();
  window.addEventListener("hashchange", navigate);
  navigate();
})();
