"""Customer booking flow routes."""

import uuid
from datetime import datetime, timezone
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from data import (
    FOOD_MENU,
    MOVIES,
    calculate_server_food_total,
    get_all_shows,
    get_movie_by_id,
)
from services.email_service import send_customer_ticket_email
from services.security import sign_ticket_id
from services.supabase_service import (
    create_booking_with_seats,
    get_booking_by_ticket_id,
    get_seat_status_maps,
    release_session_locks,
    verify_active_locks,
)

customer_bp = Blueprint("customer", __name__)


def get_session_id():
    if "session_uid" not in session:
        session["session_uid"] = uuid.uuid4().hex
    return session["session_uid"]


def _is_hold_expired(active_hold):
    expires_at_str = active_hold.get("expires_at")
    if not expires_at_str:
        return False
    try:
        expires_at = datetime.fromisoformat(str(expires_at_str).replace("Z", "+00:00"))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) >= expires_at
    except ValueError:
        return True


@customer_bp.route("/")
def index():
    return render_template("index.html", movies=MOVIES, all_shows=get_all_shows())


@customer_bp.route("/select-seats", defaults={"show_id": None})
@customer_bp.route("/select-seats/<int:show_id>")
def select_seats(show_id):
    shows = get_all_shows()
    req_movie_id = request.args.get("movie_id", type=int)
    req_time = request.args.get("time", "").strip()
    show_date = datetime.now(current_app.config["IST_ZONE"]).strftime("%Y-%m-%d")

    chosen_show = None
    chosen_idx = 0

    if show_id is not None and 0 <= show_id < len(shows):
        chosen_show = shows[show_id]
        chosen_idx = show_id
    elif req_movie_id is not None:
        for i, s in enumerate(shows):
            if s["movie_id"] == req_movie_id:
                if not req_time or s["time"].lower() == req_time.lower():
                    chosen_show = s
                    chosen_idx = i
                    break

    if not chosen_show:
        chosen_show = shows[0]
        chosen_idx = 0

    user_sid = get_session_id()
    supabase = current_app.extensions["supabase"]
    try:
        booked, locked_others, locked_me = get_seat_status_maps(
            supabase, chosen_show["movie_id"], show_date, chosen_show["time"], user_sid
        )
    except RuntimeError:
        return "Database unavailable. Please try again shortly.", 503

    unavailable = booked.union(locked_others)
    return render_template(
        "seats.html",
        show=chosen_show,
        show_id=chosen_idx,
        movie=chosen_show,
        movie_title=chosen_show["movie"],
        show_time=chosen_show["time"],
        show_date=show_date,
        price=chosen_show.get("price", 250.0),
        screen=chosen_show.get("screen", "Screen 1"),
        poster_url=chosen_show.get("poster_url", ""),
        unavailable_seats=list(unavailable),
        my_locked_seats=list(locked_me),
        hold_minutes=current_app.config["HOLD_MINUTES"],
    )


@customer_bp.route("/food-and-snacks", methods=["GET", "POST"])
def food_and_snacks():
    """Show concessions & guest details strictly using the server-locked active_hold."""
    active_hold = session.get("active_hold")
    if not active_hold or not active_hold.get("seats") or _is_hold_expired(active_hold):
        session.pop("active_hold", None)
        flash("Your seat hold has expired or is empty. Please select your seats again.")
        return redirect(url_for("customer.index"))

    # Verify the DB locks still exist and haven't expired
    user_sid = get_session_id()
    supabase = current_app.extensions["supabase"]
    show_date = active_hold.get("show_date") or datetime.now(current_app.config["IST_ZONE"]).strftime("%Y-%m-%d")
    try:
        still_held = verify_active_locks(
            supabase,
            active_hold["movie_id"],
            show_date,
            active_hold["show_time"],
            user_sid,
            active_hold["seats"],
        )
    except Exception as e:
        print("food_and_snacks lock verification error:", repr(e))
        flash("Could not verify your seat lock right now. Please try again.")
        return redirect(url_for("customer.select_seats", show_id=active_hold.get("show_id", 0)))

    if not still_held:
        session.pop("active_hold", None)
        flash("Your seat locks have expired or were released. Please reselect your seats.")
        return redirect(url_for("customer.select_seats", show_id=active_hold.get("show_id", 0)))

    # Ensure derived fields exist without clobbering show_date, expires_at, or seats
    price_per_seat = float(active_hold.get("price_per_seat", 250.0))
    enriched_hold = dict(active_hold)
    enriched_hold["show_date"] = show_date
    enriched_hold["ticket_total"] = round(price_per_seat * len(enriched_hold["seats"]), 2)
    session["active_hold"] = enriched_hold

    return render_template(
        "food.html",
        active_hold=enriched_hold,
        menu=FOOD_MENU,
        max_food_qty=current_app.config["MAX_FOOD_QTY_PER_ITEM"],
    )


