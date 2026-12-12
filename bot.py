"""
Stevens Discord verification bot (Python side).

Python handles Discord (buttons, pop-ups, roles) and sending the email.
The C++ program (./verifier) owns the user data and the CSV file.
Python talks to it by running it as a subprocess and reading what it prints.

C++ command contract (what ./verifier must support):

  verifier validate-email <email>
      prints:  OK        (valid @stevens.edu address)
               INVALID

  verifier generate-code
      prints:  a 6-digit code, e.g. 048213

  verifier check <discord_id>
      prints:  VERIFIED <email>     (user is in the CSV for ANY server)
               NOT_VERIFIED

  verifier add <discord_id> <guild_id> <email>
      prints:  ADDED     (new row written to the CSV)
               EXISTS    (this user + server is already in the CSV)

Any non-zero exit code is treated as an error.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
VERIFIED_ROLE_NAME = os.getenv("VERIFIED_ROLE_NAME", "Verified")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.environ["SMTP_USER"]
SMTP_PASS = os.environ["SMTP_PASS"]

# Path to the compiled C++ program (use ./verifier.exe on Windows)
VERIFIER_PATH = os.getenv("VERIFIER_PATH", "./verifier")
VERIFIER_TIMEOUT_SECONDS = 10

CODE_TTL_SECONDS = 10 * 60
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60

# user_id -> {"email", "code", "expires", "attempts", "last_sent"}
pending: dict[int, dict] = {}


# ---------- C++ bridge ----------
class VerifierError(Exception):
    """The C++ program is missing, crashed, timed out, or printed something unexpected."""


async def run_verifier(*args: str) -> str:
    """Run ./verifier with the given arguments and return its stdout (stripped).

    Arguments are passed as a list (no shell), so values like emails can't
    be used to inject commands.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            VERIFIER_PATH,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        raise VerifierError(f"Could not start {VERIFIER_PATH}: {e}") from e

    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=VERIFIER_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        proc.kill()
        raise VerifierError(f"{VERIFIER_PATH} timed out running {args[0]}")

    if proc.returncode != 0:
        msg = stderr.decode().strip() or f"exit code {proc.returncode}"
        raise VerifierError(f"{args[0]} failed: {msg}")

    return stdout.decode().strip()


async def cpp_validate_email(email: str) -> bool:
    return await run_verifier("validate-email", email) == "VALID"


async def cpp_generate_code() -> str:
    code = await run_verifier("generate-code")
    if not re.fullmatch(r"\d{6}", code):
        raise VerifierError(f"generate-code returned something unexpected: {code!r}")
    return code


async def cpp_check_user(discord_id: int) -> str | None:
    """Return the user's email if they're already in the CSV (any server), else None."""
    out = await run_verifier("check", str(discord_id))
    if out.startswith("VERIFIED "):
        return out.split(" ", 1)[1].strip()
    return None


async def cpp_add_user(discord_id: int, guild_id: int, email: str) -> str:
    """Log this user + server in the CSV. Returns 'ADDED' or 'EXISTS'."""
    return await run_verifier("add", str(discord_id), str(guild_id), email)


# ---------- email ----------
def _send_email_sync(to_addr: str, code: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Your Stevens Discord verification code"
    msg["From"] = SMTP_USER
    msg["To"] = to_addr
    msg.set_content(
        f"Your verification code is: {code}\n\n"
        f"It expires in {CODE_TTL_SECONDS // 60} minutes.\n"
        "If you didn't request this, you can ignore this email."
    )
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx) as server:
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)


async def send_code_email(to_addr: str, code: str) -> None:
    # smtplib is blocking, so run it off the event loop
    await asyncio.to_thread(_send_email_sync, to_addr, code)


# ---------- roles ----------
async def grant_verified_role(member: discord.Member) -> str | None:
    """Give the Verified role. Returns an error message for the user, or None on success."""
    role = discord.utils.get(member.guild.roles, name=VERIFIED_ROLE_NAME)
    if role is None:
        return f"The **{VERIFIED_ROLE_NAME}** role doesn't exist. Tell a server admin."
    try:
        await member.add_roles(role, reason="Verified Stevens email")
    except discord.Forbidden:
        return (
            "I can't assign the role. An admin needs to move my bot role above "
            f"**{VERIFIED_ROLE_NAME}** in Server Settings -> Roles."
        )
    return None


