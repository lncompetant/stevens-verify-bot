"""Club tools: events + RSVPs + reminders, role menus, scheduled announcements."""
from __future__ import annotations

import csv
import io
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
import db
from helpers import TIME_FORMAT_HELP, parse_local_time

# ============================================================ events
def build_event_embed(ev, counts: dict[str, int]) -> discord.Embed:
    cancelled = bool(ev["cancelled"])
    embed = discord.Embed(
        title=("CANCELLED: " if cancelled else "") + ev["title"],
        description=ev["description"] or None,
        color=discord.Color.dark_grey() if cancelled else discord.Color.red(),
    )
    ts = ev["starts_at"]
    embed.add_field(name="When", value=f"<t:{ts}:F>\n<t:{ts}:R>", inline=False)
    embed.add_field(name="Going", value=str(counts["going"]), inline=True)
    embed.add_field(name="Maybe", value=str(counts["maybe"]), inline=True)
    embed.add_field(name="Can't go", value=str(counts["no"]), inline=True)
    embed.set_footer(text=f"Event #{ev['id']}")
    return embed


class RSVPButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"event:(?P<id>\d+):(?P<status>going|maybe|no)",
):
    """One button per RSVP choice. The event id lives in the custom_id so it survives restarts."""

    STYLES = {
        "going": ("Going", discord.ButtonStyle.success),
        "maybe": ("Maybe", discord.ButtonStyle.secondary),
        "no": ("Can't go", discord.ButtonStyle.danger),
    }

    def __init__(self, event_id: int, status: str):
        label, style = self.STYLES[status]
        super().__init__(discord.ui.Button(label=label, style=style, custom_id=f"event:{event_id}:{status}"))
        self.event_id = event_id
        self.status = status

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]), match["status"])

    async def callback(self, interaction: discord.Interaction):
        ev = db.get_event(self.event_id)
        if ev is None or ev["cancelled"]:
            await interaction.response.send_message("This event is no longer available.", ephemeral=True)
            return
        # Clicking the same choice again takes the RSVP back.
        if db.get_rsvp(self.event_id, interaction.user.id) == self.status:
            db.remove_rsvp(self.event_id, interaction.user.id)
        else:
            db.set_rsvp(self.event_id, interaction.user.id, self.status)
        await interaction.response.edit_message(embed=build_event_embed(ev, db.rsvp_counts(self.event_id)))


def event_view(event_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for status in ("going", "maybe", "no"):
        view.add_item(RSVPButton(event_id, status))
    return view


# ============================================================ role menus
DANGEROUS_PERMISSIONS = (
    "administrator", "manage_guild", "manage_roles", "manage_channels", "manage_messages",
    "manage_webhooks", "kick_members", "ban_members", "moderate_members", "mention_everyone",
)


def unsafe_role_reason(role: discord.Role, guild: discord.Guild) -> str | None:
    """Why a role must not be self-assignable (checked when making the menu and on every click)."""
    if role.is_default() or role.managed:
        return "is the @everyone role or managed by a bot/integration"
    if role.name == config.VERIFIED_ROLE_NAME:
        return "is the verification role (it would let anyone skip verification)"
    if role >= guild.me.top_role:
        return "is above my highest role"
    for name in DANGEROUS_PERMISSIONS:
        if getattr(role.permissions, name):
            return f"has the {name.replace('_', ' ')} permission"
    return None


class RoleMenuSelect(discord.ui.DynamicItem[discord.ui.Select], template=r"rolemenu:(?P<id>\d+)"):
    def __init__(self, menu_id: int, options: list[discord.SelectOption] | None = None):
        options = options or [discord.SelectOption(label="-", value="0")]
        super().__init__(
            discord.ui.Select(
                custom_id=f"rolemenu:{menu_id}",
                placeholder="Pick your roles",
                min_values=0,
                max_values=len(options),
                options=options,
            )
        )
        self.menu_id = menu_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Select, match, /):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        guild, member = interaction.guild, interaction.user
        menu_role_ids = db.get_role_menu(self.menu_id)
        if not menu_role_ids:
            await interaction.response.send_message("This menu is no longer available.", ephemeral=True)
            return
        chosen = {int(v) for v in interaction.data.get("values", [])}

        to_add, to_remove = [], []
        for rid in menu_role_ids:  # only roles that are in this menu can ever be touched
            role = guild.get_role(rid)
            if role is None or unsafe_role_reason(role, guild):
                continue
            if rid in chosen and role not in member.roles:
                to_add.append(role)
            elif rid not in chosen and role in member.roles:
                to_remove.append(role)
        try:
            if to_add:
                await member.add_roles(*to_add, reason="Role menu")
            if to_remove:
                await member.remove_roles(*to_remove, reason="Role menu")
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't change those roles. An admin needs to move my role above them.", ephemeral=True
            )
            return
        await interaction.response.send_message("Your roles are updated.", ephemeral=True)


