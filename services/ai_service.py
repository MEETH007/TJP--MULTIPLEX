"""Google Gemini AI concierge (Lumière) service with safe output rendering."""

import html
import re
from datetime import datetime
from urllib.parse import quote

from data import FOOD_MENU, MOVIES
from services.supabase_service import get_booked_seat_counts_by_date

DEFAULT_CANDIDATE_MODELS = [
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]

SAFE_BOOKING_LINK_RE = re.compile(
    r"\[BOOK:(\d+):([^\]\r\n]{1,20})\]"
)


def init_gemini_client(api_key):
    """Initialize Gemini client and discover available flash/pro models."""
    models = list(DEFAULT_CANDIDATE_MODELS)
    if not api_key:
        return None, models

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        try:
            for m in client.models.list():
                name = getattr(m, "name", "").replace("models/", "")
                lower = name.lower()
                if any(bad in lower for bad in ["tts", "audio", "embed", "imagen", "vision-preview"]):
                    continue
                if ("flash" in lower or "pro" in lower) and name not in models:
                    models.append(name)
        except Exception as list_err:
            print(">>> Could not query Gemini model list:", repr(list_err))
        return client, models
    except Exception as init_err:
        print(">>> Could not initialize Gemini client:", repr(init_err))
        return None, models


def sanitize_ai_reply(raw_text):
    """Escape all HTML from model output and allow only safe internal booking tokens.

    The model is instructed to emit tokens like [BOOK:0:07:30 PM]. Any raw HTML
    returned by the model (or injected via user prompt) is strictly escaped.
    """
    escaped = html.escape(str(raw_text or "").strip())

    def _replace_booking_token(match):
        movie_id = match.group(1)
        show_time = html.unescape(match.group(2)).strip()
        href = f"/select-seats?movie_id={movie_id}&amp;time={quote(show_time, safe='')}"
        return f'<a href="{href}" class="concierge-link">Book {html.escape(show_time)} &rarr;</a>'

    rendered = SAFE_BOOKING_LINK_RE.sub(_replace_booking_token, escaped)
    return rendered.replace("\n", "<br>")


def build_concierge_reply(user_query, gemini_client, candidate_models, supabase, ist_zone, total_seats_per_show):
    """Return a sanitized HTML reply for Lumière AI Concierge."""
    show_date = datetime.now(ist_zone).strftime("%Y-%m-%d")
    booked_counts = {}
    if supabase:
        try:
            booked_counts = get_booked_seat_counts_by_date(supabase, show_date)
        except Exception as sb_err:
            print("AI seat count warning:", repr(sb_err))

    movie_context = []
    for m in MOVIES:
        m_id = m["id"]
        timing_breakdown = []
        for t in m.get("times", []):
            key = f"{m_id}_{t.strip().lower()}"
            available = max(0, total_seats_per_show - booked_counts.get(key, 0))
            timing_breakdown.append(f"{t} ({available} seats left)")
        movie_context.append(
            f"- id={m_id} | {m['title']} | {m['screen']} | Rs. {m['price']:.0f} | Showtimes: {'; '.join(timing_breakdown)}"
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
- Hall Capacity: {total_seats_per_show} seats.
- Active 7-minute seat hold during selection.
- Laser 4K projection & Dolby Atmos audio.

INSTRUCTIONS:
1. Respond in plain text only — DO NOT output raw HTML tags or markdown links.
2. Quote admission prices and live remaining seats directly from the list above.
3. When recommending a showtime, include a booking token in the exact format: [BOOK:MOVIE_ID:SHOW_TIME] (for example: [BOOK:0:07:30 PM]).
4. Keep replies crisp and helpful (2 to 4 sentences).
"""

    if gemini_client:
        try:
            from google.genai import types

            for model_name in candidate_models:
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
                        return sanitize_ai_reply(response.text)
                except Exception as g_err:
                    print(f"Concierge model {model_name} failed:", repr(g_err))
                    continue
        except Exception as import_err:
            print("Gemini types import warning:", repr(import_err))

    # Deterministic safe fallback when Gemini is unavailable or not configured
    q = user_query.lower()
    if any(w in q for w in ("hi", "hello", "hey")):
        return (
            "Welcome to TJP Cinema! I am Lumière, your VIP Concierge. "
            "Ask me about today's showtimes, live seat availability, or our Pure-Veg snack bar."
        )
    for m in MOVIES:
        keywords = [w for w in m["title"].lower().replace(":", " ").replace("(", " ").replace(")", " ").split() if len(w) > 3]
        if any(k in q for k in keywords):
            first_time = m["times"][0]
            return sanitize_ai_reply(
                f"{m['title']} is playing in {m['screen']} at Rs. {m['price']:.0f}. "
                f"Next showtime: [BOOK:{m['id']}:{first_time}]"
            )

    return "Lumière is temporarily refreshing box office connections. Please pick a showtime on the main screen!"
