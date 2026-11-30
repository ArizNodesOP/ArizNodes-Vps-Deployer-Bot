"use strict";
/* Server pages: My servers, server modal, Create, All servers, job tracking. */

async function refreshMeta() { try { S.meta = await api("GET", "/api/meta"); } catch (e) { /* keep old */ } }
async function refreshVps() { S.vps = await api("GET", "/api/vps"); }
async function refreshStats() { try { S.stats = await api("GET", "/api/stats"); } catch (e) { /* ignore */ } }

function lifeBadge(v) {
  const txt = fmtLife(v);
  const soon = v.expires_at && !v.suspended && (v.expires_at * 1000 - Date.now()) < 3 * 864e5;
  return h("span", { class: "chip" + (soon || txt === "Expired" || v.suspended ? " warn" : "") }, ic("clock", 13), txt);
}

/* ------------------------------------------------------------------ job progress */
async function trackJob(jid, box, steps, onDone) {
  const total = steps.length;
  const fill = h("i", { style: "width:2%" });
  const list = h("ul", { class: "steps" });
  const note = h("div", { class: "jnote" });
  const pct = h("b", {}, "0%");
  box.replaceChildren(h("div", { class: "job card" }, h("div", { class: "jhead" }, h("span", {}, "Working on it"), pct), h("div", { class: "pbar" }, fill), list, note));
  for (;;) {
    if (!box.isConnected) return null;
    const j = await api("GET", `/api/jobs/${jid}`);
    const failed = j.state === "error", done = j.state === "done";
    const p = done ? 100 : Math.round((j.step / total) * 100);
    fill.style.width = Math.max(3, p) + "%"; pct.textContent = failed ? "failed" : p + "%";
    fill.parentElement.className = "pbar" + (failed ? " bad" : done ? " ok" : "");
    list.replaceChildren(...steps.map((s, i) => {
      const bad = failed && i === j.step, ok = !bad && (i < j.step || done), now = !bad && !ok && i === j.step;
      return h("li", { class: bad ? "bad" : ok ? "done" : now ? "now" : "" }, h("span", { class: "sic" }, bad ? ic("x", 14) : ok ? ic("check", 14) : now ? h("i", { class: "spinner" }) : h("i", { class: "pt" })), s);
    }));
    note.textContent = j.error || j.note || "";
    if (failed) throw new Error(j.error || "The job failed.");
    if (done) {
      toast("Finished!");
      const r = j.result || {};
      if (r.credentials) box.append(h("div", { class: "card creds" }, h("b", {}, "The owner has DMs closed. Hand them this:"), r.credentials.ssh ? copyable(r.credentials.ssh) : null, copyable("root / " + r.credentials.password)));
      if (r.warnings && r.warnings.length) box.append(h("div", { class: "note warn" }, ic("alert", 16), h("div", {}, r.warnings.join(" • "))));
      if (onDone) onDone(r);
      return r;
    }
    await sleep(1500);
  }
}

/* ------------------------------------------------------------------ cards */
function vcard(v, onOpen) {
  const pill = pillEl(statusKey(v), statusKey(v));
  const nodeLbl = h("span", { class: "mut small" }), nameEl = h("div", { class: "name" }), subEl = h("div", { class: "mut small" });
  const chips = h("div", { class: "row wrap cgap" });
  const live = h("div", { class: "cmeters" });
  const mc = meter("CPU", 0), mr = meter("RAM", 0);
  const off = h("div", { class: "offline" }, ic("power", 15), "Offline");
  const el = h("div", { class: "card vcard lift", role: "button", tabindex: 0, onclick: () => onOpen(v.id), onkeydown: (e) => { if (e.key === "Enter") onOpen(v.id); } }, h("div", { class: "row sp" }, pill, nodeLbl), nameEl, subEl, chips, live);
  el.upd = (nv, st) => {
    v = nv;
    setPill(pill, statusKey(v), statusKey(v));
    nodeLbl.textContent = `#${v.id} • ${v.node}`;
    nameEl.textContent = v.container;
    subEl.textContent = v.role === "shared" ? `shared by ${v.owner_name}` : v.role === "admin" ? `${v.os} • ${v.owner_name}` : v.os;
    chips.replaceChildren(chip(`${v.ram_gb} GB`, "cpu"), chip(`${v.cpu} vCPU`, "bolt"), chip(`${v.disk_gb} GB`, "disk"), lifeBadge(v));
    if (isUp(v)) { if (live.firstChild !== mc) live.replaceChildren(mc, mr); mc.set(st ? st.cpu : 0); mr.set(st ? st.ram : 0); }
    else live.replaceChildren(off);
  };
  el.upd(v, S.stats[v.id]);
  return el;
}

