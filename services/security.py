"""Security helpers: CSRF protection, HMAC-signed QR passes, receipt links, constant-time auth."""

import hashlib
import hmac
import re
import secrets
from functools import wraps
from flask import abort, current_app, flash, jsonify, redirect, request, session, url_for

TICKET_ID_RE = re.compile(r"^TJP-[A-F0-9]{8}$")
SIGNED_TOKEN_RE = re.compile(r"^(TJP-[A-F0-9]{8})\.([A-F0-9]{16})$")


def constant_time_equals(a, b):
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def validate_csrf_request():
    """Validate CSRF token from form field or X-CSRF-Token header."""
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return True
    expected = session.get("csrf_token", "")
    supplied = (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or ""
    ).strip()
    if not expected or not supplied:
        return False
    return constant_time_equals(supplied, expected)


def csrf_protect_before_request():
    """Global CSRF check for state-changing requests (skip when disabled in tests)."""
    if not current_app.config.get("CSRF_ENABLED", True):
        return None
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if not validate_csrf_request():
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Invalid or missing CSRF token."}), 403
            abort(403, description="Invalid or missing CSRF token. Please refresh the page and try again.")
    return None


def get_ticket_signature(ticket_id, secret_key=None):
    """Return the 16-hex HMAC-SHA256 signature for a ticket_id."""
    tid = str(ticket_id).strip().upper()
    key = (secret_key if secret_key is not None else current_app.config["SECRET_KEY"]).encode("utf-8")
    return hmac.new(key, tid.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def sign_ticket_id(ticket_id, secret_key=None):
    """Create an HMAC-SHA256 signed QR payload: TJP-XXXXXXXX.<16-hex-sig>."""
    tid = str(ticket_id).strip().upper()
    return f"{tid}.{get_ticket_signature(tid, secret_key=secret_key)}"


def verify_ticket_receipt_signature(ticket_id, provided_sig, secret_key=None):
    """Verify the ?sig=... ownership token for /ticket/<ticket_id>."""
    sig = str(provided_sig or "").strip().lower()
    if not sig or len(sig) != 16:
        return False
    expected = get_ticket_signature(ticket_id, secret_key=secret_key)
    return constant_time_equals(sig, expected)


def parse_and_verify_ticket_input(raw_value, secret_key=None):
    """Verify a scanned QR token or manual Ticket ID.

    Returns tuple (ticket_id, status_flag):
      - (tid, "SIGNED_VALID")   : Valid HMAC-signed QR token.
      - (tid, "SIGNED_INVALID") : Looks like a signed token, but signature is invalid/tampered.
      - (tid, "MANUAL")         : Plain TJP-XXXXXXXX ID entered manually at the gate.
      - (None, "INVALID_FORMAT"): Unrecognized format.
    """
    value = str(raw_value or "").strip()
    if not value:
        return None, "INVALID_FORMAT"

    upper_val = value.upper()
    signed_match = SIGNED_TOKEN_RE.match(upper_val)
    if signed_match:
        tid, provided_sig = signed_match.group(1), signed_match.group(2).lower()
        if verify_ticket_receipt_signature(tid, provided_sig, secret_key=secret_key):
            return tid, "SIGNED_VALID"
        return tid, "SIGNED_INVALID"

    if TICKET_ID_RE.match(upper_val):
        return upper_val, "MANUAL"

    return None, "INVALID_FORMAT"


def admin_required(view_fn):
    """Decorator requiring unlocked admin session."""
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin_unlocked"):
            flash("Please unlock the Admin Ledger first to access this page.")
            return redirect(url_for("admin.view_bookings"))
        return view_fn(*args, **kwargs)
    return wrapped


def is_safe_next_url(target):
    """Allow only local relative redirect paths to prevent open redirects."""
    if not target:
        return False
    value = str(target).strip()
    return value.startswith("/") and not value.startswith("//") and "\\" not in value


def login_required(view_fn):
    """Decorator requiring a signed-in customer account."""
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to access your bookings.")
            next_path = request.full_path.rstrip("?")
            return redirect(url_for("auth.login", next=next_path))
        return view_fn(*args, **kwargs)
    return wrapped
