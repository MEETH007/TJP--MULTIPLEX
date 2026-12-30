"""Admin ledger and gate scanner routes with rate limiting and atomic check-in."""

import logging
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from data import can_cancel_booking, evaluate_ticket_window, is_booking_cancelled
from extensions import limiter
from services.email_service import send_daily_revenue_report
from services.security import (
    admin_required,
    constant_time_equals,
    parse_and_verify_ticket_input,
)
from services.supabase_service import (
    get_all_bookings,
    get_all_users,
    get_booking_by_ticket_id,
    mark_ticket_checked_in,
    purge_all_records,
)

logger = logging.getLogger(__name__)
admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/scan", methods=["GET", "POST"])
@admin_required
def scan_ticket():
    ticket_data = None
    searched_id = ""
    scan_status = None
    verify_mode = None

    if request.method == "POST":
        searched_id = request.form.get("ticket_id", "").strip()
        parsed_id, verify_mode = parse_and_verify_ticket_input(
            searched_id, secret_key=current_app.config["SECRET_KEY"]
        )

        if verify_mode == "SIGNED_INVALID":
            scan_status = (
                "TAMPERED",
                "Cryptographic QR signature mismatch — this pass appears altered or forged.",
            )
        elif not parsed_id:
            scan_status = (
                "NOT_FOUND",
                "Invalid format. Scan a TJP QR pass or enter a Ticket ID like TJP-A1B2C3D4.",
            )
        else:
            supabase = current_app.extensions["supabase"]
            try:
                ticket_data = get_booking_by_ticket_id(supabase, parsed_id)
                if not ticket_data:
                    scan_status = ("NOT_FOUND", f"No ticket found with ID: {parsed_id}")
                elif is_booking_cancelled(ticket_data):
                    scan_status = (
                        "CANCELLED",
                        f"This booking was cancelled on {ticket_data.get('cancelled_at') or 'record'}. Do not admit.",
                    )
                elif ticket_data.get("checked_in_at"):
                    scan_status = (
                        "ALREADY_USED",
                        f"Already checked in at {ticket_data['checked_in_at']}. Do not admit again.",
                    )
                else:
                    window_code, window_msg = evaluate_ticket_window(
                        ticket_data.get("show_date"),
                        ticket_data.get("show_time"),
                        current_app.config["IST_ZONE"],
                        grace_hours=current_app.config["CHECKIN_GRACE_HOURS"],
                        early_minutes=current_app.config.get("CHECKIN_EARLY_MINUTES", 60),
                    )
                    if window_code != "OK":
                        status_label = window_code if window_code in {"EXPIRED", "TOO_EARLY"} else "WRONG_DATE"
                        scan_status = (status_label, window_msg)
                    else:
                        # Single atomic conditional update prevents two scanners admitting the same ticket
                        checked_in_at = mark_ticket_checked_in(supabase, parsed_id)
                        if checked_in_at is None:
                            refreshed = get_booking_by_ticket_id(supabase, parsed_id) or ticket_data
                            ticket_data = refreshed
                            if is_booking_cancelled(refreshed):
                                scan_status = (
                                    "CANCELLED",
                                    "This booking was just cancelled. Do not admit.",
                                )
                            else:
                                scan_status = (
                                    "ALREADY_USED",
                                    f"Already checked in at {refreshed.get('checked_in_at') or 'just now'} by another scanner. Do not admit again.",
                                )
                        else:
                            ticket_data["checked_in_at"] = checked_in_at
                            suffix = " (QR Signature Verified)" if verify_mode == "SIGNED_VALID" else " (Manual ID Lookup)"
                            scan_status = ("VALID", f"Check-in successful! Welcome to TJP Cinema.{suffix}")
            except Exception as e:
                logger.error("Scan error: %r", e)
                scan_status = ("ERROR", "Error processing ticket scan. Please try again.")

    return render_template(
        "scan.html",
        ticket=ticket_data,
        searched_id=searched_id,
        scan_status=scan_status,
        verify_mode=verify_mode,
    )


