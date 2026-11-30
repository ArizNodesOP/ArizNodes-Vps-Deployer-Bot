"""Nodes: the slots VPS are placed on (Node 1 … Node 6 by default). Admins can add, edit, disable and inspect them."""
from __future__ import annotations

import re

from .. import lxd
from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..core import UserError
from ..pages import Pages, chunk_lines

REMOTE_RE = re.compile(r"^[A-Za-z0-9_.-]{0,40}$")


def node_bar(used: int, slots: int) -> str:
    return T.bar(used / slots * 100 if slots else 100, 10)


class Nodes(AzCog):
    category, icon, order = "Nodes", "🧩", 4

    async def _node(self, ref: str) -> dict:
        t = str(ref).strip().lower().replace("node", "").strip()
        if not t.isdigit():
            raise UserError("Give the node number, e.g. `3`.")
        n = await self.svc.node(int(t))
        n["used"] = (await self.db.one("SELECT COUNT(*) AS c FROM vps WHERE node_id=?", n["id"]))["c"]
        return n

    @cmd("nodes", "Show every node, its slots and whether it is online.", ["nodelist", "slots"], hybrid=True)
    async def nodes(self, ctx):
        rows = await self.svc.nodes_usage()
        lines = []
        for n in rows:
            state = T.e("on") if n["enabled"] else T.e("off")
            lines.append(f"{state} **{n['name']}** • {n['location']}\n┗ {node_bar(n['used'], n['slots'])} `{n['used']}/{n['slots']}` slots")
        free = sum(max(0, n["slots"] - n["used"]) for n in rows if n["enabled"])
        await ctx.card(f"{T.e('node')} Nodes", "\n".join(lines) + f"\n\n**Free slots:** `{free}`", "info")

    @cmd("nodehelp", "How to create or remove a node (done on the host with the installer).", ["createnode", "addnode"])
    async def nodehelp(self, ctx):
        await ctx.card(f"{T.e('node')} Creating nodes", T.bi("Nodes are created on the host machine, not from Discord."), "info", [
            ("Add a node + slots", "`sudo bash install.sh --create-node`", False),
            ("Add a remote machine", "Run `sudo bash install.sh --worker` on the other machine first, then use `--create-node` here and paste its trust token.", False),
            ("Change slots later", f"`{ctx.clean_prefix}nodeslots <number> <slots>` (admin)", False)])

    @cmd("nodeinfo", "Details of one node → -nodeinfo <number>", ["node"])
    async def nodeinfo(self, ctx, node: str):
        n = await self._node(node)
        await ctx.card(f"{T.e('node')} {n['name']}", T.bi(n["note"] or "ArizNodes compute node"), "info", [
            ("Status", "Enabled" if n["enabled"] else "Disabled", True), ("Location", n["location"], True),
            ("Slots", f"{node_bar(n['used'], n['slots'])} `{n['used']}/{n['slots']}`", False),
            ("LXD remote", f"`{n['remote'] or 'local'}`", True), ("Public host", f"`{n['public_host'] or 'auto'}`", True)])

    @cmd("nodestatus", "Live health check of every node (is LXD reachable?).", ["nodehealth", "nodeping"])
    async def nodestatus(self, ctx):
        await ctx.defer()
        rows = await self.svc.nodes_usage()
        lines = []
        for n in rows:
            target = [f"{n['remote']}:"] if n["remote"] else []
            rc, _, err = await lxd.run("list", *target, "--format", "csv", "-c", "n", timeout=20, check=False)
            ok = rc == 0
            lines.append(f"{T.e('on') if ok else T.e('off')} **{n['name']}** — {'online' if ok else 'unreachable: ' + (err or 'error')[:80]}")
        await ctx.card(f"{T.e('chart')} Node health", "\n".join(lines), "info")

    @cmd("nodefree", "Nodes that still have free slots.", ["freenodes"])
    async def nodefree(self, ctx):
        rows = [n for n in await self.svc.nodes_usage() if n["enabled"] and n["used"] < n["slots"]]
        if not rows:
            return await ctx.warn("Every node is full. An admin can raise slots with `-nodeslots`.", "All nodes full")
        await ctx.card(f"{T.e('node')} Free nodes", "\n".join(f"**{n['name']}** — `{n['slots'] - n['used']}` free" for n in rows), "ok")

    @cmd("nodebest", "Which node is the emptiest right now.", ["nodebalance"])
    async def nodebest(self, ctx):
        rows = [n for n in await self.svc.nodes_usage() if n["enabled"] and n["used"] < n["slots"]]
        if not rows:
            return await ctx.warn("Every node is full.", "No free node")
        best = min(rows, key=lambda n: n["used"] / n["slots"])
        await ctx.ok(f"Best choice: **{best['name']}** ({best['used']}/{best['slots']} used).", "Recommended node")

    @cmd("nodevps", "List the VPS running on a node → -nodevps <number>", ["nodeservers"])
    async def nodevps(self, ctx, node: str):
        n = await self._node(node)
        rows = await self.db.all("SELECT * FROM vps WHERE node_id=? ORDER BY id", n["id"])
        lines = [f"{T.status_dot(r['status'])} **#{r['id']}** `{r['container']}` • <@{r['owner_id']}> • `{r['ram_gb']}GB/{r['cpu']}c/{r['disk_gb']}GB`" for r in rows]
        await Pages(ctx.author.id, f"{T.e('node')} {n['name']} • {len(rows)} VPS", chunk_lines(lines or ["*Empty.*"])).send(ctx)

    @cmd("nodeusers", "Who has servers on a node → -nodeusers <number>", ["nodeowners"])
    async def nodeusers(self, ctx, node: str):
        n = await self._node(node)
        rows = await self.db.all("SELECT owner_id, COUNT(*) c FROM vps WHERE node_id=? GROUP BY owner_id ORDER BY c DESC", n["id"])
        await ctx.card(f"{T.e('users')} {n['name']} owners", "\n".join(f"<@{r['owner_id']}> — `{r['c']}`" for r in rows) or "*Nobody.*", "info")

    @cmd("nodeslots", "Admin: set how many VPS fit on a node → -nodeslots <number> <slots>", ["setslots"])
    @admin_only()
    async def nodeslots(self, ctx, node: str, slots: int):
        n = await self._node(node)
        if not 1 <= slots <= 500:
            raise UserError("Slots must be between 1 and 500.")
        if slots < n["used"]:
            raise UserError(f"{n['name']} already hosts {n['used']} VPS; slots can't be lower than that.")
        await self.db.execute("UPDATE nodes SET slots=? WHERE id=?", slots, n["id"])
        await self.db.audit(ctx.author.id, "nodeslots", f"{n['id']}={slots}")
        await ctx.ok(f"**{n['name']}** now has **{slots}** slots.", "Slots updated")

    @cmd("nodeenable", "Admin: allow deployments on a node.", ["enablenode"])
    @admin_only()
    async def nodeenable(self, ctx, node: str):
        n = await self._node(node)
        await self.db.execute("UPDATE nodes SET enabled=1 WHERE id=?", n["id"])
        await ctx.ok(f"**{n['name']}** is enabled.", "Node enabled")

    @cmd("nodedisable", "Admin: stop new deployments on a node (running VPS keep working).", ["disablenode"])
    @admin_only()
    async def nodedisable(self, ctx, node: str):
        n = await self._node(node)
        await self.db.execute("UPDATE nodes SET enabled=0 WHERE id=?", n["id"])
        await ctx.ok(f"**{n['name']}** is disabled for new deployments.", "Node disabled")

    @cmd("noderename", "Admin: rename a node → -noderename <number> <name>", ["namenode"])
    @admin_only()
    async def noderename(self, ctx, node: str, *, name: str):
        n = await self._node(node)
        await self.db.execute("UPDATE nodes SET name=? WHERE id=?", name[:30], n["id"])
        await ctx.ok(f"Node `{n['id']}` is now **{name[:30]}**.", "Node renamed")

    @cmd("nodehost", "Admin: set the public host/IP shown to users for a node → -nodehost <number> <host>", ["setnodehost"])
    @admin_only()
    async def nodehost(self, ctx, node: str, host: str):
        n = await self._node(node)
        if not re.fullmatch(r"[A-Za-z0-9.:-]{1,253}", host):
            raise UserError("That doesn't look like a hostname or IP.")
        await self.db.execute("UPDATE nodes SET public_host=? WHERE id=?", host, n["id"])
        await ctx.ok(f"**{n['name']}** public host: `{host}`", "Host saved")

    @cmd("nodelocation", "Admin: label where a node is → -nodelocation <number> <text>", ["setlocation"])
    @admin_only()
    async def nodelocation(self, ctx, node: str, *, text: str):
        n = await self._node(node)
        await self.db.execute("UPDATE nodes SET location=? WHERE id=?", text[:40], n["id"])
        await ctx.ok(f"**{n['name']}** location: {text[:40]}", "Location saved")

    @cmd("nodenote", "Admin: set a note on a node → -nodenote <number> <text>", ["setnodenote"])
    @admin_only()
    async def nodenote(self, ctx, node: str, *, text: str):
        n = await self._node(node)
        await self.db.execute("UPDATE nodes SET note=? WHERE id=?", text[:120], n["id"])
        await ctx.ok("Note saved.", "Saved")


async def setup(bot):
    await bot.add_cog(Nodes(bot))
