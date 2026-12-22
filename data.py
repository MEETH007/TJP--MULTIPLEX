"""Static catalog data and seat validation helpers for TJP Cinema."""

# Exact 442-seat auditorium layout matching templates/seats.html
SEAT_ROW_LAYOUT = {
    "O": range(1, 30),    # 29 seats
    "N": range(1, 32),    # 31 seats
    "M": range(1, 32),    # 31 seats
    "L": range(1, 32),    # 31 seats
    "K": range(1, 32),    # 31 seats
    "J": range(1, 32),    # 31 seats
    "I": range(1, 32),    # 31 seats (was previously missing from VALID_SEATS!)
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

MOVIES = [
    {
        "id": 0,
        "title": "Odyssey (IMAX)",
        "screen": "Screen 1 • IMAX with Laser",
        "price": 650.0,
        "poster_url": "https://dx35vtwkllhj9.cloudfront.net/universalstudios/the-odyssey/images/regions/ca/onesheet.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/f_bKjZeJBBI",
        "times": ["10:00 AM", "01:30 PM", "04:00 PM", "07:30 PM"],
    },
    {
        "id": 1,
        "title": "Avengers Doomsday (Pre booking)",
        "screen": "Screen 2 • Dolby Atmos 4K",
        "price": 350.0,
        "poster_url": "https://images.weserv.nl/?url=www.impawards.com/2026/posters/avengers_doomsday_ver4.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/irVNGjRFZGk",
        "times": ["10:30 AM", "02:00 PM", "05:30 PM", "09:00 PM"],
    },
    {
        "id": 2,
        "title": "Spider-Man: BRAND NEW DAY",
        "screen": "Screen 3 • Prime 3D",
        "price": 300.0,
        "poster_url": "https://upload.wikimedia.org/wikipedia/en/0/00/Spider-Man_No_Way_Home_poster.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/62bIsvRcPv0",
        "times": ["11:00 AM", "02:30 PM", "06:00 PM", "09:30 PM"],
    },
    {
        "id": 3,
        "title": "Dune: Part THREE (IMAX)",
        "screen": "Screen 1 • IMAX with Laser",
        "price": 650.0,
        "poster_url": "https://upload.wikimedia.org/wikipedia/en/5/52/Dune_Part_Two_poster.jpeg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/NdvqHc56lE0",
        "times": ["10:15 AM", "01:45 PM", "05:15 PM", "08:45 PM"],
    },
    {
        "id": 4,
        "title": "Avengers : Endgame Encore",
        "screen": "Screen 2 • Dolby Atmos 4K",
        "price": 250.0,
        "poster_url": "https://upload.wikimedia.org/wikipedia/en/0/0d/Avengers_Endgame_poster.jpg",
        "trailer_url": "https://www.youtube-nocookie.com/embed/L2NAh3CIdig",
        "times": ["11:30 AM", "03:00 PM", "06:30 PM", "10:00 PM"],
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


def get_all_shows():
    show_list = []
    for m in MOVIES:
        for t in m["times"]:
            show_list.append({
                "movie_id": m["id"],
                "movie": m["title"],
                "screen": m["screen"],
                "price": m["price"],
                "time": t,
                "poster_url": m["poster_url"],
                "trailer_url": m["trailer_url"],
            })
    return show_list


def get_movie_by_id(movie_id):
    for m in MOVIES:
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
