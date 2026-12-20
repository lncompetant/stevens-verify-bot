"""Bridge to the C++ program. Python runs ./verifier as a subprocess and reads what it prints."""
from __future__ import annotations

import asyncio
import re

import config


class VerifierError(Exception):
    """The C++ program is missing, crashed, timed out, or printed something unexpected."""


# The C++ program reads and rewrites one CSV file. Running one call at a time keeps two
# commands (for example an add and a remove) from clobbering each other's changes.
_lock = asyncio.Lock()


async def run_verifier(*args: str) -> str:
    """Run the verifier with the given arguments (no shell) and return stripped stdout."""
    async with _lock:
        try:
            proc = await asyncio.create_subprocess_exec(
                config.VERIFIER_PATH,
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            raise VerifierError(f"Could not start {config.VERIFIER_PATH}: {e}") from e

        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=config.VERIFIER_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            proc.kill()
            raise VerifierError(f"{config.VERIFIER_PATH} timed out running {args[0]}")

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
    """Return the user's email if they're in the CSV (any server), else None."""
    out = await run_verifier("check", str(discord_id))
    if out.startswith("VERIFIED "):
        return out.split(" ", 1)[1].strip()
    return None


async def cpp_add_user(discord_id: int, guild_id: int, email: str) -> str:
    """Log this user + server in the CSV. Returns 'ADDED' or 'EXISTS'."""
    return await run_verifier("add", str(discord_id), str(guild_id), email)


async def cpp_remove_user(discord_id: int, guild_id: int | None = None) -> int:
    """Remove a user's rows (one server, or all servers if guild_id is None). Returns rows removed."""
    args = ["remove", str(discord_id)]
    if guild_id is not None:
        args.append(str(guild_id))
    match = re.fullmatch(r"REMOVED (\d+)", await run_verifier(*args))
    if not match:
        raise VerifierError("remove returned something unexpected")
    return int(match.group(1))


async def cpp_rows() -> list[dict]:
    """Every row in the CSV as dicts with discord_id, guild_id, email, verified_at."""
    out = await run_verifier("rows")
    rows = []
    for line in out.splitlines():
        parts = line.strip().split(",")
        if len(parts) != 4:
            continue
        try:
            rows.append(
                {
                    "discord_id": int(parts[0]),
                    "guild_id": int(parts[1]),
                    "email": parts[2],
                    "verified_at": int(parts[3]),
                }
            )
        except ValueError:
            continue
    return rows
