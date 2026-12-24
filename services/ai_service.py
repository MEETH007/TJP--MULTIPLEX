"""Google Gemini AI concierge (Lumière) service with safe output rendering."""

import html
import logging
import re
from datetime import datetime
from urllib.parse import quote

from data import FOOD_MENU, MOVIES, get_movie_tier_prices, is_show_started
from services.supabase_service import get_booked_seat_counts_by_date

logger = logging.getLogger(__name__)

# Current Gemini chat models (older 2.0 / 2.5 models return 404 for new keys)
DEFAULT_CANDIDATE_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
]

EXCLUDED_MODEL_SUBSTRINGS = (
    "tts",
    "audio",
    "embed",
    "imagen",
    "image",
    "vision",
    "veo",
    "aqa",
    "bison",
    "learnlm",
    "robotics",
    "computer-use",
)
DEPRECATED_MODEL_PREFIXES = ("gemini-1.", "gemini-2.0", "gemini-2.5")

SAFE_BOOKING_LINK_RE = re.compile(r"\[BOOK:(\d+):([^\]\r\n]{1,20})\]")
GREETING_RE = re.compile(r"\b(hi|hello|hey|greetings)\b", re.IGNORECASE)
CANCEL_RE = re.compile(r"\b(cancel|cancelling|canceling|cancellation|cancellations|refund|refunds)\b", re.IGNORECASE)
TITLE_STOP_WORDS = frozenset({
    "booking", "pre", "part", "brand", "new", "day", "imax", "encore", "the", "and",
})


def _is_valid_chat_model(model_obj_or_name):
    """Return True if a Gemini model is a supported text-chat flash/pro model."""
    if isinstance(model_obj_or_name, str):
        name = model_obj_or_name.replace("models/", "").strip()
        supported = None
    else:
        name = getattr(model_obj_or_name, "name", "").replace("models/", "").strip()
        supported = getattr(model_obj_or_name, "supported_actions", None)

    if not name:
        return False
    lower = name.lower()
    if lower.startswith(DEPRECATED_MODEL_PREFIXES):
        return False
    if any(bad in lower for bad in EXCLUDED_MODEL_SUBSTRINGS):
        return False
    if "flash" not in lower and "pro" not in lower:
        return False
    if supported is not None and "generateContent" not in supported:
        return False
    return True


def init_gemini_client(api_key):
    """Initialize Gemini client and discover available text-chat flash/pro models."""
    models = list(DEFAULT_CANDIDATE_MODELS)
    if not api_key:
        return None, models

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        try:
            for m in client.models.list():
                name = getattr(m, "name", "").replace("models/", "").strip()
                if _is_valid_chat_model(m) and name not in models:
                    models.append(name)
            logger.info("Active Gemini concierge candidate models: %s", models)
        except Exception as list_err:
            logger.warning("Could not query Gemini model list: %r", list_err)
        return client, models
    except Exception as init_err:
        logger.warning("Could not initialize Gemini client: %r", init_err)
        return None, models


def sanitize_ai_reply(raw_text):
    """Escape all HTML from model output and allow only safe internal booking tokens."""
    escaped = html.escape(str(raw_text or "").strip())

    def _replace_booking_token(match):
        movie_id = match.group(1)
        show_time = html.unescape(match.group(2)).strip()
        href = f"/select-seats?movie_id={movie_id}&amp;time={quote(show_time, safe='')}"
        return f'<a href="{href}" class="concierge-link">Book {html.escape(show_time)} &rarr;</a>'

    rendered = SAFE_BOOKING_LINK_RE.sub(_replace_booking_token, escaped)
    return rendered.replace("\n", "<br>")


def _format_price_summary(movie):
    elite_price, classic_price = get_movie_tier_prices(movie)
    if elite_price == classic_price:
        return f"Rs. {elite_price:.0f} (Classic & Elite)"
    return f"Classic Rs. {classic_price:.0f} | Elite Rs. {elite_price:.0f}"