function pgServers(ctx) {
  const wrap = h("div", {}), grid = h("div", { class: "grid vgrid stg" });
  const count = h("span", {});
  const refresh = btn("Refresh", { cls: "ghost", icon: "restart", onclick: (e) => act(e.currentTarget, load) });
  ctx.root.append(pageHead("My servers", h("span", {}, count, " • live stats refresh automatically"), refresh), wrap);
  wrap.append(h("div", { class: "grid vgrid" }, [1, 2, 3].map(() => h("div", { class: "card" }, skeleton(4)))));
  const cards = new Map();
  function paint() {
    count.textContent = `${S.vps.length} server${S.vps.length === 1 ? "" : "s"}`;
    if (!S.vps.length) { cards.clear(); wrap.replaceChildren(emptyState("server", "No servers yet", "An administrator creates servers and gives them to members. Once you get one it will show up here.", S.me.is_admin ? btn("Create a server", { cls: "pri", icon: "plus", onclick: () => { location.hash = "#/create"; } }) : null)); return; }
    if (!grid.isConnected) wrap.replaceChildren(grid);
    const ids = new Set(S.vps.map((v) => v.id));
    for (const [id, c] of cards) if (!ids.has(id)) { c.remove(); cards.delete(id); }
    S.vps.forEach((v, i) => {
      let c = cards.get(v.id);
      if (!c) { c = vcard(v, openServer); c.style.setProperty("--i", i); cards.set(v.id, c); grid.append(c); } else c.upd(v, S.stats[v.id]);
    });
  }
  async function load() { await refreshVps(); await refreshStats(); if (ctx.alive()) paint(); }
  async function tick() { await refreshStats(); try { S.vps = await api("GET", "/api/vps"); } catch (e) { return; } if (ctx.alive()) paint(); }
  return load().catch((e) => { wrap.replaceChildren(emptyState("alert", "Couldn't load servers", e.message)); }).then(() => ctx.every(tick, 6000));
}

