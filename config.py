"""All settings in one place. Everything can be overridden from .env."""
import os

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


# --- required secrets ---
DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 465)
SMTP_USER = os.environ["SMTP_USER"]
SMTP_PASS = os.environ["SMTP_PASS"]

# --- C++ verifier ---
VERIFIER_PATH = os.getenv("VERIFIER_PATH", "./verifier")
VERIFIER_TIMEOUT_SECONDS = 10

# --- verification ---
VERIFIED_ROLE_NAME = os.getenv("VERIFIED_ROLE_NAME", "Verified")
STUDENT_ROLE_NAME = os.getenv("STUDENT_ROLE_NAME", "Student")
ALUMNI_ROLE_NAME = os.getenv("ALUMNI_ROLE_NAME", "Alumni")
FACULTY_ROLE_NAME = os.getenv("FACULTY_ROLE_NAME", "Faculty")
STATUS_ROLE_NAMES = [STUDENT_ROLE_NAME, ALUMNI_ROLE_NAME, FACULTY_ROLE_NAME]

# Extra email domains accepted for alumni, comma separated (e.g. "alumni.stevens.edu").
# The C++ Validator reads this same variable, so both sides agree.
ALUMNI_EMAIL_DOMAINS = [
    d.strip().lower() for d in os.getenv("ALUMNI_EMAIL_DOMAINS", "").split(",") if d.strip()
]

CODE_TTL_SECONDS = 10 * 60
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60

# Days until a verification expires and the member must re-verify. 0 = never expire.
VERIFICATION_MAX_AGE_DAYS = _int("VERIFICATION_MAX_AGE_DAYS", 365)

# --- auto-moderation ---
SPAM_MESSAGES = _int("SPAM_MESSAGES", 5)            # this many messages...
SPAM_SECONDS = _int("SPAM_SECONDS", 5)              # ...within this many seconds
DUPLICATE_MESSAGES = _int("DUPLICATE_MESSAGES", 3)  # same text this many times...
DUPLICATE_SECONDS = _int("DUPLICATE_SECONDS", 30)   # ...within this many seconds
MASS_MENTION_LIMIT = _int("MASS_MENTION_LIMIT", 5)
AUTOMOD_TIMEOUT_MINUTES = _int("AUTOMOD_TIMEOUT_MINUTES", 5)

# --- warnings ---
WARN_TIMEOUT_AT = _int("WARN_TIMEOUT_AT", 3)        # auto-timeout when a member hits this many warnings
WARN_TIMEOUT_HOURS = _int("WARN_TIMEOUT_HOURS", 24)

# --- raid protection ---
NEW_ACCOUNT_DAYS = _int("NEW_ACCOUNT_DAYS", 7)
RAID_JOIN_COUNT = _int("RAID_JOIN_COUNT", 10)       # this many joins...
RAID_JOIN_SECONDS = _int("RAID_JOIN_SECONDS", 30)   # ...within this many seconds starts a lockdown
LOCKDOWN_TIMEOUT_MINUTES = _int("LOCKDOWN_TIMEOUT_MINUTES", 10)

# --- club features ---
CLUB_TIMEZONE = os.getenv("CLUB_TIMEZONE", "America/New_York")
DB_PATH = os.getenv("DB_PATH", "bot.db")