def build_concierge_reply(
    user_query,
    gemini_client,
    candidate_models,
    supabase,
    ist_zone,
    total_seats_per_show,
    movies=None,
):
    """Return a sanitized HTML reply for Lumière AI Concierge."""
    catalog = movies if movies is not None else MOVIES
    now_ist = datetime.now(ist_zone)
    show_date = now_ist.strftime("%Y-%m-%d")
    booked_counts = {}
    if supabase:
        try:
            booked_counts = get_booked_seat_counts_by_date(supabase, show_date)
        except Exception as sb_err:
            logger.warning("AI seat count warning: %r", sb_err)

    movie_context = []
    for m in catalog:
        m_id = m["id"]
        timing_breakdown = []
        for t in m.get("times", []):
            if is_show_started(show_date, t, ist_zone, now_ist=now_ist):
                continue
            key = f"{m_id}_{t.strip().lower()}"
            available = max(0, total_seats_per_show - booked_counts.get(key, 0))
            timing_breakdown.append(f"{t} ({available} seats left)")
        schedule_text = "; ".join(timing_breakdown) if timing_breakdown else "No remaining shows today"
        movie_context.append(
            f"- id={m_id} | {m['title']} | {m['screen']} | {_format_price_summary(m)} | Showtimes: {schedule_text}"
        )

    menu_items_desc = ", ".join(item["name"] for item in FOOD_MENU.values())
    system_instruction = f"""
You are "Lumière", the personal VIP Cinema Concierge for TJP Cinema multiplex.
Tone: Warm, courteous, articulate, refined, and cinema-savvy.

LIVE MOVIES & REAL-TIME SEAT AVAILABILITY ({show_date}):
{chr(10).join(movie_context)}

FOOD & BEVERAGES MENU (100% Pure Veg):
{menu_items_desc}

CINEMA POLICIES:
- Hall Capacity: {total_seats_per_show} seats (Front rows O-H are Classic; Mid & Rear rows G-A are Elite).
- Active 7-minute seat hold during selection (one active show per visitor; re-locking preserves the original hold timer).
- Cancellations: Signed-in guests can cancel eligible bookings from My Bookings up to 60 minutes before showtime, releasing seats immediately.
- Laser 4K projection & Dolby Atmos audio.
- Demo booking mode: no real payment is charged.

INSTRUCTIONS:
1. Respond in plain text only — DO NOT output raw HTML tags or markdown links.
2. Quote admission prices and live remaining seats directly from the list above.
3. Only recommend upcoming (not started) showtimes today. When recommending one, include: [BOOK:MOVIE_ID:SHOW_TIME] (for example: [BOOK:0:04:00 PM]).
4. Keep replies crisp and helpful (2 to 4 sentences).
"""

    if gemini_client:
        try:
            from google.genai import types

            for model_name in list(candidate_models):
                try:
                    response = gemini_client.models.generate_content(
                        model=model_name,
                        contents=user_query,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=0.7,
                            max_output_tokens=400,
                        ),
                    )
                    if response and response.text:
                        # Promote the working model to the front to avoid repeated warnings on later chats
                        if candidate_models and candidate_models[0] != model_name and model_name in candidate_models:
                            candidate_models.remove(model_name)
                            candidate_models.insert(0, model_name)
                        return sanitize_ai_reply(response.text)
                except Exception as g_err:
                    logger.warning("Concierge model %s failed: %r", model_name, g_err)
                    continue
        except Exception as import_err:
            logger.warning("Gemini types import warning: %r", import_err)

    # Deterministic safe fallback — whole-word checks prevent false matches
    q = user_query.lower()
    if GREETING_RE.search(q):
        return (
            "Welcome to TJP Cinema! I am Lumière, your VIP Concierge. "
            "Ask me about today's showtimes, live seat availability, cancellations, or our Pure-Veg snack bar."
        )
    if CANCEL_RE.search(q):
        return (
            "To cancel a booking, sign in to your account and open My Bookings — eligible tickets can be "
            "cancelled up to 60 minutes before showtime, which releases the seats immediately. "
            "Demo mode does not charge any real payment."
        )
    for m in catalog:
        keywords = [
            w for w in re.split(r"[^a-z0-9]+", m["title"].lower())
            if len(w) > 3 and w not in TITLE_STOP_WORDS
        ]
        if any(re.search(rf"\b{re.escape(k)}\b", q) for k in keywords):
            upcoming = [t for t in m["times"] if not is_show_started(show_date, t, ist_zone, now_ist=now_ist)]
            if upcoming:
                return sanitize_ai_reply(
                    f"{m['title']} is playing in {m['screen']} ({_format_price_summary(m)}). "
                    f"Next upcoming show: [BOOK:{m['id']}:{upcoming[0]}]"
                )
            return sanitize_ai_reply(
                f"All of today's shows for {m['title']} have started. Please pick another date for pre-booking!"
            )

    return "Lumière is temporarily refreshing box office connections. Please pick a showtime on the main screen!"
