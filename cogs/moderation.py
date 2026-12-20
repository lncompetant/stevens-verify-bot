"""Moderation: warn/timeout/kick/ban, mod log, auto-mod, raid protection, message reports."""
from __future__ import annotations

import re
import time
from collections import deque
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

import config
import db
import modlog
from verifier import VerifierError, cpp_check_user

INVITE_RE = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[\w-]+", re.I)


def trunc(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def hierarchy_error(interaction: discord.Interaction, target: discord.Member) -> str | None:
    guild = interaction.guild
    if target.id == interaction.user.id:
        return "You can't do that to yourself."
    if target.id == guild.owner_id:
        return "You can't do that to the server owner."
    if interaction.user.id != guild.owner_id and target.top_role >= interaction.user.top_role:
        return "That member's top role is equal to or higher than yours."
    if target.top_role >= guild.me.top_role:
        return "That member's top role is equal to or higher than mine."
    return None


async def dm_user(user: discord.abc.User, text: str) -> bool:
    try:
        await user.send(text)
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False


class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.message_times: dict[tuple[int, int], deque] = {}
        self.recent_text: dict[tuple[int, int], deque] = {}
        self.join_times: dict[int, deque] = {}
        self.report_menu = app_commands.ContextMenu(name="Report message", callback=self.report_message)

    async def cog_load(self):
        self.bot.tree.add_command(self.report_menu)

    async def cog_unload(self):
        self.bot.tree.remove_command(self.report_menu.name, type=self.report_menu.type)

    # ------------------------------------------------------------ setup
    @app_commands.command(name="setup_mod", description="Set the mod-log and report channels, or toggle auto-moderation")
    @app_commands.describe(
        log_channel="Where moderation logs go (private to mods)",
        report_channel="Where member reports go (defaults to the log channel)",
        automod="Turn spam / invite / mass-mention filtering on or off",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def setup_mod(
        self,
        interaction: discord.Interaction,
        log_channel: discord.TextChannel | None = None,
        report_channel: discord.TextChannel | None = None,
        automod: bool | None = None,
    ):
        gid = interaction.guild_id
        if log_channel:
            db.set_setting(gid, "log_channel", log_channel.id)
        if report_channel:
            db.set_setting(gid, "report_channel", report_channel.id)
        if automod is not None:
            db.set_setting(gid, "automod", "1" if automod else "0")
        log = modlog.get_channel(interaction.guild)
        rep = modlog.get_channel(interaction.guild, "report_channel")
        await interaction.response.send_message(
            f"**Mod log:** {log.mention if log else 'not set'}\n"
            f"**Reports:** {rep.mention if rep else 'not set (uses the mod log)'}\n"
            f"**Auto-mod:** {'on' if db.get_setting(gid, 'automod', '1') == '1' else 'off'}",
            ephemeral=True,
        )

    # ------------------------------------------------------------ warnings
    @app_commands.command(name="warn", description="Warn a member (kept in their history)")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        err = hierarchy_error(interaction, member)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        gid = interaction.guild_id
        db.add_warning(gid, member.id, interaction.user.id, reason)
        count = db.count_warnings(gid, member.id)
        dmed = await dm_user(member, f"You received a warning in **{interaction.guild.name}**: {reason}")

        note = ""
        if count == config.WARN_TIMEOUT_AT:
            try:
                await member.timeout(timedelta(hours=config.WARN_TIMEOUT_HOURS), reason=f"Reached {count} warnings")
                note = f" They hit {count} warnings, so I timed them out for {config.WARN_TIMEOUT_HOURS}h."
            except discord.Forbidden:
                note = " They hit the warning limit but I couldn't apply the timeout."
        elif count > config.WARN_TIMEOUT_AT:
            note = " They're past the auto-timeout limit; consider further action."

        await interaction.response.send_message(
            f"Warned {member.mention} (warning #{count}).{note}"
            f"{'' if dmed else ' I could not DM them.'}",
            ephemeral=True,
        )
        await modlog.send(
            interaction.guild, "Member warned", f"{member.mention} by {interaction.user.mention}",
            color=discord.Color.orange(), fields=[("Reason", reason, False), ("Total warnings", str(count), True)],
        )

    @app_commands.command(name="warnings", description="Show a member's warning history")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warnings(self, interaction: discord.Interaction, member: discord.Member):
        rows = db.get_warnings(interaction.guild_id, member.id)
        if not rows:
            await interaction.response.send_message(f"{member.mention} has no warnings.", ephemeral=True)
            return
        total = db.count_warnings(interaction.guild_id, member.id)
        lines = [
            f"**#{r['id']}** <t:{r['created_at']}:d> by <@{r['mod_id']}>: {trunc(r['reason'], 150)}" for r in rows
        ]
        embed = discord.Embed(
            title=f"Warnings for {member.display_name} ({total})",
            description="\n".join(lines),
            color=discord.Color.orange(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="delwarn", description="Delete one warning by its number")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def delwarn(self, interaction: discord.Interaction, warning_id: int):
        ok = db.delete_warning(interaction.guild_id, warning_id)
        await interaction.response.send_message(
            f"Deleted warning #{warning_id}." if ok else "No warning with that number in this server.",
            ephemeral=True,
        )
        if ok:
            await modlog.send(interaction.guild, "Warning deleted", f"#{warning_id} by {interaction.user.mention}")

    @app_commands.command(name="clearwarnings", description="Delete all of a member's warnings")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def clearwarnings(self, interaction: discord.Interaction, member: discord.Member):
        n = db.clear_warnings(interaction.guild_id, member.id)
        await interaction.response.send_message(f"Cleared {n} warning(s) for {member.mention}.", ephemeral=True)
        await modlog.send(
            interaction.guild, "Warnings cleared", f"{n} warning(s) for {member.mention} by {interaction.user.mention}"
        )

    # ------------------------------------------------------------ timeout / kick / ban
    @app_commands.command(name="timeout", description="Time a member out")
    @app_commands.describe(minutes="1 to 40320 (28 days)")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def timeout(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        minutes: app_commands.Range[int, 1, 40320],
        reason: str = "No reason given",
    ):
        err = hierarchy_error(interaction, member)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        try:
            await member.timeout(timedelta(minutes=minutes), reason=f"{interaction.user}: {reason}")
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to time that member out.", ephemeral=True)
            return
        await dm_user(member, f"You were timed out in **{interaction.guild.name}** for {minutes} minute(s): {reason}")
        await interaction.response.send_message(f"Timed out {member.mention} for {minutes} minute(s).", ephemeral=True)
        await modlog.send(
            interaction.guild, "Member timed out", f"{member.mention} by {interaction.user.mention}",
            color=discord.Color.orange(), fields=[("Duration", f"{minutes} min", True), ("Reason", reason, False)],
        )

    @app_commands.command(name="untimeout", description="Remove a member's timeout")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member):
        try:
            await member.timeout(None, reason=f"Removed by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to do that.", ephemeral=True)
            return
        await interaction.response.send_message(f"Removed the timeout on {member.mention}.", ephemeral=True)
        await modlog.send(interaction.guild, "Timeout removed", f"{member.mention} by {interaction.user.mention}")

    @app_commands.command(name="kick", description="Kick a member")
    @app_commands.default_permissions(kick_members=True)
    @app_commands.guild_only()
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str = "No reason given"):
        err = hierarchy_error(interaction, member)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await dm_user(member, f"You were kicked from **{interaction.guild.name}**: {reason}")
        try:
            await member.kick(reason=f"{interaction.user}: {reason}")
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to kick that member.", ephemeral=True)
            return
        await interaction.response.send_message(f"Kicked {member}.", ephemeral=True)
        await modlog.send(
            interaction.guild, "Member kicked", f"{member} ({member.id}) by {interaction.user.mention}",
            color=discord.Color.orange(), fields=[("Reason", reason, False)],
        )

    @app_commands.command(name="ban", description="Ban a member (their email is blocked from re-verifying here)")
    @app_commands.describe(delete_days="Also delete this many days of their messages (0-7)")
    @app_commands.default_permissions(ban_members=True)
    @app_commands.guild_only()
    async def ban(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = "No reason given",
        delete_days: app_commands.Range[int, 0, 7] = 0,
    ):
        err = hierarchy_error(interaction, member)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await dm_user(member, f"You were banned from **{interaction.guild.name}**: {reason}")
        try:
            await interaction.guild.ban(
                member, reason=f"{interaction.user}: {reason}", delete_message_seconds=delete_days * 86400
            )
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to ban that member.", ephemeral=True)
            return
        await interaction.response.send_message(f"Banned {member}.", ephemeral=True)
        await modlog.send(
            interaction.guild, "Ban issued", f"{member} ({member.id}) by {interaction.user.mention}",
            color=discord.Color.red(), fields=[("Reason", reason, False)],
        )

    @app_commands.command(name="unban", description="Unban a user by their Discord ID")
    @app_commands.default_permissions(ban_members=True)
    @app_commands.guild_only()
    async def unban(self, interaction: discord.Interaction, user_id: str, reason: str = "No reason given"):
        if not user_id.isdigit():
            await interaction.response.send_message("Give the numeric Discord user ID.", ephemeral=True)
            return
        try:
            await interaction.guild.unban(discord.Object(id=int(user_id)), reason=f"{interaction.user}: {reason}")
        except discord.NotFound:
            await interaction.response.send_message("That user isn't banned.", ephemeral=True)
            return
        except discord.Forbidden:
            await interaction.response.send_message("I don't have permission to unban.", ephemeral=True)
            return
        await interaction.response.send_message(f"Unbanned <@{user_id}>.", ephemeral=True)
        await modlog.send(interaction.guild, "Unban", f"<@{user_id}> by {interaction.user.mention}: {reason}")

    # ------------------------------------------------------------ ban-evasion bookkeeping
    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        """Remember the banned person's verified email so it can't be used on a new account."""
        email = None
        try:
            email = await cpp_check_user(user.id)
        except VerifierError as e:
            print(f"Verifier error recording ban: {e}")
        if email:
            db.add_banned_email(guild.id, user.id, email)
        await modlog.send(
            guild, "Member banned", f"{user} ({user.id})"
            + ("\nTheir verified email is now blocked from verifying here." if email else ""),
            color=discord.Color.red(),
        )

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        db.remove_banned_email(guild.id, user.id)

    # ------------------------------------------------------------ logging
    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        await modlog.send(member.guild, "Member left", f"{member} ({member.id})", color=discord.Color.dark_grey())

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild is None or message.author.bot:
            return
        await modlog.send(
            message.guild, "Message deleted", f"By {message.author.mention} in {message.channel.mention}",
            color=discord.Color.dark_grey(), fields=[("Content", message.content or "(no text)", False)],
        )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        await modlog.send(
            after.guild, "Message edited", f"By {after.author.mention} in {after.channel.mention} - [jump]({after.jump_url})",
            color=discord.Color.dark_grey(),
            fields=[("Before", before.content or "-", False), ("After", after.content or "-", False)],
        )

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        added = [r.mention for r in after.roles if r not in before.roles]
        removed = [r.mention for r in before.roles if r not in after.roles]
        if added or removed:
            fields = []
            if added:
                fields.append(("Added", ", ".join(added), False))
            if removed:
                fields.append(("Removed", ", ".join(removed), False))
            await modlog.send(after.guild, "Roles changed", after.mention, fields=fields)
        if before.timed_out_until != after.timed_out_until and after.timed_out_until:
            await modlog.send(
                after.guild, "Timeout set", f"{after.mention} until <t:{int(after.timed_out_until.timestamp())}:f>",
                color=discord.Color.orange(),
            )

    # ------------------------------------------------------------ auto-moderation
    def _violation(self, message: discord.Message) -> tuple[str, int] | None:
        """Return (reason, timeout_minutes) if the message breaks a rule, else None."""
        key = (message.guild.id, message.author.id)
        now = time.time()

        if len(message.mentions) + len(message.role_mentions) >= config.MASS_MENTION_LIMIT:
            return "Mass mention", config.AUTOMOD_TIMEOUT_MINUTES
        if INVITE_RE.search(message.content):
            return "Server invite link", 0

        times = self.message_times.setdefault(key, deque())
        times.append(now)
        while times and now - times[0] > config.SPAM_SECONDS:
            times.popleft()
        if len(times) >= config.SPAM_MESSAGES:
            times.clear()
            return "Spam (too many messages too fast)", config.AUTOMOD_TIMEOUT_MINUTES

        text = message.content.strip().lower()
        if text:
            recent = self.recent_text.setdefault(key, deque())
            recent.append((now, text))
            while recent and now - recent[0][0] > config.DUPLICATE_SECONDS:
                recent.popleft()
            if sum(1 for _, t in recent if t == text) >= config.DUPLICATE_MESSAGES:
                recent.clear()
                return "Duplicate messages", config.AUTOMOD_TIMEOUT_MINUTES
        return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        if db.get_setting(message.guild.id, "automod", "1") != "1":
            return
        perms = message.author.guild_permissions
        if perms.manage_messages or perms.administrator:
            return

        result = self._violation(message)
        if result is None:
            return
        reason, timeout_minutes = result

        try:
            await message.delete()
        except discord.HTTPException:
            pass
        db.add_warning(message.guild.id, message.author.id, self.bot.user.id, f"Auto-mod: {reason}")
        if timeout_minutes:
            try:
                await message.author.timeout(timedelta(minutes=timeout_minutes), reason=f"Auto-mod: {reason}")
            except discord.Forbidden:
                pass
        try:
            await message.channel.send(
                f"{message.author.mention}, your message was removed: {reason}.", delete_after=8,
            )
        except discord.HTTPException:
            pass
        await modlog.send(
            message.guild, "Auto-mod action", f"{message.author.mention} in {message.channel.mention}",
            color=discord.Color.orange(),
            fields=[("Rule", reason, True), ("Timeout", f"{timeout_minutes} min" if timeout_minutes else "none", True),
                    ("Message", message.content or "-", False)],
        )

    # ------------------------------------------------------------ raid protection
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        now = time.time()
        flags = []

        age_days = (datetime.now(timezone.utc) - member.created_at).days
        if age_days < config.NEW_ACCOUNT_DAYS:
            flags.append(f"Account is only {age_days} day(s) old")

        joins = self.join_times.setdefault(guild.id, deque())
        joins.append(now)
        while joins and now - joins[0] > config.RAID_JOIN_SECONDS:
            joins.popleft()
        if len(joins) >= config.RAID_JOIN_COUNT and db.get_setting(guild.id, "lockdown") != "1":
            await self.start_lockdown(guild, f"{len(joins)} members joined within {config.RAID_JOIN_SECONDS}s")

        if db.get_setting(guild.id, "lockdown") == "1":
            try:
                await member.timeout(timedelta(minutes=config.LOCKDOWN_TIMEOUT_MINUTES), reason="Raid lockdown")
                flags.append(f"Timed out {config.LOCKDOWN_TIMEOUT_MINUTES} min (lockdown is on)")
            except discord.Forbidden:
                flags.append("Lockdown is on but I couldn't time them out")

        await modlog.send(
            guild, "Member joined" + (" (flagged)" if flags else ""), f"{member.mention} ({member.id})",
            color=discord.Color.yellow() if flags else discord.Color.green(),
            fields=[("Flags", "\n".join(flags), False)] if flags else None,
        )

    async def start_lockdown(self, guild: discord.Guild, why: str) -> bool:
        if db.get_setting(guild.id, "prev_verification") is None:
            db.set_setting(guild.id, "prev_verification", guild.verification_level.value)
        db.set_setting(guild.id, "lockdown", "1")
        ok = True
        try:
            await guild.edit(verification_level=discord.VerificationLevel.highest, reason=f"Lockdown: {why}")
        except discord.Forbidden:
            ok = False
        await modlog.send(
            guild, "LOCKDOWN ON", f"{why}\nNew members are timed out and the Verify button is paused. "
            "Use `/lockdown enabled:False` when it's safe." + ("" if ok else "\nI couldn't raise the server's verification level."),
            color=discord.Color.red(),
        )
        return ok

    async def end_lockdown(self, guild: discord.Guild, why: str) -> bool:
        db.set_setting(guild.id, "lockdown", "0")
        ok = True
        prev = db.get_setting(guild.id, "prev_verification")
        if prev is not None:
            try:
                await guild.edit(verification_level=discord.VerificationLevel(int(prev)), reason=f"Lockdown ended: {why}")
            except discord.Forbidden:
                ok = False
            db.delete_setting(guild.id, "prev_verification")
        await modlog.send(guild, "Lockdown off", why, color=discord.Color.green())
        return ok

    @app_commands.command(name="lockdown", description="Turn raid lockdown on or off")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def lockdown(self, interaction: discord.Interaction, enabled: bool):
        await interaction.response.defer(ephemeral=True)
        who = f"by {interaction.user.mention}"
        ok = await (self.start_lockdown(interaction.guild, who) if enabled else self.end_lockdown(interaction.guild, who))
        state = "on" if enabled else "off"
        await interaction.followup.send(
            f"Lockdown is {state}." + ("" if ok else " I couldn't change the server's verification level (missing permission)."),
            ephemeral=True,
        )

    # ------------------------------------------------------------ reports
    async def report_message(self, interaction: discord.Interaction, message: discord.Message):
        guild = interaction.guild
        channel = modlog.get_channel(guild, "report_channel") or modlog.get_channel(guild)
        if channel is None:
            await interaction.response.send_message(
                "Reporting isn't set up on this server yet. Please message a moderator directly.", ephemeral=True
            )
            return
        embed = discord.Embed(title="Message reported", color=discord.Color.red(), timestamp=discord.utils.utcnow())
        embed.add_field(name="Reporter", value=interaction.user.mention, inline=True)
        embed.add_field(name="Author", value=message.author.mention, inline=True)
        embed.add_field(name="Channel", value=message.channel.mention, inline=True)
        embed.add_field(name="Message", value=trunc(message.content or "(no text)", 1000), inline=False)
        embed.add_field(name="Link", value=message.jump_url, inline=False)
        try:
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            await interaction.response.send_message("I couldn't send your report. Please message a moderator.", ephemeral=True)
            return
        await interaction.response.send_message("Thanks, a moderator will take a look.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
