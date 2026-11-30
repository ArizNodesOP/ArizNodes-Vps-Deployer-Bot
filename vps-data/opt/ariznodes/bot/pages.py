"""Small reusable paginator for long lists (embeds with Prev / Next buttons)."""
from __future__ import annotations

import discord
from discord import ui as dui

from . import ui as T


def chunk_lines(lines: list[str], limit: int = 3800) -> list[str]:
    pages, cur = [], ""
    for ln in lines:
        if len(ln) > limit:
            ln = ln[: limit - 3] + "..."
        if len(cur) + len(ln) + 1 > limit:
            pages.append(cur)
            cur = ""
        cur += ln + "\n"
    if cur.strip():
        pages.append(cur)
    return pages or ["*Nothing to show.*"]


class Pages(dui.View):
    def __init__(self, author_id: int, title: str, pages: list[str], kind: str = "info", timeout: float = 180):
        super().__init__(timeout=timeout)
        self.author_id, self.title, self.pages, self.kind, self.i = author_id, title, pages, kind, 0
        self.message: discord.Message | None = None
        self._sync()

    def _sync(self) -> None:
        self.prev.disabled = self.i <= 0
        self.next.disabled = self.i >= len(self.pages) - 1
        self.counter.label = f"{self.i + 1}/{len(self.pages)}"

    def make(self) -> discord.Embed:
        em = T.embed(self.title, self.pages[self.i], self.kind)
        return em

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=T.warn_embed("Only the person who ran this command can flip pages."), ephemeral=True)
            return False
        return True

    async def send(self, ctx) -> None:
        if len(self.pages) == 1:
            self.message = await ctx.send(embed=self.make())
            self.stop()
            return
        self.message = await ctx.send(embed=self.make(), view=self)

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            if self.message:
                await self.message.edit(view=self)
        except discord.HTTPException:
            pass

    @dui.button(emoji="◀️", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.i = max(0, self.i - 1)
        self._sync()
        await interaction.response.edit_message(embed=self.make(), view=self)

    @dui.button(label="1/1", style=discord.ButtonStyle.primary, disabled=True)
    async def counter(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer()

    @dui.button(emoji="▶️", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.i = min(len(self.pages) - 1, self.i + 1)
        self._sync()
        await interaction.response.edit_message(embed=self.make(), view=self)


class Confirm(dui.View):
    def __init__(self, author_id: int, yes_label: str = "Confirm", timeout: float = 45):
        super().__init__(timeout=timeout)
        self.author_id, self.value = author_id, None
        self.yes.label = yes_label

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=T.warn_embed("This confirmation isn't yours."), ephemeral=True)
            return False
        return True

    @dui.button(label="Confirm", style=discord.ButtonStyle.danger, emoji="✅")
    async def yes(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.value = True
        await interaction.response.defer()
        self.stop()

    @dui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def no(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.value = False
        await interaction.response.defer()
        self.stop()


async def ask(ctx, text: str, yes_label: str = "Confirm") -> bool:
    """Ask the author to confirm a risky action. Returns True only on an explicit yes."""
    view = Confirm(ctx.author.id, yes_label)
    msg = await ctx.send(embed=T.warn_embed(text, "Are you sure?"), view=view)
    await view.wait()
    try:
        await msg.edit(view=None)
    except discord.HTTPException:
        pass
    if view.value is None:
        await ctx.send(embed=T.warn_embed("No answer — cancelled.", "Timed out"))
    elif not view.value:
        await ctx.send(embed=T.ok_embed("Cancelled. Nothing was changed.", "Cancelled"))
    return bool(view.value)
