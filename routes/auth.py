"""Customer account routes: register, login, logout, booking history, cancellations."""

import logging
import re
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from data import can_cancel_booking, is_booking_cancelled
from extensions import limiter
from services.email_service import send_cancellation_email_async
from services.security import get_ticket_signature, is_safe_next_url, login_required
from services.supabase_service import (
    cancel_booking_atomic,
    create_user,
    get_booking_by_ticket_id,
    get_bookings_for_user,
    get_user_by_email,
)

logger = logging.getLogger(__name__)
auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LEN = 8


def _start_user_session(user):
    session.pop("csrf_token", None)
    session["user_id"] = str(user["id"])
    session["user_name"] = user["name"]
    session["user_email"] = user["email"]


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["RATELIMIT_AUTH"], methods=["POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("auth.my_bookings"))

    next_url = request.args.get("next") or request.form.get("next") or ""
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:120]
        email = request.form.get("email", "").strip().lower()[:160]
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if len(name) < 2:
            flash("Please enter your full name.")
            return render_template("register.html", name=name, email=email, next_url=next_url), 400
        if not EMAIL_RE.match(email):
            flash("Please enter a valid email address.")
            return render_template("register.html", name=name, email=email, next_url=next_url), 400
        if len(password) < MIN_PASSWORD_LEN:
            flash(f"Password must be at least {MIN_PASSWORD_LEN} characters long.")
            return render_template("register.html", name=name, email=email, next_url=next_url), 400
        if password != confirm:
            flash("Passwords do not match.")
            return render_template("register.html", name=name, email=email, next_url=next_url), 400

        supabase = current_app.extensions["supabase"]
        try:
            existing = get_user_by_email(supabase, email)
            if existing:
                flash("An account with that email already exists. Please sign in.")
                return redirect(url_for("auth.login", next=next_url if is_safe_next_url(next_url) else None))

            pw_hash = generate_password_hash(password)
            user = create_user(supabase, name, email, pw_hash)
            if not user:
                flash("Could not create account. Please try again.")
                return render_template("register.html", name=name, email=email, next_url=next_url), 500
        except Exception as e:
            err_lower = str(e).lower()
            if "23505" in err_lower or "duplicate key" in err_lower or "unique" in err_lower:
                flash("An account with that email already exists. Please sign in.")
                return redirect(url_for("auth.login"))
            logger.error("User registration error: %r", e)
            flash("Account creation failed. Please try again shortly.")
            return render_template("register.html", name=name, email=email, next_url=next_url), 500

        _start_user_session(user)
        flash(f"Welcome to TJP Cinema, {user['name']}!")
        return redirect(next_url if is_safe_next_url(next_url) else url_for("auth.my_bookings"))

    return render_template("register.html", name="", email="", next_url=next_url)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["RATELIMIT_AUTH"], methods=["POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("auth.my_bookings"))

    next_url = request.args.get("next") or request.form.get("next") or ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()[:160]
        password = request.form.get("password", "")

        supabase = current_app.extensions["supabase"]
        try:
            user = get_user_by_email(supabase, email)
        except Exception as e:
            logger.error("Login lookup error: %r", e)
            flash("Sign in is temporarily unavailable. Please try again.")
            return render_template("login.html", email=email, next_url=next_url), 500

        if not user or not check_password_hash(user.get("password_hash", ""), password):
            logger.warning("Failed user login attempt for email=%s", email)
            flash("Incorrect email or password.")
            return render_template("login.html", email=email, next_url=next_url), 401

        _start_user_session(user)
        flash(f"Welcome back, {user['name']}!")
        return redirect(next_url if is_safe_next_url(next_url) else url_for("auth.my_bookings"))

    return render_template("login.html", email="", next_url=next_url)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.pop("user_id", None)
    session.pop("user_name", None)
    session.pop("user_email", None)
    session.pop("csrf_token", None)
    flash("You have been signed out.")
    return redirect(url_for("customer.index"))


@auth_bp.route("/my-bookings")
@login_required
def my_bookings():
    user_id = session["user_id"]
    supabase = current_app.extensions["supabase"]
    ist_zone = current_app.config["IST_ZONE"]
    cutoff = current_app.config["CANCEL_CUTOFF_MINUTES"]
    secret_key = current_app.config["SECRET_KEY"]

    try:
        rows = get_bookings_for_user(supabase, user_id)
    except Exception as e:
        logger.error("my_bookings fetch error: %r", e)
        flash("Could not load your bookings right now.")
        rows = []

    enriched = []
    for b in rows:
        cancelled = is_booking_cancelled(b)
        can_cancel, cancel_reason = can_cancel_booking(b, ist_zone, cutoff_minutes=cutoff, is_admin=False)
        enriched.append({
            **b,
            "is_cancelled": cancelled,
            "can_cancel": can_cancel,
            "cancel_reason": cancel_reason,
            "receipt_sig": get_ticket_signature(b["ticket_id"], secret_key=secret_key),
        })

    return render_template("my_bookings.html", bookings=enriched, cutoff_minutes=cutoff)


@auth_bp.route("/bookings/<ticket_id>/cancel", methods=["POST"])
def cancel_booking(ticket_id):
    normalized_id = ticket_id.strip().upper()
    is_admin = bool(session.get("admin_unlocked"))
    user_id = session.get("user_id")
    redirect_target = request.form.get("next", "")
    fallback_url = url_for("admin.view_bookings") if is_admin and not user_id else url_for("auth.my_bookings")
    dest = redirect_target if is_safe_next_url(redirect_target) else fallback_url

    if not user_id and not is_admin:
        flash("Please sign in to cancel a booking.")
        return redirect(url_for("auth.login", next=url_for("auth.my_bookings")))

    supabase = current_app.extensions["supabase"]
    try:
        booking = get_booking_by_ticket_id(supabase, normalized_id)
    except Exception as e:
        logger.error("Cancel booking fetch error: %r", e)
        flash("Could not process cancellation right now.")
        return redirect(dest)

    if not booking:
        flash("Booking not found.")
        return redirect(dest)

    # Admin can cancel any un-checked-in booking; customers can only cancel their own
    owner_ok = bool(user_id and booking.get("user_id") and str(booking.get("user_id")) == str(user_id))
    if not (is_admin or owner_ok):
        return (
            render_template(
                "error.html",
                code=403,
                title="Access Denied",
                message="You can only cancel bookings linked to your account.",
            ),
            403,
        )

    allowed, reason = can_cancel_booking(
        booking,
        current_app.config["IST_ZONE"],
        cutoff_minutes=current_app.config["CANCEL_CUTOFF_MINUTES"],
        is_admin=is_admin and not owner_ok or is_admin,
    )
    if not allowed:
        flash(reason)
        return redirect(dest)

    try:
        rpc_user_id = None if is_admin else user_id
        status = cancel_booking_atomic(supabase, normalized_id, user_id=rpc_user_id)
    except Exception as e:
        logger.error("Cancel booking RPC error for %s: %r", normalized_id, e)
        flash("Cancellation failed. Please try again shortly.")
        return redirect(dest)

    if status == "ok":
        to_email = booking.get("email") or session.get("user_email", "")
        if to_email and "@" in to_email:
            send_cancellation_email_async(
                current_app.config, to_email, booking.get("name", "Guest"), booking
            )
        flash(f"Booking {normalized_id} has been cancelled and your seats have been released.")
    elif status == "already_cancelled":
        flash("This booking has already been cancelled.")
    elif status == "already_checked_in":
        flash("Checked-in tickets cannot be cancelled.")
    elif status == "forbidden":
        flash("Unauthorized: you can only cancel bookings linked to your account.")
    else:
        flash("Booking not found.")

    return redirect(dest)
