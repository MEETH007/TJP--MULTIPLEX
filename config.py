import os
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

INSECURE_DEFAULT_SECRET = "tjp_multiplex_secret_super_key_2026"


def _as_bool(value, default=False):
    if value is None or value == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Application configuration loaded from environment variables."""

    @staticmethod
    def from_env():
        """Return a fresh dict of config values from the current environment."""
        is_dev = os.environ.get("FLASK_ENV", "").strip().lower() == "development"
        brevo_sender = os.environ.get("BREVO_SENDER_EMAIL", "").strip().strip('"').strip("'")
        return {
            "SECRET_KEY": os.environ.get("SECRET_KEY", "").strip(),
            "SUPABASE_URL": os.environ.get("SUPABASE_URL", "").strip(),
            "SUPABASE_KEY": os.environ.get("SUPABASE_KEY", "").strip(),
            "BOOKINGS_PASSWORD": os.environ.get("BOOKINGS_PASSWORD", "").strip(),
            "ADMIN_RESET_PASSWORD": os.environ.get("ADMIN_RESET_PASSWORD", "").strip(),
            "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY", "").strip(),
            "BREVO_API_KEY": os.environ.get("BREVO_API_KEY", "").strip(),
            "BREVO_SENDER_EMAIL": brevo_sender,
            "ADMIN_REPORT_EMAIL": (
                os.environ.get("ADMIN_REPORT_EMAIL") or brevo_sender or ""
            ).strip().strip('"').strip("'"),
            "SESSION_COOKIE_SECURE": _as_bool(
                os.environ.get("SESSION_COOKIE_SECURE"),
                default=not is_dev,
            ),
            "SESSION_COOKIE_HTTPONLY": True,
            "SESSION_COOKIE_SAMESITE": "Lax",
            "HOLD_MINUTES": int(os.environ.get("HOLD_MINUTES", "7")),
            "PREBOOK_DAYS": int(os.environ.get("PREBOOK_DAYS", "7")),
            "CHECKIN_EARLY_MINUTES": int(os.environ.get("CHECKIN_EARLY_MINUTES", "60")),
            "CHECKIN_GRACE_HOURS": int(os.environ.get("CHECKIN_GRACE_HOURS", "3")),
            "CANCEL_CUTOFF_MINUTES": int(os.environ.get("CANCEL_CUTOFF_MINUTES", "60")),
            "TRUST_PROXY_COUNT": int(os.environ.get("TRUST_PROXY_COUNT", "1")),
            "MAX_SEATS_PER_BOOKING": 10,
            "MAX_FOOD_QTY_PER_ITEM": 20,
            "TOTAL_SEATS_PER_SHOW": 442,
            "IST_ZONE": ZoneInfo("Asia/Kolkata"),
            "PORT": int(os.environ.get("PORT", "5000")),
            "ASYNC_EMAIL": _as_bool(os.environ.get("ASYNC_EMAIL"), default=True),
            "RATELIMIT_ENABLED": _as_bool(os.environ.get("RATELIMIT_ENABLED"), default=True),
            "RATELIMIT_STORAGE_URI": os.environ.get("RATELIMIT_STORAGE_URI", "memory://").strip() or "memory://",
            "RATELIMIT_LOGIN": os.environ.get("RATELIMIT_LOGIN", "5 per minute"),
            "RATELIMIT_AUTH": os.environ.get("RATELIMIT_AUTH", "10 per minute"),
            "RATELIMIT_LOCK_SEATS": os.environ.get("RATELIMIT_LOCK_SEATS", "15 per minute"),
            "RATELIMIT_AI": os.environ.get("RATELIMIT_AI", "15 per minute"),
            "LOG_LEVEL": os.environ.get("LOG_LEVEL", "INFO").strip().upper(),
        }

    @staticmethod
    def validate(cfg):
        """Fail fast on missing or unsafe required secrets."""
        secret_key = (cfg.get("SECRET_KEY") or "").strip()
        if not secret_key or secret_key == INSECURE_DEFAULT_SECRET:
            raise RuntimeError(
                "CRITICAL: A secure, unique SECRET_KEY environment variable must be configured."
            )
        if not (cfg.get("SUPABASE_URL") or "").strip() or not (cfg.get("SUPABASE_KEY") or "").strip():
            raise RuntimeError(
                "CRITICAL: SUPABASE_URL and SUPABASE_KEY must be set in environment variables."
            )
        if not (cfg.get("BOOKINGS_PASSWORD") or "").strip() or not (cfg.get("ADMIN_RESET_PASSWORD") or "").strip():
            raise RuntimeError(
                "CRITICAL: BOOKINGS_PASSWORD and ADMIN_RESET_PASSWORD must be strictly set in environment variables."
            )
