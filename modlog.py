"""Posts embeds to the server's mod-log (or report) channel, if one is configured."""
from __future__ import annotations

import discord

import db


def get_channel(guild: discord.Guild, key: str = "log_channel") -> discord.TextChannel | None:
    raw = db.get_setting(guild.id, key)
    if not raw:
        return None
    channel = guild.get_channel(int(raw))
    return channel if isinstance(channel, discord.TextChannel) else None


async def send(
    guild: discord.Guild,
    title: str,
    description: str = "",
    *,
    color: discord.Color | None = None,
    fields: list[tuple[str, str, bool]] | None = None,
    key: str = "log_channel",
) -> None:
    channel = get_channel(guild, key) or (get_channel(guild) if key != "log_channel" else None)
    if channel is None:
        return
    embed = discord.Embed(
        title=title,
        description=description[:4000] or None,
        color=color or discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    for name, value, inline in fields or []:
        embed.add_field(name=name, value=(value[:1000] or "-"), inline=inline)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Could not write to mod log in {guild.id}: {e!r}")
