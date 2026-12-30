"""Customer booking flow routes."""

import logging
import re
import uuid
from datetime import datetime, timezone
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from data import (
    FOOD_MENU,
    calculate_server_food_total,
    calculate_seats_ticket_total,
    can_cancel_booking,
    get_all_shows,
    get_movie_by_id,
    get_movie_tier_prices,
    get_valid_booking_dates,
    is_booking_cancelled,
    is_show_started,
    load_movies_catalog,
    resolve_show_date,
)
from services.email_service import build_signed_receipt_url, send_customer_ticket_email_async
from services.security import (
    get_ticket_signature,
    login_required,
    sign_ticket_id,
    verify_ticket_receipt_signature,
)
from services.supabase_service import (
    confirm_booking_transactional,
    get_booking_by_ticket_id,
    get_seat_status_maps,
    verify_active_locks,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
logger = logging.getLogger(__name__)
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


def _get_catalog():
    return load_movies_catalog(current_app.extensions.get("supabase"))


@customer_bp.route("/")
def index():
    ist_zone = current_app.config["IST_ZONE"]
    prebook_days = current_app.config["PREBOOK_DAYS"]
    now_ist = datetime.now(ist_zone)
    booking_dates = get_valid_booking_dates(ist_zone, prebook_days=prebook_days, now_ist=now_ist)
    selected_date = resolve_show_date(request.args.get("date"), ist_zone, prebook_days=prebook_days, now_ist=now_ist)
    if selected_date is None:
        flash("Selected date is outside the available booking window. Showing today's schedule.")
        selected_date = booking_dates[0]["iso"]

    movies = _get_catalog()
    started_show_keys = set()
    for m in movies:
        for t in m["times"]:
            if is_show_started(selected_date, t, ist_zone, now_ist=now_ist):
                started_show_keys.add(f"{m['id']}|{t}")

    return render_template(
        "index.html",
        movies=movies,
        all_shows=get_all_shows(movies),
        booking_dates=booking_dates,
        selected_date=selected_date,
        started_show_keys=started_show_keys,
    )


@customer_bp.route("/select-seats", defaults={"show_id": None})
@customer_bp.route("/select-seats/<int:show_id>")
@login_required
def select_seats(show_id):
    movies = _get_catalog()
    shows = get_all_shows(movies)
    ist_zone = current_app.config["IST_ZONE"]
    prebook_days = current_app.config["PREBOOK_DAYS"]
    now_ist = datetime.now(ist_zone)

    show_date = resolve_show_date(request.args.get("date"), ist_zone, prebook_days=prebook_days, now_ist=now_ist)
    if show_date is None:
        flash("Please choose a valid booking date between today and the next few days.")
        return redirect(url_for("customer.index"))

    req_movie_id = request.args.get("movie_id", type=int)
    req_time = request.args.get("time", "").strip()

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

    if is_show_started(show_date, chosen_show["time"], ist_zone, now_ist=now_ist):
        flash(f"The {chosen_show['time']} screening of {chosen_show['movie']} on {show_date} has already started.")
        return redirect(url_for("customer.index", date=show_date))

    user_sid = get_session_id()
    supabase = current_app.extensions["supabase"]
    try:
        booked, locked_others, locked_me = get_seat_status_maps(
            supabase, chosen_show["movie_id"], show_date, chosen_show["time"], user_sid
        )
    except RuntimeError:
        return "Database unavailable. Please try again shortly.", 503

    unavailable = booked.union(locked_others)
    elite_price, classic_price = get_movie_tier_prices(chosen_show)
    return render_template(
        "seats.html",
        show=chosen_show,
        show_id=chosen_idx,
        movie=chosen_show,
        movie_title=chosen_show["movie"],
        show_time=chosen_show["time"],
        show_date=show_date,
        price=elite_price,
        elite_price=elite_price,
        classic_price=classic_price,
        screen=chosen_show.get("screen", "Screen 1"),
        poster_url=chosen_show.get("poster_url", ""),
        unavailable_seats=list(unavailable),
        my_locked_seats=list(locked_me),
        hold_minutes=current_app.config["HOLD_MINUTES"],
    )


@customer_bp.route("/food-and-snacks", methods=["GET", "POST"])
@login_required
def food_and_snacks():
    """Show concessions & guest details strictly using the server-locked active_hold."""
    active_hold = session.get("active_hold")
    if not active_hold or not active_hold.get("seats") or _is_hold_expired(active_hold):
        session.pop("active_hold", None)
        flash("Your seat hold has expired or is empty. Please select your seats again.")
        return redirect(url_for("customer.index"))

    ist_zone = current_app.config["IST_ZONE"]
    show_date = active_hold.get("show_date") or datetime.now(ist_zone).strftime("%Y-%m-%d")
    if is_show_started(show_date, active_hold["show_time"], ist_zone):
        session.pop("active_hold", None)
        flash("This screening has already started and can no longer be booked.")
        return redirect(url_for("customer.index"))

    user_sid = get_session_id()
    supabase = current_app.extensions["supabase"]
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
        logger.error("food_and_snacks lock verification error: %r", e)
        flash("Could not verify your seat lock right now. Please try again.")
        return redirect(url_for("customer.select_seats", show_id=active_hold.get("show_id", 0), date=show_date))

    if not still_held:
        session.pop("active_hold", None)
        flash("Your seat locks have expired or were released. Please reselect your seats.")
        return redirect(url_for("customer.select_seats", show_id=active_hold.get("show_id", 0), date=show_date))

    movies = _get_catalog()
    movie_obj = get_movie_by_id(active_hold.get("movie_id"), movies=movies)
    if active_hold.get("ticket_total") is not None and active_hold.get("seat_prices"):
        ticket_total = round(float(active_hold["ticket_total"]), 2)
    elif movie_obj:
        ticket_total = calculate_seats_ticket_total(movie_obj, active_hold["seats"])
    else:
        price_per_seat = float(active_hold.get("price_per_seat", 250.0))
        ticket_total = round(price_per_seat * len(active_hold["seats"]), 2)

    enriched_hold = dict(active_hold)
    enriched_hold["show_date"] = show_date
    enriched_hold["ticket_total"] = ticket_total
    enriched_hold.setdefault("checkout_token", uuid.uuid4().hex)
    session["active_hold"] = enriched_hold

    return render_template(
        "food.html",
        active_hold=enriched_hold,
        menu=FOOD_MENU,
        max_food_qty=current_app.config["MAX_FOOD_QTY_PER_ITEM"],
        checkout_token=enriched_hold["checkout_token"],
    )


@customer_bp.route("/confirm-booking", methods=["POST"])
@login_required
def confirm_booking():
    user_sid = get_session_id()
    checkout_token = request.form.get("checkout_token", "").strip()

    # Idempotency: if a double-click resubmits a completed checkout, redirect to the minted pass
    completed = session.get("completed_checkouts", {})
    if checkout_token and checkout_token in completed:
        existing_tid = completed[checkout_token]
        return redirect(
            url_for(
                "customer.view_ticket_receipt",
                ticket_id=existing_tid,
                sig=get_ticket_signature(existing_tid, current_app.config["SECRET_KEY"]),
            )
        )

    active_hold = session.get("active_hold")
    if not active_hold or not active_hold.get("seats") or _is_hold_expired(active_hold):
        session.pop("active_hold", None)
        flash("Your seat selection has expired. Please choose your seats again.")
        return redirect(url_for("customer.index"))

    ist_zone = current_app.config["IST_ZONE"]
    movie_id = active_hold["movie_id"]
    movie = active_hold["movie"]
    show_date = active_hold.get("show_date") or datetime.now(ist_zone).strftime("%Y-%m-%d")
    show_time = active_hold["show_time"]

    if is_show_started(show_date, show_time, ist_zone):
        session.pop("active_hold", None)
        flash("This screening has already started and can no longer be booked.")
        return redirect(url_for("customer.index"))

    selected_seats = active_hold["seats"]
    movies = _get_catalog()
    movie_obj = get_movie_by_id(movie_id, movies=movies)
    if active_hold.get("ticket_total") is not None and active_hold.get("seat_prices"):
        ticket_total = round(float(active_hold["ticket_total"]), 2)
    elif movie_obj:
        ticket_total = calculate_seats_ticket_total(movie_obj, selected_seats)
    else:
        price_per_seat = float(active_hold.get("price_per_seat", 0.0))
        ticket_total = round(price_per_seat * len(selected_seats), 2)

    raw_name = request.form.get("name", "") or active_hold.get("guest_name", "") or session.get("user_name", "")
    raw_email = request.form.get("email", "") or active_hold.get("guest_email", "") or session.get("user_email", "")
    customer_name = "".join(ch for ch in str(raw_name) if ord(ch) >= 32 and ord(ch) != 127).strip()[:120]
    customer_email = "".join(ch for ch in str(raw_email) if ord(ch) >= 32 and ord(ch) != 127).strip().lower()[:160]

    if len(customer_name) < 2:
        flash("Please enter a valid full name (at least 2 characters).")
        return redirect(url_for("customer.food_and_snacks"))
    if not EMAIL_RE.match(customer_email):
        flash("Please enter a valid email address to receive your pass.")
        return redirect(url_for("customer.food_and_snacks"))

    food_total, food_items_desc = calculate_server_food_total(
        request.form, max_qty=current_app.config["MAX_FOOD_QTY_PER_ITEM"]
    )
    total_price = round(ticket_total + food_total, 2)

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
        "user_id": session.get("user_id"),
        "status": "confirmed",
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

    supabase = current_app.extensions["supabase"]
    try:
        status = confirm_booking_transactional(supabase, booking_payload, seat_rows, user_sid)
    except Exception as e:
        logger.warning("Database conflict during checkout: %r", e)
        flash("One or more seats were already booked by another guest during checkout.")
        return redirect(url_for("customer.index"))

    if status == "lock_expired":
        session.pop("active_hold", None)
        flash("Your seat locks have expired or were released. Please reselect.")
        return redirect(url_for("customer.index"))

    # Track ownership & idempotency in session
    owned = list(session.get("owned_tickets", []))
    if ticket_id not in owned:
        owned.append(ticket_id)
        session["owned_tickets"] = owned[-20:]

    if checkout_token:
        completed = dict(session.get("completed_checkouts", {}))
        completed[checkout_token] = ticket_id
        if len(completed) > 10:
            completed.pop(next(iter(completed)), None)
        session["completed_checkouts"] = completed

    # Keep concession line-item summary for immediate receipt display
    if food_items_desc:
        recent_snacks = dict(session.get("recent_snacks", {}))
        recent_snacks[ticket_id] = food_items_desc
        if len(recent_snacks) > 5:
            recent_snacks.pop(next(iter(recent_snacks)), None)
        session["recent_snacks"] = recent_snacks

    sig = get_ticket_signature(ticket_id, current_app.config["SECRET_KEY"])
    if customer_email and "@" in customer_email:
        receipt_url = build_signed_receipt_url(request.host_url, ticket_id, current_app.config["SECRET_KEY"])
        send_customer_ticket_email_async(
            current_app.config,
            customer_email,
            customer_name,
            booking_payload,
            food_items_desc=food_items_desc,
            receipt_url=receipt_url,
        )

    session.pop("active_hold", None)
    return redirect(url_for("customer.view_ticket_receipt", ticket_id=ticket_id, sig=sig))


@customer_bp.route("/ticket/<ticket_id>")
def view_ticket_receipt(ticket_id):
    normalized_id = ticket_id.strip().upper()
    provided_sig = request.args.get("sig", "")
    user_id = session.get("user_id")
    is_session_owner = normalized_id in session.get("owned_tickets", [])
    is_admin = bool(session.get("admin_unlocked"))
    has_valid_sig = verify_ticket_receipt_signature(
        normalized_id, provided_sig, secret_key=current_app.config["SECRET_KEY"]
    )

    if not (is_session_owner or is_admin or has_valid_sig or user_id):
        return (
            render_template(
                "error.html",
                code=403,
                title="Access Denied",
                message="This digital ticket pass is private. Open it using your signed confirmation link or sign in to the account that booked it.",
            ),
            403,
        )

    supabase = current_app.extensions["supabase"]
    try:
        booking = get_booking_by_ticket_id(supabase, normalized_id)
        if not booking:
            if not (is_session_owner or is_admin or has_valid_sig):
                return (
                    render_template(
                        "error.html",
                        code=403,
                        title="Access Denied",
                        message="This digital ticket pass is private.",
                    ),
                    403,
                )
            flash("Ticket receipt not found.")
            return redirect(url_for("customer.index"))

        is_account_owner = bool(user_id and booking.get("user_id") and str(booking.get("user_id")) == str(user_id))
        if not (is_session_owner or is_admin or has_valid_sig or is_account_owner):
            return (
                render_template(
                    "error.html",
                    code=403,
                    title="Access Denied",
                    message="This digital ticket pass belongs to another account.",
                ),
                403,
            )

        movies = _get_catalog()
        movie = get_movie_by_id(booking.get("movie_id"), movies=movies)
        qr_payload = sign_ticket_id(booking["ticket_id"], secret_key=current_app.config["SECRET_KEY"])
        snacks_desc = session.get("recent_snacks", {}).get(booking["ticket_id"], "")
        cancelled = is_booking_cancelled(booking)
        can_cancel = False
        cancel_reason = ""
        if is_account_owner or is_admin:
            can_cancel, cancel_reason = can_cancel_booking(
                booking,
                current_app.config["IST_ZONE"],
                cutoff_minutes=current_app.config["CANCEL_CUTOFF_MINUTES"],
                is_admin=is_admin,
            )

        return render_template(
            "confirmation.html",
            booking=booking,
            movie=movie,
            qr_payload=qr_payload,
            snacks_desc=snacks_desc,
            is_cancelled=cancelled,
            can_cancel=can_cancel,
            cancel_reason=cancel_reason,
        )
    except Exception as e:
        logger.error("Receipt fetch error: %r", e)
        return "Error loading receipt.", 500
