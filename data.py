"""Catalog data, non-overlapping schedules, date/time validation, and seat helpers."""

import logging
from datetime import date, datetime, timedelta

logger = logging.getLogger(__name__)

# Exact 442-seat auditorium layout matching templates/seats.html
SEAT_ROW_LAYOUT = {
    "O": range(1, 30),    # 29 seats
    "N": range(1, 32),    # 31 seats
    "M": range(1, 32),    # 31 seats
    "L": range(1, 32),    # 31 seats
    "K": range(1, 32),    # 31 seats
    "J": range(1, 32),    # 31 seats
    "I": range(1, 32),    # 31 seats
    "H": range(1, 32),    # 31 seats
    "G": range(1, 24),    # 23 seats
    "F": range(1, 24),    # 23 seats
    "E": range(1, 24),    # 23 seats
    "D": range(1, 32),    # 31 seats
    "C": range(1, 32),    # 31 seats
    "B": range(1, 32),    # 31 seats
    "A": range(1, 35),    # 34 seats
}

VALID_SEATS = {
    f"{row}{num}" for row, cols in SEAT_ROW_LAYOUT.items() for num in cols
}

# Tier mapping matching the auditorium layout in templates/seats.html:
#   Front (nearest screen): Rows O to H -> Classic
#   Mid (center block):     Rows G to E -> Elite (Prime Center)
#   Rear (last rows):       Rows D to A -> Elite
CLASSIC_ROWS = frozenset({"O", "N", "M", "L", "K", "J", "I", "H"})
PRIME_CENTER_ROWS = frozenset({"G", "F", "E"})
ELITE_ROWS = frozenset({"G", "F", "E", "D", "C", "B", "A"})


def get_seat_tier(seat_code):
    """Return 'Elite' (mid/rear rows G-A) or 'Classic' (front rows O-H) for a seat code."""
    code = str(seat_code or "").strip().upper()
    row = "".join(ch for ch in code if ch.isalpha())
    return "Classic" if row in CLASSIC_ROWS else "Elite"


def get_movie_tier_prices(movie):
    """Return (elite_price, classic_price) for a movie dict, working with or without DB tier columns."""
    base_price = float(movie.get("price", 250.0))
    if movie.get("elite_price") is not None and movie.get("classic_price") is not None:
        return float(movie["elite_price"]), float(movie["classic_price"])

    title_lower = str(movie.get("title") or movie.get("movie") or "").lower()
    screen_lower = str(movie.get("screen") or "").lower()

    if "imax" in title_lower or "imax" in screen_lower:
        return 650.0, 450.0
    if "encore" in title_lower:
        return base_price, base_price
    if "doomsday" in title_lower:
        return 350.0, 200.0
    if "brand new day" in title_lower or "spider-man" in title_lower:
        return 300.0, 200.0
    return base_price, base_price


def get_seat_price(show, seat_code):
    """Return server-side ticket price for a single seat in a show."""
    elite_price, classic_price = get_movie_tier_prices(show)
    return classic_price if get_seat_tier(seat_code) == "Classic" else elite_price


def calculate_seats_ticket_total(show, seats):
    """Compute exact server-side ticket total across mixed Classic/Elite seat selections."""
    return round(sum(get_seat_price(show, s) for s in seats), 2)


# Non-overlapping hall schedule (minimum 195-minute gap between starts on the same screen):
#   Screen 1 (IMAX with Laser):  09:30, 12:45, 16:00, 19:30
#   Screen 2 (Dolby Atmos 4K):   10:00, 13:15, 16:30, 19:45
#   Screen 3 (Prime 3D):         10:30, 13:45, 17:00, 20:15
MOVIES = [
    {
        "id": 0,
        "title": "Odyssey (IMAX)",
        "screen": "Screen 1 • IMAX with Laser",
        "price": 650.0,
        "elite_price": 650.0,
        "classic_price": 450.0,
        "poster_url": "https://dx35vtwkllhj9.cloudfront.net/universalstudios/the-odyssey/images/regions/ca/onesheet.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/f_bKjZeJBBI",
        "times": ["09:30 AM", "04:00 PM"],
    },
    {
        "id": 1,
        "title": "Avengers Doomsday (Pre booking)",
        "screen": "Screen 2 • Dolby Atmos 4K",
        "price": 350.0,
        "elite_price": 350.0,
        "classic_price": 200.0,
        "poster_url": "https://images.weserv.nl/?url=www.impawards.com/2026/posters/avengers_doomsday_ver4.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/irVNGjRFZGk",
        "times": ["10:00 AM", "04:30 PM"],
    },
    {
        "id": 2,
        "title": "Spider-Man: BRAND NEW DAY",
        "screen": "Screen 3 • Prime 3D",
        "price": 300.0,
        "elite_price": 300.0,
        "classic_price": 200.0,
        "poster_url": "https://images.weserv.nl/?url=www.impawards.com/2026/posters/spiderman_brand_new_day.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/62bIsvRcPv0",
        "times": ["10:30 AM", "01:45 PM", "05:00 PM", "08:15 PM"],
    },
    {
        "id": 3,
        "title": "Dune: Part THREE (IMAX)",
        "screen": "Screen 1 • IMAX with Laser",
        "price": 650.0,
        "elite_price": 650.0,
        "classic_price": 450.0,
        "poster_url": "https://images.weserv.nl/?url=www.impawards.com/2026/posters/dune_part_three_ver10.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/NdvqHc56lE0",
        "times": ["12:45 PM", "07:30 PM"],
    },
    {
        "id": 4,
        "title": "Avengers : Endgame Encore",
        "screen": "Screen 2 • Dolby Atmos 4K",
        "price": 250.0,
        "elite_price": 250.0,
        "classic_price": 250.0,
        "poster_url": "https://upload.wikimedia.org/wikipedia/en/0/0d/Avengers_Endgame_poster.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/L2NAh3CIdig",
        "times": ["01:15 PM", "07:45 PM"],
    },
]

