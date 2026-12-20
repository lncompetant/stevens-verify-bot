from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import discord

import config


async def grant_role(member: discord.Member, role_name: str, reason: str = "Verification bot") -> str | None:
    """Give a role by name. Returns an error message for the user, or None on success."""
    role = discord.utils.get(member.guild.roles, name=role_name)
    if role is None:
        return f"The **{role_name}** role doesn't exist. Tell a server admin."
    try:
        await member.add_roles(role, reason=reason)
    except discord.Forbidden:
        return (
            "I can't assign the role. An admin needs to move my bot role above "
            f"**{role_name}** in Server Settings -> Roles."
        )
    return None


async def remove_roles(member: discord.Member, role_names: list[str], reason: str = "Verification bot") -> bool:
    """Remove any of the named roles the member has. Returns False if Discord refused."""
    roles = [r for r in member.roles if r.name in role_names]
    if not roles:
        return True
    try:
        await member.remove_roles(*roles, reason=reason)
    except discord.Forbidden:
        return False
    return True


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def parse_local_time(text: str) -> int | None:
    """Parse 'YYYY-MM-DD HH:MM' (24-hour, in the club's timezone) into a unix timestamp."""
    try:
        naive = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return int(naive.replace(tzinfo=ZoneInfo(config.CLUB_TIMEZONE)).timestamp())


TIME_FORMAT_HELP = "Use `YYYY-MM-DD HH:MM` in 24-hour time, e.g. `2027-02-14 18:30`."