@customer_bp.route("/confirm-booking", methods=["POST"])
def confirm_booking():
    user_sid = get_session_id()
    active_hold = session.get("active_hold")

    if not active_hold or not active_hold.get("seats") or _is_hold_expired(active_hold):
        session.pop("active_hold", None)
        flash("Your seat selection has expired. Please choose your seats again.")
        return redirect(url_for("customer.index"))

    movie_id = active_hold["movie_id"]
    movie = active_hold["movie"]
    show_date = active_hold.get("show_date") or datetime.now(current_app.config["IST_ZONE"]).strftime("%Y-%m-%d")
    show_time = active_hold["show_time"]
    selected_seats = active_hold["seats"]
    price_per_seat = float(active_hold.get("price_per_seat", 0.0))
    ticket_total = round(price_per_seat * len(selected_seats), 2)

    customer_name = (request.form.get("name", "").strip() or active_hold.get("guest_name", "") or "Guest")[:120]
    customer_email = (request.form.get("email", "").strip() or active_hold.get("guest_email", ""))[:160]

    food_total, food_items_desc = calculate_server_food_total(
        request.form, max_qty=current_app.config["MAX_FOOD_QTY_PER_ITEM"]
    )
    total_price = round(ticket_total + food_total, 2)

    supabase = current_app.extensions["supabase"]
    try:
        if not verify_active_locks(supabase, movie_id, show_date, show_time, user_sid, selected_seats):
            session.pop("active_hold", None)
            flash("Your seat locks have expired or were released. Please reselect.")
            return redirect(url_for("customer.index"))
    except Exception as e:
        print("Lock verification error:", repr(e))
        return "System verification error.", 500

    ticket_id = f"TJP-{uuid.uuid4().hex[:8].upper()}"
    booking_payload = {
        "ticket_id": ticket_id,
        "name": customer_name,
        "email": customer_email,
        "movie_id": movie_id,
        "movie": movie,
        "show_date": show_date,
        "show_time": show_time,
        "seats": ",".join(selected_seats),
        "ticket_total": ticket_total,
        "food_total": food_total,
        "total_price": total_price,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    seat_rows = [
        {
            "ticket_id": ticket_id,
            "movie_id": movie_id,
            "show_date": show_date,
            "show_time": show_time,
            "seat_code": s,
        }
        for s in selected_seats
    ]

    try:
        create_booking_with_seats(supabase, booking_payload, seat_rows)
    except Exception as e:
        print("Database conflict during checkout:", repr(e))
        flash("One or more seats were already booked by another guest during checkout.")
        return redirect(url_for("customer.index"))

    release_session_locks(supabase, movie_id, show_date, show_time, user_sid)

    if customer_email and "@" in customer_email:
        send_customer_ticket_email(
            current_app.config,
            customer_email,
            customer_name,
            booking_payload,
            food_items_desc=food_items_desc,
        )

    # Preserve concession line-item summary for the immediate receipt view without requiring a schema change
    recent_snacks = dict(session.get("recent_snacks", {}))
    if food_items_desc:
        recent_snacks[ticket_id] = food_items_desc
        # Keep session compact
        if len(recent_snacks) > 5:
            oldest_key = next(iter(recent_snacks))
            recent_snacks.pop(oldest_key, None)
        session["recent_snacks"] = recent_snacks

    session.pop("active_hold", None)
    return redirect(url_for("customer.view_ticket_receipt", ticket_id=ticket_id))


@customer_bp.route("/ticket/<ticket_id>")
def view_ticket_receipt(ticket_id):
    normalized_id = ticket_id.strip().upper()
    supabase = current_app.extensions["supabase"]
    try:
        booking = get_booking_by_ticket_id(supabase, normalized_id)
        if not booking:
            flash("Ticket receipt not found.")
            return redirect(url_for("customer.index"))
        movie = get_movie_by_id(booking.get("movie_id"))
        qr_payload = sign_ticket_id(booking["ticket_id"], secret_key=current_app.config["SECRET_KEY"])
        snacks_desc = session.get("recent_snacks", {}).get(booking["ticket_id"], "")
        return render_template(
            "confirmation.html",
            booking=booking,
            movie=movie,
            qr_payload=qr_payload,
            snacks_desc=snacks_desc,
        )
    except Exception as e:
        print("Receipt fetch error:", repr(e))
        return "Error loading receipt.", 500