FOOD_MENU = {
    "butter_popcorn": {"name": "Classic Butter Popcorn (Salted)", "price": 210.0, "category": "Popcorn", "badge": "Pure Veg", "image": "🍿"},
    "cheese_popcorn": {"name": "Gourmet Cheddar Cheese Popcorn", "price": 260.0, "category": "Popcorn", "badge": "Pure Veg", "image": "🍿"},
    "caramel_popcorn": {"name": "Crunchy Golden Caramel Popcorn", "price": 270.0, "category": "Popcorn", "badge": "Pure Veg", "image": "🍿"},
    "paneer_tikka_burger": {"name": "Crispy Paneer Tikka Burger", "price": 240.0, "category": "Hot Bites", "badge": "Pure Veg", "image": "🍔"},
    "mexican_nachos": {"name": "Crispy Tortilla Nachos & Warm Cheese Dip", "price": 220.0, "category": "Snacks", "badge": "Pure Veg", "image": "🧀"},
    "peri_peri_fries": {"name": "Peri Peri Crinkle French Fries", "price": 190.0, "category": "Snacks", "badge": "Pure Veg", "image": "🍟"},
    "cheese_corn_sandwich": {"name": "Grilled Cheese & Sweet Corn Sandwich", "price": 210.0, "category": "Hot Bites", "badge": "Pure Veg", "image": "🥪"},
    "coca_cola": {"name": "Chilled Coca-Cola Fountain Cup (650ml)", "price": 160.0, "category": "Beverages", "badge": "Pure Veg", "image": "🥤"},
    "cold_coffee": {"name": "Thick Creamy Cold Coffee", "price": 180.0, "category": "Beverages", "badge": "Pure Veg", "image": "🧋"},
}


def load_movies_catalog(supabase=None):
    """Load active movies & showtimes from Supabase if seeded, else return static MOVIES."""
    if not supabase:
        return MOVIES
    try:
        m_res = supabase.table("movies").select("*").eq("is_active", True).order("id").execute()
        s_res = supabase.table("showtimes").select("movie_id, show_time").eq("is_active", True).execute()
        if not m_res.data:
            return MOVIES
        times_by_movie = {}
        for row in (s_res.data or []):
            mid = row.get("movie_id")
            st = (row.get("show_time") or "").strip()
            if st:
                times_by_movie.setdefault(mid, []).append(st)
        catalog = []
        for m in m_res.data:
            mid = m["id"]
            times = times_by_movie.get(mid, [])
            if not times:
                continue
            elite_price, classic_price = get_movie_tier_prices(m)
            catalog.append({
                "id": mid,
                "title": m["title"],
                "screen": m["screen"],
                "price": float(m["price"]),
                "elite_price": elite_price,
                "classic_price": classic_price,
                "poster_url": m.get("poster_url") or "",
                "trailer_url": m.get("trailer_url") or "",
                "times": times,
            })
        return catalog if catalog else MOVIES
    except Exception:
        logger.debug("Using built-in MOVIES catalog (DB movies/showtimes tables unavailable or empty).")
        return MOVIES


def get_all_shows(movies=None):
    source = movies if movies is not None else MOVIES
    show_list = []
    for m in source:
        elite_price, classic_price = get_movie_tier_prices(m)
        for t in m["times"]:
            show_list.append({
                "movie_id": m["id"],
                "movie": m["title"],
                "screen": m["screen"],
                "price": m["price"],
                "elite_price": elite_price,
                "classic_price": classic_price,
                "time": t,
                "poster_url": m["poster_url"],
                "trailer_url": m["trailer_url"],
            })
    return show_list


def get_movie_by_id(movie_id, movies=None):
    source = movies if movies is not None else MOVIES
    for m in source:
        if m["id"] == movie_id:
            return m
    return None


def normalize_seat_list(raw_seats):
    """Return deduplicated, uppercased, whitespace-stripped seat codes preserving order."""
    seen = set()
    cleaned = []
    for s in raw_seats:
        code = str(s).strip().upper()
        if code and code not in seen:
            seen.add(code)
            cleaned.append(code)
    return cleaned