/* ------------------------------------------------------------------ server modal */
function openServer(id) {
  return openServerModal(id).catch((e) => toast(e.message, "bad"));
}
async function openServerModal(id) {
  let v = await api("GET", `/api/vps/${id}`);
  let liveOn = true, timer = null, tab = "overview", alive = true;
  const pill = pillEl("unknown", ""), titleEl = h("h2", {}, ""), subEl = h("div", { class: "mut small" }), chipsEl = h("div", { class: "row wrap cgap", style: "margin-top:10px" });
  const tabsEl = h("div", { class: "tabs", role: "tablist" }), content = h("div", { class: "tabbody" });
  const ind = h("i", { class: "tind" });
  const header = h("div", { class: "shead" }, h("div", { class: "row cgap" }, pill, subEl), titleEl, chipsEl);
  const m = openModal({ cls: "wide srv", header, onClose: () => { alive = false; clearInterval(timer); } });
  m.body.append(tabsEl, content);

  const canManage = () => v.can_manage;
  const TABS = [["overview", "Overview", "pulse"], ["access", "Access", "key"], ["console", "Console", "terminal"], ["snapshots", "Snapshots", "camera"], ["share", "Share", "share"], ["settings", "Settings", "sliders"]];
  function paintHead() {
    setPill(pill, statusKey(v), statusKey(v).toUpperCase());
    titleEl.textContent = v.container;
    subEl.textContent = `#${v.id} • ${v.node} • ${v.os}`;
    chipsEl.replaceChildren(...[chip(`${v.ram_gb} GB RAM`, "cpu"), chip(`${v.cpu} vCPU`, "bolt"), chip(`${v.disk_gb} GB disk`, "disk"), lifeBadge(v), v.role !== "owner" ? badge(v.role === "shared" ? "view only" : "admin access", v.role === "shared" ? "" : "vio") : null].filter(Boolean));
  }
  async function paint() { v = await api("GET", `/api/vps/${id}`); paintHead(); }
  function drawTabs() {
    const list = canManage() ? TABS : TABS.slice(0, 1);
    tabsEl.replaceChildren(...list.map(([k, label, icon]) => h("button", { class: "tab" + (tab === k ? " on" : ""), type: "button", role: "tab", onclick: () => setTab(k) }, ic(icon, 15), h("span", {}, label))), ind);
    requestAnimationFrame(moveInd);
  }
  function moveInd() { const on = tabsEl.querySelector(".tab.on"); if (!on) return; ind.style.width = on.offsetWidth + "px"; ind.style.transform = `translateX(${on.offsetLeft}px)`; }
  function setTab(k) {
    tab = k; clearInterval(timer); timer = null;
    tabsEl.querySelectorAll(".tab").forEach((b, i) => b.classList.toggle("on", TABS[i][0] === k));
    moveInd();
    content.replaceChildren(); content.classList.remove("swap"); void content.offsetWidth; content.classList.add("swap");
    const view = { overview, access, console: consoleTab, snapshots, share: shareTab, settings }[k]();
    if (view && view.then) view.catch((e) => content.replaceChildren(emptyState("alert", "Something went wrong", e.message)));
  }
  const power = (a, msg) => (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/power`, { action: a }); toast(msg); await paint(); if (tab === "overview") setTab("overview"); });

  /* ---- overview */
  function overview() {
    const rc = ring(104, 10, "#8b5cf6"), rr = ring(104, 10, "#22d3ee"), rd = ring(104, 10, "#ff5fa2");
    const facts = h("div", { class: "facts" });
    const pw = (cls, icon, label, a, msg, cfm) => h("button", { class: "btn " + cls, type: "button", disabled: !canManage(), onclick: async (e) => { if (cfm && !(await ask({ title: label + " server?", text: cfm, confirm: label, danger: true }))) return; power(a, msg)(e); } }, ic(icon, 16), h("span", {}, label));
    const liveTxt = h("span", {}, "Live");
    const liveBtn = h("button", { class: "btn ghost sm on", type: "button", onclick: () => { liveOn = !liveOn; liveBtn.classList.toggle("on", liveOn); liveTxt.textContent = liveOn ? "Live" : "Paused"; } }, h("i", { class: "livedot" }), liveTxt);
    const off = h("div", { class: "offline big hidden" }, ic("power", 20), "This server is not running.");
    const rings = h("div", { class: "rings" }, ...[[rc, "CPU"], [rr, "RAM"], [rd, "Disk"]].map(([r, l]) => h("div", { class: "rwrap" }, r.el, h("span", { class: "rl" }, l))));
    async function stats() {
      const s = await api("GET", `/api/vps/${id}/stats`);
      if (!alive || tab !== "overview") return;
      const up = String(s.status).toLowerCase() === "running";
      off.classList.toggle("hidden", up); rings.classList.toggle("dim", !up);
      if (up) {
        const diskPct = v.disk_gb ? clamp((s.disk_used / (v.disk_gb * 1073741824)) * 100, 0, 100) : 0;
        rc.set(s.cpu, `${v.cpu} vCPU`); rr.set(s.ram, fmtBytes(s.mem_used)); rd.set(diskPct, fmtBytes(s.disk_used));
        facts.replaceChildren(factTile("clock", "Uptime", fmtDur(s.uptime)), factTile("cpu", "Processes", String(s.procs)), factTile("plug", "Network in", fmtBytes(s.net_rx)), factTile("send", "Network out", fmtBytes(s.net_tx)));
      } else { rc.set(0); rr.set(0); rd.set(0); facts.replaceChildren(); }
    }
    const info = h("div", { class: "grid2 detail" }, factTile("server", "Operating system", v.os), factTile("nodes", "Node", v.node), factTile("clock", "Created", v.created_at ? new Date(toMs(v.created_at)).toLocaleDateString() : "n/a"), factTile("shield", "Lifetime", fmtLife(v)), factTile("user", "Owner", v.owner_name || v.owner_id), factTile("plug", "Ports", v.ports.length ? v.ports.map((p) => p.container).join(", ") : "none"));
    content.append(h("div", { class: "row sp wrap cgap" }, h("div", { class: "pwr" }, pw("ok", "play", "Start", "start", "Started"), pw("ghost", "stop", "Stop", "stop", "Stopped", "The server will shut down. Unsaved work inside it is lost."), pw("blue", "restart", "Restart", "restart", "Restarted"), pw("dng", "power", "Kill", "kill", "Killed", "This force-stops the server immediately, like pulling the plug.")), liveBtn),
      off, rings, facts, info);
    stats().catch((e) => toast(e.message, "bad"));
    timer = setInterval(() => { if (liveOn && !document.hidden) stats().catch(() => 0); }, 4000);
  }
  const factTile = (icon, label, value) => h("div", { class: "fact" }, h("span", { class: "fi" }, ic(icon, 16)), h("div", {}, h("small", {}, label), h("b", {}, value)));

  /* ---- access */
  function access() {
    const cred = h("div", { class: "credbox" }), tun = h("div", {}), ports = h("div", {}), sx = h("div", {});
    const reveal = async () => {
      const c = await api("POST", `/api/vps/${id}/credentials`, {});
      cred.replaceChildren(h("label", { class: "lbl" }, "SSH command"), c.ssh ? copyable(c.ssh) : h("div", { class: "mut small" }, "No SSH port published yet. Add one below or create a tunnel."), h("label", { class: "lbl" }, "Username"), copyable(c.user), h("label", { class: "lbl" }, "Password"), copyable(c.password));
    };
    const draw = async () => {
      const d = await api("GET", `/api/vps/${id}`); v = d;
      ports.replaceChildren(d.ports.length ? h("div", { class: "plist" }, d.ports.map((p) => h("div", { class: "prow" }, h("span", { class: "pc" }, String(p.container)), ic("chev", 14), h("span", {}, `host port ${p.host}`), h("span", { class: "mut small grow" }, p.label || ""), p.container === 22 ? badge("ssh", "") : h("button", { class: "btn xs ghost", type: "button", onclick: (e) => act(e.currentTarget, async () => { await api("DELETE", `/api/vps/${id}/ports/${p.container}`); await draw(); }, "Port removed") }, ic("trash", 13))))) : h("div", { class: "mut small" }, "No ports published yet."));
      const tn = d.tunnel;
      tun.replaceChildren(tn ? h("div", {}, h("label", { class: "lbl" }, "Tunnel address (valid until " + new Date(tn.expires_at * 1000).toLocaleTimeString() + ")"), copyable(tn.url), h("div", { style: "margin-top:10px" }, btn("Stop tunnel", { cls: "ghost sm", icon: "stop", onclick: (e) => act(e.currentTarget, async () => { await api("DELETE", `/api/vps/${id}/tunnel`); await draw(); }, "Tunnel stopped") }))) : "");
    };
    const port = h("input", { type: "number", min: 1, max: 65535, placeholder: "Container port, e.g. 25565" });
    content.append(h("div", { class: "grid2" },
      h("div", { class: "card inner" }, h("h3", {}, ic("lock", 17), "Login details"), h("p", { class: "mut small" }, "Only you can see these. Revealing them is written to the audit log."),
        h("div", { class: "row wrap cgap" }, btn("Show login", { cls: "pri", icon: "key", onclick: (e) => act(e.currentTarget, reveal) }), btn("Reset password", { cls: "ghost", icon: "restart", onclick: async (e) => { const b = e.currentTarget; if (await ask({ title: "Reset the root password?", text: "A new random password is generated. Existing SSH sessions stay open.", confirm: "Reset", danger: true })) act(b, async () => { await api("POST", `/api/vps/${id}/password`, {}); await reveal(); }, "Password reset"); } })), cred),
      h("div", { class: "card inner" }, h("h3", {}, ic("terminal", 17), "Web terminal"), h("p", { class: "mut small" }, "Opens a browser shell (sshx) in a new tab. No SSH client needed."),
        btn("Open web terminal", { cls: "blue", icon: "ext", onclick: (e) => act(e.currentTarget, async () => { const r = await api("POST", `/api/vps/${id}/sshx`, {}); const u = safeUrl(r.url); if (!u) throw new Error("The terminal link was not valid."); sx.replaceChildren(h("a", { class: "linkout", href: u, target: "_blank", rel: "noopener" }, ic("ext", 14), u)); window.open(u, "_blank", "noopener"); }) }), sx),
      h("div", { class: "card inner" }, h("h3", {}, ic("globe", 17), "Public tunnel"), h("p", { class: "mut small" }, "A public TCP address for SSH. It lasts about an hour. Create a new one when it ends."),
        btn("Create tunnel", { cls: "cyan", icon: "zap", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/tunnel`, {}); await draw(); }, "Tunnel created") }), tun),
      h("div", { class: "card inner" }, h("h3", {}, ic("plug", 17), "Published ports"), ports, h("div", { class: "row cgap", style: "margin-top:12px" }, port, btn("Add", { cls: "pri", icon: "plus", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/ports`, { port: +port.value }); port.value = ""; await draw(); }, "Port published") })))));
    return draw();
  }

  /* ---- console */
  function consoleTab() {
    const out = h("div", { class: "term" }, h("span", { class: "tdim" }, "Type a command. It runs as root inside the server."));
    const inp = h("input", { placeholder: "e.g. apt update && apt install -y htop", autocomplete: "off", spellcheck: "false" });
    const hist = []; let hi = 0;
    const run = async (cmd) => {
      const c = (cmd || inp.value).trim(); if (!c) return; inp.value = ""; hist.push(c); hi = hist.length;
      out.append(h("div", { class: "tcmd" }, "$ " + c));
      const pending = h("div", { class: "tdim" }, "running…"); out.append(pending); out.scrollTop = out.scrollHeight;
      try { const r = await api("POST", `/api/vps/${id}/exec`, { command: c }); pending.replaceWith(h("div", { class: "tout" }, r.output || "", r.exit ? h("div", { class: "texit" }, `[exit ${r.exit}]`) : null)); }
      catch (e) { pending.replaceWith(h("div", { class: "texit" }, e.message)); }
      out.scrollTop = out.scrollHeight;
    };
    inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") run();
      else if (e.key === "ArrowUp" && hist.length) { hi = Math.max(0, hi - 1); inp.value = hist[hi]; e.preventDefault(); }
      else if (e.key === "ArrowDown" && hist.length) { hi = Math.min(hist.length, hi + 1); inp.value = hist[hi] || ""; e.preventDefault(); }
    });
    const quick = ["uptime", "df -h", "free -m", "ps aux --sort=-%mem | head -n 8", "cat /etc/os-release"];
    content.append(h("div", { class: "card inner" }, h("div", { class: "row wrap cgap qk" }, quick.map((q) => h("button", { class: "chip btnchip", type: "button", onclick: () => run(q) }, q))), out, h("div", { class: "row cgap" }, h("span", { class: "prompt" }, "$"), inp, btn("Run", { cls: "pri", icon: "play", onclick: (e) => act(e.currentTarget, () => run()) }))));
    inp.focus();
  }

  /* ---- snapshots */
  function snapshots() {
    const list = h("div", {}), name = h("input", { placeholder: "Optional name", maxlength: 40 });
    const draw = async () => {
      const s = await api("GET", `/api/vps/${id}/snapshots`);
      list.replaceChildren(s.length ? s.map((x) => h("div", { class: "snap" }, h("span", { class: "fi" }, ic("camera", 16)), h("div", { class: "grow" }, h("b", {}, x.name), h("small", { class: "mut" }, x.created_at ? ago(Date.parse(x.created_at) / 1000 || x.created_at) : "")),
        btn("Restore", { cls: "ghost sm", icon: "restart", onclick: async (e) => { const b = e.currentTarget; if (await ask({ title: "Restore this snapshot?", text: "Current data on the server is replaced with the snapshot.", confirm: "Restore", danger: true })) act(b, async () => { await api("POST", `/api/vps/${id}/snapshots/${encodeURIComponent(x.name)}/restore`, {}); await paint(); }, "Snapshot restored"); } }),
        btn("", { cls: "ghost sm icon", icon: "trash", title: "Delete", onclick: (e) => act(e.currentTarget, async () => { await api("DELETE", `/api/vps/${id}/snapshots/${encodeURIComponent(x.name)}`); await draw(); }, "Snapshot deleted") }))) : emptyState("camera", "No snapshots yet", "Snapshots save the whole server so you can roll back later."));
    };
    content.append(h("div", { class: "card inner" }, h("h3", {}, ic("camera", 17), "Snapshots"), h("div", { class: "row cgap", style: "margin-bottom:14px" }, name, btn("Create snapshot", { cls: "pri", icon: "plus", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/snapshots`, name.value.trim() ? { name: name.value.trim() } : {}); name.value = ""; await draw(); }, "Snapshot created") })), list));
    return draw();
  }

  /* ---- share */
  function shareTab() {
    const uid = h("input", { placeholder: "Discord user ID", inputmode: "numeric" }), list = h("div", {});
    const draw = async () => {
      const d = await api("GET", `/api/vps/${id}`);
      list.replaceChildren(d.shared.length ? d.shared.map((u) => h("div", { class: "snap" }, h("span", { class: "fi" }, ic("user", 16)), h("b", { class: "grow mono" }, u), btn("Remove", { cls: "ghost sm", onclick: (e) => act(e.currentTarget, async () => { await api("DELETE", `/api/vps/${id}/share/${u}`); await draw(); }, "Access removed") }))) : emptyState("share", "Not shared", "Add a Discord ID so someone else can look at this server."));
    };
    content.append(h("div", { class: "card inner" }, h("h3", {}, ic("share", 17), "Share access"), h("p", { class: "mut small" }, "People you add can see this server and its stats. Only you control it."), list,
      h("div", { class: "row cgap", style: "margin-top:12px" }, uid, btn("Add", { cls: "pri", icon: "plus", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/share`, { user_id: uid.value.trim() }); uid.value = ""; await draw(); }, "Shared") }))));
    return draw();
  }

  /* ---- settings */
  function settings() {
    const note = h("textarea", { rows: 3, maxlength: 200, placeholder: "A short note for yourself" }); note.value = v.note || "";
    const os = h("select", {}, (S.meta ? S.meta.os : []).map((o) => h("option", { value: o.key }, o.label)));
    const conf = h("input", { placeholder: `Type ${v.container} to confirm` }), conf2 = h("input", { placeholder: `Type ${v.container} to confirm` }), out = h("div", {});
    content.append(h("div", { class: "grid2" },
      h("div", { class: "card inner" }, h("h3", {}, ic("note", 17), "Note"), note, h("div", { class: "row cgap", style: "margin-top:10px" }, btn("Save note", { cls: "pri", icon: "check", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/note`, { note: note.value }); }, "Note saved") }))),
      h("div", { class: "card inner" }, h("h3", {}, ic("clock", 17), "Lifetime"), h("p", { class: "mut small" }, fmtLife(v) + ". Renewing extends the expiry date."), btn("Renew", { cls: "blue", icon: "restart", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/renew`, {}); await paint(); setTab("settings"); }, "Lifetime extended") })),
      h("div", { class: "card inner danger" }, h("h3", {}, ic("restart", 17), "Reinstall"), h("p", { class: "mut small" }, "Wipes the server and installs a fresh system. You get a new password."), field("Operating system", os), field("Confirm", conf),
        btn("Reinstall now", { cls: "dng", icon: "restart", onclick: (e) => act(e.currentTarget, async () => { const r = await api("POST", `/api/vps/${id}/reinstall`, { os: os.value, confirm: conf.value.trim() }); await trackJob(r.job, out, S.meta.steps); await paint(); }) }), out),
      h("div", { class: "card inner danger" }, h("h3", {}, ic("trash", 17), "Delete server"), h("p", { class: "mut small" }, "This permanently erases the server and its data."), field("Confirm", conf2),
        btn("Delete forever", { cls: "dng", icon: "trash", onclick: (e) => act(e.currentTarget, async () => { await api("POST", `/api/vps/${id}/delete`, { confirm: conf2.value.trim() }); toast("Server deleted"); m.close(); if (window.onServersChanged) window.onServersChanged(); }) }))));
  }

  paintHead(); drawTabs(); setTab("overview");
  window.addEventListener("resize", moveInd);
}

/* ------------------------------------------------------------------ Create server (admin) */
async function pgCreate(ctx) {
  await refreshMeta();
  const mt = S.meta;
  if (!mt) { ctx.root.append(emptyState("alert", "Couldn't load options", "Reload the page and try again.")); return; }
  const nodes = mt.nodes.filter((n) => n.enabled);
  const user = h("input", { placeholder: "Discord user ID (17-19 digits)", inputmode: "numeric", autocomplete: "off" });
  const node = h("select", {}, nodes.map((n) => h("option", { value: n.id }, `${n.name} (${n.location || "n/a"}) - ${n.used}/${n.slots} used`)));
  const fam = {}; mt.os.forEach((o) => (fam[o.family || "other"] = fam[o.family || "other"] || []).push(o));
  const os = h("select", {}, Object.entries(fam).map(([f, list]) => h("optgroup", { label: f }, list.map((o) => h("option", { value: o.key }, o.label)))));
  const ram = slider("RAM", 1, mt.limits.ram, Math.min(4, mt.limits.ram), "GB"), cpu = slider("vCPU", 1, mt.limits.cpu, Math.min(2, mt.limits.cpu), "cores"), disk = slider("Disk", 1, mt.limits.disk, Math.min(20, mt.limits.disk), "GB");
  const days = h("input", { type: "number", min: 0, max: 3650, value: mt.limits.days });
  let activePlan = null;
  const plans = h("div", { class: "plans" }, Object.entries(mt.plans).map(([k, p]) => h("button", { class: "plan", type: "button", onclick: (e) => { ram.set(p.ram); cpu.set(p.cpu); disk.set(p.disk); activePlan = k; plans.querySelectorAll(".plan").forEach((b) => b.classList.remove("on")); e.currentTarget.classList.add("on"); } },
    h("b", {}, k), h("span", {}, `${p.ram} GB • ${p.cpu} vCPU`), h("small", {}, `${p.disk} GB disk`))));
  const out = h("div", {});
  const go = h("button", { class: "btn pri big", type: "button", onclick: () => act(go, async () => {
    if (!/^\d{15,25}$/.test(user.value.trim())) throw new Error("Enter the Discord user ID of the person who gets the server.");
    const r = await api("POST", "/api/admin/deploy", { user_id: user.value.trim(), node_id: +node.value, os: os.value, ram: ram.get(), cpu: cpu.get(), disk: disk.get(), days: +days.value });
    await trackJob(r.job, out, mt.steps);
    refreshMeta();
  }) }, ic("zap", 18), h("span", {}, "Deploy server"));
  ctx.root.append(pageHead("Create a server", "Only administrators can create servers. The new owner gets their login by Discord DM."),
    h("div", { class: "split" }, h("div", { class: "card form stg" },
      field("Quick plans", plans), field("Owner", user, "The Discord user ID of the person who will own the server."),
      h("div", { class: "two" }, field("Node", node), field("Operating system", os)),
      h("div", { class: "three" }, ram, cpu, disk), field("Lifetime (days, 0 = never expires)", days), h("div", { class: "form-actions" }, go), out),
      h("div", { class: "card tips" }, h("h3", {}, ic("info", 17), "Good to know"),
        h("ul", { class: "tiplist" }, h("li", {}, "Deploying takes about a minute. Progress shows live below the button."), h("li", {}, "The owner is notified by Discord DM. If their DMs are closed you'll get the login here."), h("li", {}, "Plans pre-fill RAM, CPU and disk. You can fine-tune with the sliders."), h("li", {}, "Slots on each node are limited. Check the Nodes page to adjust."))
      )));
}

/* ------------------------------------------------------------------ All servers (admin) */
function pgAll(ctx) {
  let all = [];
  const q = h("input", { type: "search", placeholder: "Search name, owner, OS, id…" }), st = h("select", {}, [["", "All statuses"], ["running", "Running"], ["stopped", "Stopped"], ["suspended", "Suspended"]].map(([a, b]) => h("option", { value: a }, b)));
  const nd = h("select", {}), ow = h("select", {});
  const body = h("tbody", {}), count = h("span", {}), tbl = h("table", { class: "tbl rt" }, h("thead", {}, h("tr", {}, ["ID", "Server", "Owner", "Node", "Status", "RAM / CPU / Disk", "Lifetime", ""].map((t) => h("th", {}, t)))), body);
  function fill(sel, label, values) { const cur = sel.value; sel.replaceChildren(h("option", { value: "" }, label), ...[...values].sort().map((x) => h("option", { value: x }, x))); sel.value = [...values].includes(cur) ? cur : ""; }
  function paint() {
    const term = q.value.trim().toLowerCase();
    const rows = all.filter((v) => (!st.value || statusKey(v) === st.value) && (!nd.value || v.node === nd.value) && (!ow.value || v.owner_name === ow.value) &&
      (!term || [v.id, v.container, v.owner_name, v.os, v.owner_id].join(" ").toLowerCase().includes(term)));
    count.textContent = `${rows.length} of ${all.length} servers`;
    body.replaceChildren(...rows.map((v) => h("tr", { class: "clickrow", onclick: () => openServer(v.id) },
      h("td", { "data-l": "ID", class: "mono" }, `#${v.id}`), h("td", { "data-l": "Server" }, h("b", {}, v.container), h("div", { class: "mut small" }, v.os)), h("td", { "data-l": "Owner" }, v.owner_name), h("td", { "data-l": "Node" }, v.node),
      h("td", { "data-l": "Status" }, pillEl(statusKey(v), statusKey(v))), h("td", { "data-l": "Specs" }, `${v.ram_gb} / ${v.cpu} / ${v.disk_gb}`), h("td", { "data-l": "Lifetime" }, lifeBadge(v)),
      h("td", { class: "ta" }, btn("Manage", { cls: "ghost sm", icon: "sliders", onclick: (e) => { e.stopPropagation(); openServer(v.id); } })))));
    if (!rows.length) body.replaceChildren(h("tr", {}, h("td", { colSpan: 8 }, emptyState("search", "No servers match", "Try a different search or clear the filters."))));
  }
  async function load() {
    all = await api("GET", "/api/vps?all=1"); if (!ctx.alive()) return;
    fill(nd, "All nodes", new Set(all.map((v) => v.node))); fill(ow, "All owners", new Set(all.map((v) => v.owner_name))); paint();
  }
  [q, st, nd, ow].forEach((e) => e.addEventListener(e === q ? "input" : "change", paint));
  window.onServersChanged = () => load().catch(() => 0);
  ctx.onCleanup(() => { window.onServersChanged = null; });
  ctx.root.append(pageHead("All servers", count, [btn("Create", { cls: "pri", icon: "plus", onclick: () => { location.hash = "#/create"; } })]),
    h("div", { class: "toolbar" }, h("div", { class: "searchbox" }, ic("search", 16), q), st, nd, ow), h("div", { class: "card tablecard" }, tbl));
  body.append(h("tr", {}, h("td", { colSpan: 8 }, skeleton(4))));
  return load().catch((e) => toast(e.message, "bad")).then(() => ctx.every(() => load().catch(() => 0), 12000));
}
