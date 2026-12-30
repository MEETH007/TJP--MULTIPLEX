"""JSON API endpoints with rate limiting, past-show checks, and single-show holds."""

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from flask import Blueprint, current_app, jsonify, request, session

from data import (
    VALID_SEATS,
    calculate_seats_ticket_total,
    get_all_shows,
    get_seat_price,
    is_show_started,
    load_movies_catalog,
    normalize_seat_list,
    resolve_show_date,
)
from extensions import limiter
from routes.customer import get_session_id
from services.ai_service import build_concierge_reply
from services.security import constant_time_equals, get_csrf_token
from services.supabase_service import lock_seats_atomic

ADMIN_LOCK_RE = re.compile(
    r"^\s*(?:(?:hi|hey|hello|please|can\s+you|could\s+you)[,\s]+)*"
    r"(?:lock|close|exit|leave|logout|log\s+out(?:\s+of)?|sign\s+out(?:\s+of)?|disable)\s+"
    r"(?:the\s+)?(?:admin(?:\s+panel|\s+portal|\s+ledger|\s+mode|\s+console)?|box\s+office(?:\s+console)?|staff\s+mode)"
    r"(?:\s+please)?\s*[.!?]*\s*$",
    re.IGNORECASE,
)

ADMIN_INTENT_RE = re.compile(
    r"^\s*(?:(?:hi|hey|hello|please|lumiere|lumière|can\s+i|could\s+i|i\s+want\s+to|i\s+need\s+to|let\s+me|take\s+me\s+to|bring\s+me\s+to)[,\s]+)*"
    r"(?:(?:open|show|enter|access|go\s+to|unlock|switch\s+to|launch|visit)\s+)?"
    r"(?:the\s+)?(?:admin(?:\s+panel|\s+portal|\s+ledger|\s+mode|\s+console)?|box\s+office(?:\s+console)?|staff\s+mode)"
    r"(?:\s+please)?\s*[.!?]*\s*$",
    re.IGNORECASE,
)

logger = logging.getLogger(__name__)
api_bp = Blueprint("api", __name__)


def _get_json_object():
    """Return parsed JSON object or (None, 400 response) if payload is a list/primitive."""
    raw = request.get_json(silent=True)
    if raw is None:
        return {}, None
    if not isinstance(raw, dict):
        return None, (
            jsonify({"success": False, "message": "Invalid JSON body; expected an object."}),
            400,
        )
    return raw, None


@api_bp.route("/healthz", methods=["GET"])
def healthz():
    return jsonify({"status": "ok"}), 200


@api_bp.route("/api/lock-seats", methods=["POST"])
@limiter.limit(lambda: current_app.config["RATELIMIT_LOCK_SEATS"])
def api_lock_seats():
    if not session.get("user_id"):
        return (
            jsonify({
                "success": False,
                "auth_required": True,
                "login_url": "/login",
                "message": "Please sign in or create an account to hold seats and book tickets.",
            }),
            401,
        )

    data, err_resp = _get_json_object()
    if err_resp is not None:
        return err_resp

    show_id = data.get("show_id")
    raw_seats = data.get("seats", [])
    max_seats = current_app.config["MAX_SEATS_PER_BOOKING"]
    hold_minutes = current_app.config["HOLD_MINUTES"]
    ist_zone = current_app.config["IST_ZONE"]
    prebook_days = current_app.config["PREBOOK_DAYS"]

    show_date = resolve_show_date(data.get("show_date"), ist_zone, prebook_days=prebook_days)
    if show_date is None:
        return jsonify({"success": False, "message": "Invalid booking date selected."}), 400

    if not isinstance(raw_seats, list):
        return jsonify({"success": False, "message": "Invalid seat selection format."}), 400

    seats = normalize_seat_list(raw_seats)
    if not seats or len(seats) > max_seats:
        return (
            jsonify({
                "success": False,
                "message": f"Invalid seat selection (select 1 to {max_seats} seats).",
            }),
            400,
        )

    for s in seats:
        if s not in VALID_SEATS or "," in s:
            return jsonify({"success": False, "message": f"Invalid seat code: {s}"}), 400

    supabase = current_app.extensions["supabase"]
    movies = load_movies_catalog(supabase)
    shows = get_all_shows(movies)
    if (
        show_id is None
        or isinstance(show_id, bool)
        or not isinstance(show_id, int)
        or show_id < 0
        or show_id >= len(shows)
    ):
        return jsonify({"success": False, "message": "Invalid show ID."}), 400

    show = shows[show_id]
    if is_show_started(show_date, show["time"], ist_zone):
        return (
            jsonify({
                "success": False,
                "message": f"The {show['time']} screening on {show_date} has already started.",
            }),
            400,
        )

    user_sid = get_session_id()
    try:
        ok, conflict_seats, expires_iso = lock_seats_atomic(
            supabase,
            show["movie_id"],
            show["movie"],
            show_date,
            show["time"],
            user_sid,
            seats,
            hold_minutes,
        )
        if not ok:
            return (
                jsonify({
                    "success": False,
                    "message": f"Seat(s) {', '.join(conflict_seats)} were just locked or booked by another guest.",
                }),
                409,
            )

        if not expires_iso:
            expires_iso = (datetime.now(timezone.utc) + timedelta(minutes=hold_minutes)).isoformat()
        ticket_total = calculate_seats_ticket_total(show, seats)
        avg_price = round(ticket_total / len(seats), 2)
        seat_prices = {s: get_seat_price(show, s) for s in seats}

        session["active_hold"] = {
            "show_id": show_id,
            "movie_id": show["movie_id"],
            "movie": show["movie"],
            "screen": show.get("screen", ""),
            "show_date": show_date,
            "show_time": show["time"],
            "seats": seats,
            "seat_prices": seat_prices,
            "price_per_seat": avg_price,
            "ticket_total": ticket_total,
            "expires_at": expires_iso,
            "checkout_token": uuid.uuid4().hex,
        }

        return jsonify({
            "success": True,
            "show_date": show_date,
            "seats": seats,
            "ticket_total": ticket_total,
            "expires_at": expires_iso,
            "minutes": hold_minutes,
        })
    except Exception as e:
        logger.error("Atomic lock RPC error: %r", e)
        return jsonify({"success": False, "message": "Could not lock seats securely."}), 500