# ============================================================ cog
class Club(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(RSVPButton, RoleMenuSelect)
        self.send_reminders.start()
        self.send_announcements.start()

    async def cog_unload(self):
        self.send_reminders.cancel()
        self.send_announcements.cancel()

    # ------------------------------------------------------------ events
    @app_commands.command(name="event_create", description="Post an event with RSVP buttons and an automatic reminder")
    @app_commands.describe(when=f"Start time ({config.CLUB_TIMEZONE}), as YYYY-MM-DD HH:MM in 24-hour time",
                           channel="Where to post it (defaults to this channel)")
    @app_commands.default_permissions(manage_events=True)
    @app_commands.guild_only()
    async def event_create(
        self,
        interaction: discord.Interaction,
        title: str,
        when: str,
        description: str = "",
        channel: discord.TextChannel | None = None,
    ):
        ts = parse_local_time(when)
        if ts is None:
            await interaction.response.send_message(f"I couldn't read that time. {TIME_FORMAT_HELP}", ephemeral=True)
            return
        if ts <= time.time():
            await interaction.response.send_message("That time is in the past.", ephemeral=True)
            return
        channel = channel or interaction.channel
        event_id = db.create_event(interaction.guild_id, channel.id, title[:200], description[:1500], ts, interaction.user.id)
        ev = db.get_event(event_id)
        try:
            message = await channel.send(embed=build_event_embed(ev, db.rsvp_counts(event_id)), view=event_view(event_id))
        except discord.HTTPException:
            db.cancel_event(event_id)
            await interaction.response.send_message("I couldn't post in that channel.", ephemeral=True)
            return
        db.set_event_message(event_id, message.id)
        await interaction.response.send_message(f"Event #{event_id} posted: {message.jump_url}", ephemeral=True)

    @app_commands.command(name="event_list", description="Upcoming events")
    @app_commands.guild_only()
    async def event_list(self, interaction: discord.Interaction):
        rows = db.upcoming_events(interaction.guild_id)
        if not rows:
            await interaction.response.send_message("No upcoming events.", ephemeral=True)
            return
        lines = []
        for ev in rows:
            link = f"https://discord.com/channels/{ev['guild_id']}/{ev['channel_id']}/{ev['message_id']}"
            lines.append(f"**#{ev['id']}** [{ev['title']}]({link}) - <t:{ev['starts_at']}:f> (<t:{ev['starts_at']}:R>)")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="event_cancel", description="Cancel an event")
    @app_commands.default_permissions(manage_events=True)
    @app_commands.guild_only()
    async def event_cancel(self, interaction: discord.Interaction, event_id: int):
        ev = db.get_event(event_id)
        if ev is None or ev["guild_id"] != interaction.guild_id:
            await interaction.response.send_message("No event with that number here.", ephemeral=True)
            return
        db.cancel_event(event_id)
        ev = db.get_event(event_id)
        channel = interaction.guild.get_channel(ev["channel_id"])
        if channel is not None:
            try:
                message = await channel.fetch_message(ev["message_id"])
                await message.edit(embed=build_event_embed(ev, db.rsvp_counts(event_id)), view=None)
            except discord.HTTPException:
                pass
        await interaction.response.send_message(f"Event #{event_id} cancelled.", ephemeral=True)

    @app_commands.command(name="event_attendance", description="RSVP counts and a CSV of who responded (for funding reports)")
    @app_commands.default_permissions(manage_events=True)
    @app_commands.guild_only()
    async def event_attendance(self, interaction: discord.Interaction, event_id: int):
        ev = db.get_event(event_id)
        if ev is None or ev["guild_id"] != interaction.guild_id:
            await interaction.response.send_message("No event with that number here.", ephemeral=True)
            return
        counts = db.rsvp_counts(event_id)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["discord_id", "name", "response"])
        for row in db.rsvp_list(event_id):
            member = interaction.guild.get_member(row["user_id"])
            writer.writerow([row["user_id"], member.display_name if member else "(left server)", row["status"]])
        file = discord.File(io.BytesIO(buffer.getvalue().encode()), filename=f"event_{event_id}_rsvps.csv")
        await interaction.response.send_message(
            f"**{ev['title']}**: {counts['going']} going, {counts['maybe']} maybe, {counts['no']} can't go. "
            "These are RSVPs, not check-ins.",
            file=file,
            ephemeral=True,
        )

    @tasks.loop(minutes=1)
    async def send_reminders(self):
        now = int(time.time())
        for ev in db.events_due_reminder(now):
            db.mark_reminded(ev["id"])
            channel = self.bot.get_channel(ev["channel_id"])
            if channel is None:
                continue
            going = [r["user_id"] for r in db.rsvp_list(ev["id"]) if r["status"] == "going"][:40]
            mentions = " ".join(f"<@{uid}>" for uid in going)
            try:
                await channel.send(
                    f"**{ev['title']}** starts <t:{ev['starts_at']}:R>! {mentions}".strip(),
                    allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
                )
            except discord.HTTPException as e:
                print(f"Could not send reminder for event {ev['id']}: {e!r}")

    @send_reminders.before_loop
    async def before_reminders(self):
        await self.bot.wait_until_ready()

    # ------------------------------------------------------------ role menus
    @app_commands.command(name="rolemenu_create", description="Post a menu where members pick their own roles")
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def rolemenu_create(
        self,
        interaction: discord.Interaction,
        title: str,
        role1: discord.Role,
        role2: discord.Role | None = None,
        role3: discord.Role | None = None,
        role4: discord.Role | None = None,
        role5: discord.Role | None = None,
        description: str = "",
    ):
        roles = []
        for role in (role1, role2, role3, role4, role5):
            if role is not None and role not in roles:
                roles.append(role)

        for role in roles:
            reason = unsafe_role_reason(role, interaction.guild)
            if reason:
                await interaction.response.send_message(f"**{role.name}** can't go in a role menu: it {reason}.", ephemeral=True)
                return
            if interaction.user.id != interaction.guild.owner_id and role >= interaction.user.top_role:
                await interaction.response.send_message(
                    f"**{role.name}** is at or above your own top role, so you can't hand it out.", ephemeral=True
                )
                return

        menu_id = db.create_role_menu(interaction.guild_id, interaction.channel_id, title[:200], [r.id for r in roles])
        options = [discord.SelectOption(label=r.name[:100], value=str(r.id)) for r in roles]
        view = discord.ui.View(timeout=None)
        view.add_item(RoleMenuSelect(menu_id, options))
        embed = discord.Embed(title=title, description=description or "Pick any roles you want. Deselect to remove them.", color=discord.Color.red())
        try:
            message = await interaction.channel.send(embed=embed, view=view)
        except discord.HTTPException:
            await interaction.response.send_message("I couldn't post in this channel.", ephemeral=True)
            return
        db.set_role_menu_message(menu_id, message.id)
        await interaction.response.send_message("Role menu posted.", ephemeral=True)

    # ------------------------------------------------------------ scheduled announcements
    @app_commands.command(name="announce_schedule", description="Schedule an announcement for later")
    @app_commands.describe(
        when=f"Send time ({config.CLUB_TIMEZONE}), as YYYY-MM-DD HH:MM in 24-hour time",
        message="Use \\n for a new line",
        mention_role="Optional role to ping",
    )
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    async def announce_schedule(
        self,
        interaction: discord.Interaction,
        when: str,
        message: str,
        channel: discord.TextChannel | None = None,
        mention_role: discord.Role | None = None,
    ):
        ts = parse_local_time(when)
        if ts is None:
            await interaction.response.send_message(f"I couldn't read that time. {TIME_FORMAT_HELP}", ephemeral=True)
            return
        if ts <= time.time():
            await interaction.response.send_message("That time is in the past.", ephemeral=True)
            return
        channel = channel or interaction.channel
        ann_id = db.add_announcement(
            interaction.guild_id, channel.id, message.replace("\\n", "\n")[:1800],
            mention_role.id if mention_role else None, ts, interaction.user.id,
        )
        await interaction.response.send_message(
            f"Announcement #{ann_id} scheduled for <t:{ts}:f> in {channel.mention}.", ephemeral=True
        )

    @app_commands.command(name="announce_list", description="Scheduled announcements that haven't been sent yet")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    async def announce_list(self, interaction: discord.Interaction):
        rows = db.list_announcements(interaction.guild_id)
        if not rows:
            await interaction.response.send_message("Nothing scheduled.", ephemeral=True)
            return
        lines = [
            f"**#{r['id']}** <t:{r['send_at']}:f> in <#{r['channel_id']}>: {r['content'][:80]}" for r in rows
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="announce_cancel", description="Cancel a scheduled announcement")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    async def announce_cancel(self, interaction: discord.Interaction, announcement_id: int):
        ok = db.cancel_announcement(interaction.guild_id, announcement_id)
        await interaction.response.send_message(
            "Cancelled." if ok else "No unsent announcement with that number here.", ephemeral=True
        )

    @tasks.loop(minutes=1)
    async def send_announcements(self):
        for ann in db.due_announcements(int(time.time())):
            db.mark_announcement_sent(ann["id"])
            channel = self.bot.get_channel(ann["channel_id"])
            if channel is None:
                continue
            role = channel.guild.get_role(ann["role_id"]) if ann["role_id"] else None
            content = f"{role.mention}\n{ann['content']}" if role else ann["content"]
            try:
                await channel.send(
                    content,
                    allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[role] if role else False),
                )
            except discord.HTTPException as e:
                print(f"Could not send announcement {ann['id']}: {e!r}")

    @send_announcements.before_loop
    async def before_announcements(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Club(bot))
