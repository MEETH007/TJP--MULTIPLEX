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

    SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
    SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()
    BOOKINGS_PASSWORD = os.environ.get("BOOKINGS_PASSWORD", "").strip()
    ADMIN_RESET_PASSWORD = os.environ.get("ADMIN_RESET_PASSWORD", "").strip()

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()
    BREVO_SENDER_EMAIL = os.environ.get("BREVO_SENDER_EMAIL", "").strip().strip('"').strip("'")
    ADMIN_REPORT_EMAIL = (
        os.environ.get("ADMIN_REPORT_EMAIL") or BREVO_SENDER_EMAIL or ""
    ).strip().strip('"').strip("'")

    # Local HTTP dev defaults to False when FLASK_ENV=development or COOKIE_SECURE=false.
    # Production deployments (HTTPS on Render, etc.) default to True.
    _is_dev = os.environ.get("FLASK_ENV", "").strip().lower() == "development"
    SESSION_COOKIE_SECURE = _as_bool(
        os.environ.get("SESSION_COOKIE_SECURE"),
        default=not _is_dev,
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    HOLD_MINUTES = int(os.environ.get("HOLD_MINUTES", "7"))
    MAX_SEATS_PER_BOOKING = 10
    MAX_FOOD_QTY_PER_ITEM = 20
    TOTAL_SEATS_PER_SHOW = 442
    IST_ZONE = ZoneInfo("Asia/Kolkata")
    PORT = int(os.environ.get("PORT", "5000"))

    @classmethod
    def from_env(cls):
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
            "MAX_SEATS_PER_BOOKING": 10,
            "MAX_FOOD_QTY_PER_ITEM": 20,
            "TOTAL_SEATS_PER_SHOW": 442,
            "IST_ZONE": ZoneInfo("Asia/Kolkata"),
            "PORT": int(os.environ.get("PORT", "5000")),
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