@api_bp.route("/api/ai-concierge", methods=["POST"])
@limiter.limit(lambda: current_app.config["RATELIMIT_AI"])
def ai_concierge():
    try:
        data, err_resp = _get_json_object()
        if err_resp is not None:
            return jsonify({
                "success": False,
                "message": "Invalid JSON body; expected an object.",
                "reply": "Invalid request format.",
            }), 400

        user_query = str(data.get("message", "")).strip()

        if not user_query:
            return jsonify({
                "reply": "Greetings! I am Lumière. How may I assist your TJP Cinema experience today?"
            })
        if len(user_query) > 300:
            return jsonify({
                "reply": "Please keep your query under 300 characters so I can assist you promptly."
            })

        # Intercept admin lock/unlock requests strictly server-side (never forward passwords to Gemini)
        if ADMIN_LOCK_RE.match(user_query):
            if session.get("admin_unlocked"):
                session.pop("admin_unlocked", None)
                session.pop("csrf_token", None)
                new_csrf = get_csrf_token()
                return jsonify({
                    "reply": "Admin access locked for this session. Returning to the lobby…",
                    "csrf_token": new_csrf,
                    "redirect": "/",
                })
            return jsonify({"reply": "Admin access is already locked."})

        if ADMIN_INTENT_RE.match(user_query):
            if session.get("admin_unlocked"):
                return jsonify({
                    "reply": 'Admin access is active. Open <a href="/bookings">Bookings Ledger →</a> or <a href="/scan">Gate Scanner →</a>.'
                })
            return jsonify({
                "reply": "Please enter your Admin Passcode below to unlock the console:",
                "action": "prompt_admin_password",
            })

        supabase = current_app.extensions.get("supabase")
        movies = load_movies_catalog(supabase)
        reply = build_concierge_reply(
            user_query=user_query,
            gemini_client=current_app.extensions.get("gemini_client"),
            candidate_models=current_app.extensions.get("gemini_models", []),
            supabase=supabase,
            ist_zone=current_app.config["IST_ZONE"],
            total_seats_per_show=current_app.config["TOTAL_SEATS_PER_SHOW"],
            movies=movies,
        )
        return jsonify({"reply": reply})
    except Exception as route_err:
        logger.error("CRITICAL /api/ai-concierge ERROR: %r", route_err)
        return jsonify({
            "reply": "Lumière is temporarily unavailable. Please select your showtime directly."
        }), 200


@api_bp.route("/api/admin-unlock", methods=["POST"])
@limiter.limit(lambda: current_app.config["RATELIMIT_LOGIN"])
def api_admin_unlock():
    """Verify admin passcode from Lumière chat prompt with constant-time compare and rate limiting."""
    data, err_resp = _get_json_object()
    if err_resp is not None:
        return err_resp

    entered = str(data.get("passcode", "")).strip()
    if not entered or not constant_time_equals(entered, current_app.config["BOOKINGS_PASSWORD"]):
        logger.warning("Failed admin unlock attempt via Lumière concierge.")
        return jsonify({"success": False, "message": "Incorrect admin passcode."}), 401

    session.pop("csrf_token", None)
    session["admin_unlocked"] = True
    new_csrf = get_csrf_token()
    return jsonify({
        "success": True,
        "redirect": "/bookings",
        "csrf_token": new_csrf,
        "reply": 'Access granted. Opening <a href="/bookings">Admin Ledger →</a>',
    })
