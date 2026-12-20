"""Membership tools: /whois, /unverify, /stats, and yearly re-verification."""
from __future__ import annotations

import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
import db
import modlog
from helpers import remove_roles
from verifier import VerifierError, cpp_remove_user, cpp_rows

ALL_VERIFICATION_ROLES = [config.VERIFIED_ROLE_NAME, *config.STATUS_ROLE_NAMES]


class Membership(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.expiry_check.start()

    async def cog_unload(self):
        self.expiry_check.cancel()

    # ------------------------------------------------------------ /whois
    @app_commands.command(name="whois", description="Show which email a member verified with (admins only)")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def whois(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer(ephemeral=True)
        try:
            rows = await cpp_rows()
        except VerifierError as e:
            print(f"Verifier error in whois: {e}")
            await interaction.followup.send("I couldn't read the verification records.", ephemeral=True)
            return

        # Only this server's record is shown, so a mod here can't see what other servers a person joined.
        mine = [r for r in rows if r["discord_id"] == member.id and r["guild_id"] == interaction.guild_id]
        embed = discord.Embed(title=f"Whois {member.display_name}", color=discord.Color.blurple())
        embed.add_field(name="Account created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Warnings", value=str(db.count_warnings(interaction.guild_id, member.id)), inline=True)
        if mine:
            embed.add_field(name="Verified email", value=mine[0]["email"], inline=False)
            embed.add_field(name="Verified", value=f"<t:{mine[0]['verified_at']}:R>", inline=True)
        else:
            embed.add_field(name="Verified email", value="No verification record for this server", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)
        await modlog.send(
            interaction.guild, "Whois lookup", f"{interaction.user.mention} looked up {member.mention}"
        )

    # ------------------------------------------------------------ /unverify
    @app_commands.command(name="unverify", description="Revoke a member's verification on this server")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def unverify(self, interaction: discord.Interaction, member: discord.Member, reason: str = "No reason given"):
        await interaction.response.defer(ephemeral=True)
        await remove_roles(member, ALL_VERIFICATION_ROLES, f"Unverified by {interaction.user}: {reason}")
        try:
            removed = await cpp_remove_user(member.id, interaction.guild_id)
        except VerifierError as e:
            print(f"Verifier error in unverify: {e}")
            await interaction.followup.send(
                "I removed their roles but couldn't update the verification records.", ephemeral=True
            )
            return
        # Without this, the "already verified in another server" shortcut would instantly re-verify them.
        db.add_revoked(interaction.guild_id, member.id)
        await interaction.followup.send(
            f"Unverified {member.mention} here ({removed} record(s) removed). They'll have to redo the email check.",
            ephemeral=True,
        )
        await modlog.send(
            interaction.guild, "Member unverified", f"{member.mention} by {interaction.user.mention}",
            color=discord.Color.orange(), fields=[("Reason", reason, False)],
        )

    # ------------------------------------------------------------ /stats
    @app_commands.command(name="stats", description="Verification and activity numbers for this server")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def stats(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            rows = await cpp_rows()
        except VerifierError as e:
            print(f"Verifier error in stats: {e}")
            await interaction.followup.send("I couldn't read the verification records.", ephemeral=True)
            return

        guild = interaction.guild
        now = int(time.time())
        here = [r for r in rows if r["guild_id"] == guild.id]
        humans = sum(1 for m in guild.members if not m.bot)

        embed = discord.Embed(title=f"{guild.name} stats", color=discord.Color.blurple())
        pct = f" ({len(here) * 100 // humans}%)" if humans else ""
        embed.add_field(name="Verified members", value=f"{len(here)} of {humans}{pct}", inline=True)
        embed.add_field(name="Unique emails", value=str(len({r['email'] for r in here})), inline=True)
        embed.add_field(
            name="Verified in last 30 days",
            value=str(sum(1 for r in here if r["verified_at"] >= now - 30 * 86400)),
            inline=True,
        )
        if config.VERIFICATION_MAX_AGE_DAYS > 0:
            soon = now - (config.VERIFICATION_MAX_AGE_DAYS - 30) * 86400
            embed.add_field(
                name="Expiring within 30 days", value=str(sum(1 for r in here if r["verified_at"] < soon)), inline=True
            )
        embed.add_field(
            name="Warnings (30 days)", value=str(db.count_warnings_since(guild.id, now - 30 * 86400)), inline=True
        )
        embed.add_field(name="Upcoming events", value=str(db.count_upcoming_events(guild.id)), inline=True)
        await interaction.followup.send(embed=embed, ephemeral=True)

    # ------------------------------------------------------------ yearly re-verification
    @tasks.loop(hours=24)
    async def expiry_check(self):
        if config.VERIFICATION_MAX_AGE_DAYS <= 0:
            return
        cutoff = time.time() - config.VERIFICATION_MAX_AGE_DAYS * 86400
        try:
            rows = await cpp_rows()
        except VerifierError as e:
            print(f"Verifier error in expiry check: {e}")
            return

        for row in rows:
            if row["verified_at"] >= cutoff:
                continue
            guild = self.bot.get_guild(row["guild_id"])
            if guild is None:
                continue
            try:
                await cpp_remove_user(row["discord_id"], row["guild_id"])
            except VerifierError as e:
                print(f"Could not expire {row['discord_id']}: {e}")
                continue
            db.add_revoked(guild.id, row["discord_id"])  # forces the email flow instead of the shortcut

            member = guild.get_member(row["discord_id"])
            if member:
                await remove_roles(member, ALL_VERIFICATION_ROLES, "Verification expired")
                try:
                    await member.send(
                        f"Your verification in **{guild.name}** expired. Click the Verify button there "
                        "to confirm your email again."
                    )
                except (discord.Forbidden, discord.HTTPException):
                    pass
            await modlog.send(
                guild, "Verification expired", f"<@{row['discord_id']}> must re-verify.", color=discord.Color.orange()
            )

    @expiry_check.before_loop
    async def before_expiry_check(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Membership(bot))
