"""
Stevens Discord verification + moderation bot (Python side).

Python handles Discord (buttons, pop-ups, roles, moderation, club tools) and sending email.
The C++ program (./verifier) owns the verified-user data and the CSV file.
Everything else (warnings, events, settings...) lives in SQLite (see db.py).

C++ command contract (see verifier.py):
  validate-email <email>            -> VALID | NOT_VALID
  generate-code                     -> 6-digit code
  check <discord_id>                -> VERIFIED <email> | NOT_VERIFIED
  add <discord_id> <guild_id> <email> -> ADDED | EXISTS
  remove <discord_id> [guild_id]    -> REMOVED <n>
  rows                              -> every CSV row, one per line
"""

from __future__ import annotations

import asyncio
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

import discord
from discord import app_commands
from discord.ext import commands

import config
import db
import modlog
from helpers import email_domain, grant_role, remove_roles
from verifier import (
    VerifierError,
    cpp_add_user,
    cpp_check_user,
    cpp_generate_code,
    cpp_validate_email,
)

# user_id -> {"email", "code", "expires", "attempts", "last_sent"}
pending: dict[int, dict] = {}


# ---------- email ----------
def _send_email_sync(to_addr: str, code: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Your Stevens Discord verification code"
    msg["From"] = config.SMTP_USER
    msg["To"] = to_addr
    msg.set_content(
        f"Your verification code is: {code}\n\n"
        f"It expires in {config.CODE_TTL_SECONDS // 60} minutes.\n"
        "If you didn't request this, you can ignore this email."
    )
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=ctx) as server:
        server.login(config.SMTP_USER, config.SMTP_PASS)
        server.send_message(msg)


async def send_code_email(to_addr: str, code: str) -> None:
    # smtplib is blocking, so run it off the event loop
    await asyncio.to_thread(_send_email_sync, to_addr, code)


# ---------- roles ----------
async def grant_verified_role(member: discord.Member) -> str | None:
    return await grant_role(member, config.VERIFIED_ROLE_NAME, "Verified Stevens email")


async def apply_alumni_role(member: discord.Member, email: str) -> bool:
    """Alumni are recognized by their email domain. Returns True if the member is an alum."""
    if email_domain(email) in config.ALUMNI_EMAIL_DOMAINS:
        await grant_role(member, config.ALUMNI_ROLE_NAME, "Alumni email domain")
        return True
    return False


def is_locked_down(guild_id: int) -> bool:
    return db.get_setting(guild_id, "lockdown") == "1"


# ---------- UI ----------
class StatusSelect(discord.ui.Select):
    """After verifying, students/staff say which they are (alumni are detected by email domain)."""

    def __init__(self):
        super().__init__(
            placeholder="I am a...",
            options=[
                discord.SelectOption(label="Student", value="student"),
                discord.SelectOption(label="Faculty / staff", value="faculty"),
            ],
        )

    async def callback(self, interaction: discord.Interaction):
        member = interaction.user
        if self.values[0] == "student":
            keep, drop = config.STUDENT_ROLE_NAME, config.FACULTY_ROLE_NAME
        else:
            keep, drop = config.FACULTY_ROLE_NAME, config.STUDENT_ROLE_NAME
        error = await grant_role(member, keep, "Self-selected status")
        if error:
            await interaction.response.edit_message(content=error, view=None)
            return
        await remove_roles(member, [drop], "Self-selected status")
        await interaction.response.edit_message(content=f"Got it, you're set as **{keep}**.", view=None)


class StatusView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
        self.add_item(StatusSelect())