def calculate_server_food_total(form_data, max_qty=20):
    """Compute food cost strictly from server-side FOOD_MENU prices."""
    food_total = 0.0
    ordered_items = []
    for item_id, item_info in FOOD_MENU.items():
        raw_qty = form_data.get(f"qty_{item_id}", "0")
        try:
            qty = max(0, min(int(raw_qty), max_qty))
        except (ValueError, TypeError):
            qty = 0
        if qty > 0:
            food_total += qty * item_info["price"]
            ordered_items.append(f"{qty}x {item_info['name']}")
    return food_total, ", ".join(ordered_items)


def parse_show_datetime(show_date_str, show_time_str, ist_zone):
    """Parse YYYY-MM-DD and '10:00 AM' into a timezone-aware IST datetime, or None."""
    try:
        d = date.fromisoformat(str(show_date_str).strip())
        t = datetime.strptime(str(show_time_str).strip().upper(), "%I:%M %p").time()
        return datetime(d.year, d.month, d.day, t.hour, t.minute, tzinfo=ist_zone)
    except (ValueError, TypeError):
        return None


def is_show_started(show_date_str, show_time_str, ist_zone, now_ist=None):
    """Return True if the show date/time has already started (or cannot be parsed)."""
    show_dt = parse_show_datetime(show_date_str, show_time_str, ist_zone)
    if show_dt is None:
        return True
    current = now_ist or datetime.now(ist_zone)
    return current >= show_dt


def get_valid_booking_dates(ist_zone, prebook_days=7, now_ist=None):
    """Return list of dicts representing selectable booking dates starting today (IST)."""
    today = (now_ist or datetime.now(ist_zone)).date()
    dates = []
    for offset in range(max(1, prebook_days + 1)):
        d = today + timedelta(days=offset)
        label = "Today" if offset == 0 else ("Tomorrow" if offset == 1 else d.strftime("%a, %d %b"))
        dates.append({
            "iso": d.isoformat(),
            "label": label,
            "sub": d.strftime("%d %b"),
        })
    return dates


def resolve_show_date(raw_date, ist_zone, prebook_days=7, now_ist=None):
    """Validate requested booking date within [today, today + prebook_days].

    Returns ISO date string (YYYY-MM-DD), or None if explicitly provided and invalid/out-of-range.
    """
    today = (now_ist or datetime.now(ist_zone)).date()
    if not raw_date or not str(raw_date).strip():
        return today.isoformat()
    try:
        requested = date.fromisoformat(str(raw_date).strip())
    except ValueError:
        return None
    if requested < today or requested > today + timedelta(days=prebook_days):
        return None
    return requested.isoformat()


def evaluate_ticket_window(show_date_str, show_time_str, ist_zone, grace_hours=3, early_minutes=60, now_ist=None):
    """Check whether a ticket's screening date/time is valid for gate admission.

    Returns (status_code, message):
      - ("OK", "")
      - ("TOO_EARLY", reason)
      - ("EXPIRED", reason)
      - ("WRONG_DATE", reason)
      - ("INVALID", reason)
    """
    show_dt = parse_show_datetime(show_date_str, show_time_str, ist_zone)
    if show_dt is None:
        return "INVALID", "Ticket has an invalid screening date or time."

    current = now_ist or datetime.now(ist_zone)
    if show_dt.date() < current.date():
        return "EXPIRED", f"Ticket expired — screening was on {show_date_str} at {show_time_str}."
    if show_dt.date() > current.date():
        return "WRONG_DATE", f"Ticket is for {show_date_str} at {show_time_str}, not today's screening."
    if current < show_dt - timedelta(minutes=early_minutes):
        return (
            "TOO_EARLY",
            f"Entry not open yet — doors open {early_minutes} minutes before the {show_time_str} screening.",
        )
    if current > show_dt + timedelta(hours=grace_hours):
        return "EXPIRED", f"Ticket entry window closed — {show_time_str} show already ended."
    return "OK", ""


def is_booking_cancelled(booking):
    """Return True if a booking dict represents a cancelled booking."""
    return bool(booking.get("cancelled_at") or str(booking.get("status", "")).lower() == "cancelled")


def can_cancel_booking(booking, ist_zone, cutoff_minutes=60, is_admin=False, now_ist=None):
    """Check whether a booking can be cancelled.

    Returns (allowed: bool, reason: str).
    """
    if not booking:
        return False, "Booking not found."
    if is_booking_cancelled(booking):
        return False, "This booking has already been cancelled."
    if booking.get("checked_in_at"):
        return False, "Checked-in tickets cannot be cancelled."
    if is_admin:
        return True, ""

    show_dt = parse_show_datetime(booking.get("show_date"), booking.get("show_time"), ist_zone)
    if show_dt is None:
        return False, "Cannot determine screening time for cancellation."

    current = now_ist or datetime.now(ist_zone)
    if current >= show_dt:
        return False, "This screening has already started and cannot be cancelled."
    if current > show_dt - timedelta(minutes=cutoff_minutes):
        return False, f"Cancellations close {cutoff_minutes} minutes before showtime."
    return True, ""