# ---------- UI ----------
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
        if entry["attempts"] > MAX_ATTEMPTS:
            pending.pop(interaction.user.id, None)
            await interaction.followup.send(
                "Too many wrong attempts. Click **Verify** to start over.", ephemeral=True
            )
            return

        if not secrets.compare_digest(self.code_input.value.strip(), entry["code"]):
            left = MAX_ATTEMPTS - entry["attempts"]
            await interaction.followup.send(f"Wrong code. {left} attempt(s) left.", ephemeral=True)
            return

        # Correct code: give the role...
        error = await grant_verified_role(interaction.user)
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return

        # ...then pass the key values to the C++ program to log them in the CSV
        try:
            result = await cpp_add_user(
                interaction.user.id, interaction.guild_id, entry["email"]
            )
            print(f"Logged {interaction.user.id} in guild {interaction.guild_id}: {result}")
        except VerifierError as e:
            # They're still verified in this server; just tell the console the log failed
            print(f"WARNING: could not log verification to CSV: {e}")

        pending.pop(interaction.user.id, None)
        await interaction.followup.send("You're verified! Welcome to the server.", ephemeral=True)


class CodeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=CODE_TTL_SECONDS)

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
        email = self.email_input.value.strip()

        existing = pending.get(interaction.user.id)
        if existing and time.time() - existing["last_sent"] < RESEND_COOLDOWN_SECONDS:
            wait = int(RESEND_COOLDOWN_SECONDS - (time.time() - existing["last_sent"]))
            await interaction.followup.send(
                f"Please wait {wait}s before requesting another code.", ephemeral=True
            )
            return

        try:
            # C++ decides whether the email is a valid @stevens.edu address
            if not await cpp_validate_email(email):
                await interaction.followup.send(
                    "That's not a valid **@stevens.edu** email address.", ephemeral=True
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
            "expires": now + CODE_TTL_SECONDS,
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
        role = discord.utils.get(interaction.guild.roles, name=VERIFIED_ROLE_NAME)
        if role and role in interaction.user.roles:
            await interaction.response.send_message("You're already verified.", ephemeral=True)
            return

        # Already verified in another server? Ask the C++ program (CSV lookup).
        # This is fast, so it fits inside Discord's 3-second response window.
        try:
            known_email = await cpp_check_user(interaction.user.id)
        except VerifierError as e:
            print(f"Verifier error during check: {e}")
            known_email = None  # fall through to the normal email flow

        if known_email is not None:
            error = await grant_verified_role(interaction.user)
            if error:
                await interaction.response.send_message(error, ephemeral=True)
                return
            try:
                await cpp_add_user(interaction.user.id, interaction.guild_id, known_email)
            except VerifierError as e:
                print(f"WARNING: could not log verification to CSV: {e}")
            await interaction.response.send_message(
                "You're already verified from another server. Welcome!", ephemeral=True
            )
            return

        await interaction.response.send_modal(EmailModal())


# ---------- bot ----------
class VerifyBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True  # needed for on_member_join (enable in the Developer Portal)
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.add_view(VerifyView())
        await self.tree.sync()


bot = VerifyBot()


@bot.event
async def on_member_join(member: discord.Member):
    """If someone verified in another server, verify them here automatically."""
    if member.bot:
        return

    try:
        known_email = await cpp_check_user(member.id)
    except VerifierError as e:
        print(f"Verifier error on join: {e}")
        return

    if known_email is None:
        return  # new person: they'll use the Verify button

    error = await grant_verified_role(member)
    if error:
        print(f"Could not auto-verify {member.id} in {member.guild.id}: {error}")
        return

    try:
        await cpp_add_user(member.id, member.guild.id, known_email)
    except VerifierError as e:
        print(f"WARNING: could not log verification to CSV: {e}")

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


bot.run(DISCORD_TOKEN)