class CodeModal(discord.ui.Modal, title="Enter your verification code"):
    code_input = discord.ui.TextInput(
        label="6-digit code",
        placeholder="123456",
        min_length=6,
        max_length=6,
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        entry = pending.get(interaction.user.id)

        if entry is None:
            await interaction.followup.send(
                "No active code. Click **Verify** again to get a new one.", ephemeral=True
            )
            return

        if time.time() > entry["expires"]:
            pending.pop(interaction.user.id, None)
            await interaction.followup.send(
                "That code expired. Click **Verify** to get a new one.", ephemeral=True
            )
            return

        entry["attempts"] += 1
        if entry["attempts"] > config.MAX_ATTEMPTS:
            pending.pop(interaction.user.id, None)
            await interaction.followup.send(
                "Too many wrong attempts. Click **Verify** to start over.", ephemeral=True
            )
            return

        if not secrets.compare_digest(self.code_input.value.strip(), entry["code"]):
            left = config.MAX_ATTEMPTS - entry["attempts"]
            await interaction.followup.send(f"Wrong code. {left} attempt(s) left.", ephemeral=True)
            return

        # Correct code: give the role...
        error = await grant_verified_role(interaction.user)
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return

        # ...then pass the key values to the C++ program to log them in the CSV
        try:
            result = await cpp_add_user(interaction.user.id, interaction.guild_id, entry["email"])
            print(f"Logged {interaction.user.id} in guild {interaction.guild_id}: {result}")
        except VerifierError as e:
            print(f"WARNING: could not log verification to CSV: {e}")

        db.clear_revoked(interaction.guild_id, interaction.user.id)
        pending.pop(interaction.user.id, None)
        await modlog.send(
            interaction.guild, "Member verified", f"{interaction.user.mention} completed verification.",
            color=discord.Color.green(),
        )

        if await apply_alumni_role(interaction.user, entry["email"]):
            await interaction.followup.send(
                "You're verified! Welcome to the server, and thanks for sticking around as an alum.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                "You're verified! Welcome to the server. One more thing:",
                view=StatusView(),
                ephemeral=True,
            )


class CodeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=config.CODE_TTL_SECONDS)

    @discord.ui.button(label="Enter code", style=discord.ButtonStyle.success)
    async def enter_code(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CodeModal())