@admin_bp.route("/bookings", methods=["GET", "POST"])
@limiter.limit(
    lambda: current_app.config["RATELIMIT_LOGIN"],
    methods=["POST"],
    exempt_when=lambda: request.form.get("action", "authenticate") not in {"authenticate", "reset_bookings"},
)
def view_bookings():
    is_authenticated = bool(session.get("admin_unlocked", False))
    all_bookings = []
    stats = {
        "total_bookings": 0,
        "cancelled_bookings": 0,
        "total_seats": 0,
        "total_revenue": 0.0,
        "checked_in": 0,
        "registered_users": 0,
    }
    registered_users = []

    if request.method == "POST":
        action = request.form.get("action", "authenticate")
        entered_pass = (
            request.form.get("admin_pass")
            or request.form.get("password")
            or request.form.get("passcode")
            or ""
        ).strip()

        if action == "authenticate":
            if constant_time_equals(entered_pass, current_app.config["BOOKINGS_PASSWORD"]):
                session.pop("csrf_token", None)
                session["admin_unlocked"] = True
                is_authenticated = True
                flash("Admin ledger unlocked for this session.")
            else:
                logger.warning("Failed admin login attempt.")
                flash("Incorrect admin passcode.")

        elif action == "logout":
            session.pop("admin_unlocked", None)
            is_authenticated = False
            flash("Admin ledger locked.")
            return redirect(url_for("customer.index"))

        elif action == "reset_bookings":
            if is_authenticated and constant_time_equals(entered_pass, current_app.config["ADMIN_RESET_PASSWORD"]):
                try:
                    purge_all_records(current_app.extensions["supabase"])
                    flash("All booking records and seat holds have been securely purged.")
                except Exception as e:
                    logger.error("Wipe error: %r", e)
                    flash("Failed to wipe database records.")
            else:
                logger.warning("Unauthorized database reset attempt.")
                flash("Unauthorized reset attempt.")

        elif action == "send_report":
            if is_authenticated:
                try:
                    summary = send_daily_revenue_report(
                        current_app.config, current_app.extensions["supabase"]
                    )
                    if summary["email_sent"]:
                        flash(
                            f"Daily briefing emailed ({summary['date']}: {summary['total_tickets']} active bookings, "
                            f"Rs. {summary['total_revenue']:,.2f})."
                        )
                    else:
                        flash(
                            f"Report calculated ({summary['date']}: {summary['total_tickets']} active bookings, "
                            f"Rs. {summary['total_revenue']:,.2f}), but email dispatch is not configured or failed."
                        )
                except Exception as e:
                    logger.error("Report generation error: %r", e)
                    flash("Report generation failed.")
            else:
                flash("Unauthorized report request.")

    if is_authenticated:
        supabase = current_app.extensions["supabase"]
        try:
            raw_bookings = get_all_bookings(supabase)
        except Exception as e:
            logger.error("Supabase fetch error: %r", e)
            raw_bookings = []
            flash("Failed to load live bookings from Supabase.")

        user_active_counts = {}
        user_total_counts = {}
        ist_zone = current_app.config["IST_ZONE"]
        cutoff = current_app.config["CANCEL_CUTOFF_MINUTES"]
        for b in raw_bookings:
            cancelled = is_booking_cancelled(b)
            uid = b.get("user_id")
            if uid is not None:
                user_total_counts[uid] = user_total_counts.get(uid, 0) + 1
                if not cancelled:
                    user_active_counts[uid] = user_active_counts.get(uid, 0) + 1
            can_cancel, _ = can_cancel_booking(b, ist_zone, cutoff_minutes=cutoff, is_admin=True)
            all_bookings.append({**b, "is_cancelled": cancelled, "can_cancel": can_cancel})
            if cancelled:
                stats["cancelled_bookings"] += 1
                continue
            stats["total_bookings"] += 1
            raw_seats = b.get("seats") or ""
            stats["total_seats"] += len([s for s in str(raw_seats).split(",") if s.strip()])
            try:
                stats["total_revenue"] += float(b.get("total_price") or 0.0)
            except (ValueError, TypeError):
                pass
            if b.get("checked_in_at"):
                stats["checked_in"] += 1

        try:
            raw_users = get_all_users(supabase)
        except Exception as e:
            logger.warning("Could not load registered accounts: %r", e)
            raw_users = []

        for u in raw_users:
            uid = u.get("id")
            registered_users.append({
                "id": uid,
                "name": u.get("name") or "Guest",
                "email": u.get("email") or "",
                "created_at": u.get("created_at") or "",
                "active_bookings": user_active_counts.get(uid, 0),
                "total_bookings": user_total_counts.get(uid, 0),
            })
        stats["registered_users"] = len(registered_users)

    return render_template(
        "bookings.html",
        bookings=all_bookings,
        registered_users=registered_users,
        is_authenticated=is_authenticated,
        stats=stats,
    )