class EmailModal(discord.ui.Modal, title="Stevens verification"):
    email_input = discord.ui.TextInput(
        label="Your Stevens email",
        placeholder="yourname@stevens.edu",
        max_length=100,
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        email = self.email_input.value.strip().lower()

        existing = pending.get(interaction.user.id)
        if existing and time.time() - existing["last_sent"] < config.RESEND_COOLDOWN_SECONDS:
            wait = int(config.RESEND_COOLDOWN_SECONDS - (time.time() - existing["last_sent"]))
            await interaction.followup.send(
                f"Please wait {wait}s before requesting another code.", ephemeral=True
            )
            return

        try:
            # C++ decides whether the email is an allowed address
            if not await cpp_validate_email(email):
                await interaction.followup.send(
                    "That's not a valid **@stevens.edu** email address.", ephemeral=True
                )
                return

            # Ban-evasion check: the email of someone banned from this server can't be reused
            if db.is_email_banned(interaction.guild_id, email):
                await modlog.send(
                    interaction.guild, "Ban evasion attempt blocked",
                    f"{interaction.user.mention} tried to verify with the email of a banned member.",
                    color=discord.Color.red(),
                )
                await interaction.followup.send(
                    "That email can't be used to verify on this server. Contact a moderator if you "
                    "think this is a mistake.",
                    ephemeral=True,
                )
                return

            # C++ generates the 6-digit code
            code = await cpp_generate_code()
        except VerifierError as e:
            print(f"Verifier error: {e}")
            await interaction.followup.send(
                "Something went wrong on my end. Please tell a server admin.", ephemeral=True
            )
            return

        try:
            await send_code_email(email, code)
        except Exception as e:
            print(f"Email send failed: {e!r}")
            await interaction.followup.send(
                "I couldn't send the email right now. Try again in a bit.", ephemeral=True
            )
            return

        now = time.time()
        pending[interaction.user.id] = {
            "email": email,
            "code": code,
            "expires": now + config.CODE_TTL_SECONDS,
            "attempts": 0,
            "last_sent": now,
        }
        await interaction.followup.send(
            f"I sent a 6-digit code to **{email}**. Check your inbox (and spam), "
            "then click the button below.",
            view=CodeView(),
            ephemeral=True,
        )


class VerifyView(discord.ui.View):
    """Persistent view: survives bot restarts (timeout=None + custom_id)."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Verify with Stevens email",
        style=discord.ButtonStyle.primary,
        custom_id="stevens_verify:start",
    )
    async def start(self, interaction: discord.Interaction, button: discord.ui.Button):
        if is_locked_down(interaction.guild_id):
            await interaction.response.send_message(
                "Verification is paused while moderators deal with an incident. Please try again later.",
                ephemeral=True,
            )
            return

        role = discord.utils.get(interaction.guild.roles, name=config.VERIFIED_ROLE_NAME)
        if role and role in interaction.user.roles:
            await interaction.response.send_message("You're already verified.", ephemeral=True)
            return

        # Already verified in another server? Ask the C++ program (CSV lookup).
        # Skipped if a moderator revoked or expired their verification here: they redo the email flow.
        known_email = None
        if not db.is_revoked(interaction.guild_id, interaction.user.id):
            try:
                known_email = await cpp_check_user(interaction.user.id)
            except VerifierError as e:
                print(f"Verifier error during check: {e}")

        if known_email is not None and db.is_email_banned(interaction.guild_id, known_email):
            await interaction.response.send_message(
                "That account can't be verified on this server. Contact a moderator.", ephemeral=True
            )
            return

        if known_email is not None:
            error = await grant_verified_role(interaction.user)
            if error:
                await interaction.response.send_message(error, ephemeral=True)
                return
            try:
                await cpp_add_user(interaction.user.id, interaction.guild_id, known_email)
            except VerifierError as e:
                print(f"WARNING: could not log verification to CSV: {e}")
            await apply_alumni_role(interaction.user, known_email)
            await interaction.response.send_message(
                "You're already verified from another server. Welcome!", ephemeral=True
            )
            return

        await interaction.response.send_modal(EmailModal())


# ---------- bot ----------
class VerifyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True          # on_member_join, role changes (enable in the Developer Portal)
        intents.message_content = True  # auto-moderation reads messages (enable in the Developer Portal)
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self):
        for extension in ("cogs.moderation", "cogs.membership", "cogs.club"):
            await self.load_extension(extension)
        self.add_view(VerifyView())
        await self.tree.sync()


bot = VerifyBot()


@bot.event
async def on_member_join(member: discord.Member):
    """If someone verified in another server, verify them here automatically."""
    if member.bot:
        return
    if is_locked_down(member.guild.id) or db.is_revoked(member.guild.id, member.id):
        return

    try:
        known_email = await cpp_check_user(member.id)
    except VerifierError as e:
        print(f"Verifier error on join: {e}")
        return

    if known_email is None:
        return  # new person: they'll use the Verify button

    if db.is_email_banned(member.guild.id, known_email):
        await modlog.send(
            member.guild, "Possible ban evasion",
            f"{member.mention} is verified with an email that belongs to someone banned from this "
            "server. I did not auto-verify them.",
            color=discord.Color.red(),
        )
        return

    error = await grant_verified_role(member)
    if error:
        print(f"Could not auto-verify {member.id} in {member.guild.id}: {error}")
        return

    try:
        await cpp_add_user(member.id, member.guild.id, known_email)
    except VerifierError as e:
        print(f"WARNING: could not log verification to CSV: {e}")
    await apply_alumni_role(member, known_email)

    try:
        await member.send(
            f"Welcome to **{member.guild.name}**! You were already verified in another "
            "server, so you've been verified here automatically."
        )
    except discord.Forbidden:
        pass  # their DMs are closed


@bot.tree.command(name="setup_verify", description="Post the verification message in this channel")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_verify(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Verify you're a Stevens student",
        description=(
            "To access this server you need to verify with your **@stevens.edu** email.\n\n"
            "1. Click the button below and enter your Stevens email\n"
            "2. Check your inbox for a 6-digit code\n"
            "3. Click **Enter code** and submit it"
        ),
        color=discord.Color.red(),
    )
    await interaction.channel.send(embed=embed, view=VerifyView())
    await interaction.response.send_message("Verification message posted.", ephemeral=True)


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (id {bot.user.id})")


if __name__ == "__main__":
    bot.run(config.DISCORD_TOKEN)
