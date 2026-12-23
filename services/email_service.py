"""Brevo transactional email service with async dispatch and demo billing labels."""

import logging
import threading
from datetime import datetime
from urllib.parse import quote
import requests
from markupsafe import escape

from data import get_movie_by_id
from services.security import get_ticket_signature, sign_ticket_id
from services.supabase_service import get_bookings_for_ist_day

logger = logging.getLogger(__name__)
BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"


def send_customer_ticket_email(config, to_email, customer_name, booking_data, food_items_desc="", receipt_url=None):
    api_key = config.get("BREVO_API_KEY", "")
    sender_email = config.get("BREVO_SENDER_EMAIL", "")
    if not api_key or not sender_email or not to_email or "@" not in to_email:
        return False

    raw_ticket_id = str(booking_data.get("ticket_id", "TJP-PASS")).strip().upper()
    ticket_id = escape(raw_ticket_id)
    movie_title = escape(booking_data.get("movie", "Cinema Screening"))
    show_date = escape(booking_data.get("show_date", ""))
    show_time = escape(booking_data.get("show_time", ""))
    raw_seats = booking_data.get("seats", "")
    ticket_total = float(booking_data.get("ticket_total", 0.0))
    food_total = float(booking_data.get("food_total", 0.0))
    grand_total = float(booking_data.get("total_price", ticket_total + food_total))

    movie = get_movie_by_id(booking_data.get("movie_id"))
    screen_info = escape(movie.get("screen", "Screen 1 • Laser Presentation") if movie else "Screen 1 • Laser Presentation")

    seat_list = (
        raw_seats
        if isinstance(raw_seats, list)
        else [s.strip() for s in str(raw_seats).split(",") if s.strip()]
    )
    rendered_seats_html = "".join(
        f'<span style="display:inline-block;background:#1e293b;color:#ffcc00;border:1px solid #ffcc00;'
        f'font-weight:700;font-size:13px;padding:3px 9px;border-radius:6px;margin:2px 3px 2px 0;">{escape(s)}</span>'
        for s in seat_list
    ) or f'<strong style="color:#ffcc00;">{escape(str(raw_seats))}</strong>'

    snacks_html = ""
    if food_items_desc:
        snacks_html = (
            f'<p style="color:#cbd5e1;margin:8px 0;"><strong>Concessions:</strong> '
            f'{escape(food_items_desc)} (Rs. {food_total:,.2f})</p>'
        )

    receipt_link_html = ""
    if receipt_url:
        safe_url = escape(receipt_url)
        receipt_link_html = (
            f'<p style="margin:12px 0 0;"><a href="{safe_url}" '
            f'style="color:#f59e0b;font-weight:700;text-decoration:underline;">View Digital Pass Online →</a></p>'
        )

    qr_payload = sign_ticket_id(raw_ticket_id, secret_key=config["SECRET_KEY"])
    qr_url = f"https://quickchart.io/qr?text={quote(qr_payload, safe='')}&size=260&margin=1"

    ticket_html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>TJP Cinema Demo Ticket</title></head>
<body style="margin:0;padding:28px 12px;background-color:#07090e;font-family:sans-serif;color:#f8fafc;">
  <table align="center" border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width:540px;margin:auto;background-color:#0f1523;border-radius:20px;border:1px solid #1e293b;">
    <tr><td style="padding:24px 28px;background:#161f33;">
      <h1 style="color:#ffffff;margin:0;">🎬 TJP CINEMA</h1>
      <span style="color:#f59e0b;font-weight:700;">DEMO BOOKING CONFIRMED — NO PAYMENT CHARGED</span>
    </td></tr>
    <tr><td style="padding:20px 28px;">
      <h2 style="color:#ffffff;margin:0 0 6px;">{movie_title}</h2>
      <p style="color:#94a3b8;margin:0;">{screen_info}</p>
      <p style="color:#94a3b8;margin:6px 0 0;">Date: {show_date} &bull; Show: {show_time} &bull; Guest: {escape(customer_name)}</p>
    </td></tr>
    <tr><td style="padding:0 28px 20px;color:#cbd5e1;">
      <p style="margin:8px 0;"><strong>Ticket Code:</strong> <span style="color:#f59e0b;font-family:monospace;">{ticket_id}</span></p>
      <p style="margin:8px 0;"><strong>Seats:</strong> {rendered_seats_html}</p>
      {snacks_html}
      <p style="margin:8px 0;"><strong>Demo Total (No Charge):</strong> <span style="color:#22c55e;font-weight:700;">Rs. {grand_total:,.2f}</span></p>
      {receipt_link_html}
    </td></tr>
    <tr><td align="center" style="padding:20px;">
      <div style="display:inline-block;background:#ffffff;padding:12px;border-radius:12px;">
        <img src="{qr_url}" alt="Ticket QR Code" width="160" height="160">
      </div>
      <p style="color:#64748b;font-size:12px;margin:10px 0 0;">Cryptographically signed QR pass — valid for the screening date &amp; entry window.</p>
    </td></tr>
  </table>
</body>
</html>"""

    payload = {
        "sender": {"name": "TJP Cinema Box Office", "email": sender_email},
        "to": [{"email": to_email, "name": customer_name}],
        "subject": f"🎟️ Demo Pass Confirmed: {booking_data.get('movie', 'Cinema Screening')} [{raw_ticket_id}]",
        "htmlContent": ticket_html,
    }
    headers = {"accept": "application/json", "api-key": api_key, "content-type": "application/json"}

    try:
        res = requests.post(BREVO_ENDPOINT, json=payload, headers=headers, timeout=15)
        if res.status_code not in {200, 201, 202}:
            logger.warning("Brevo rejected ticket email (%s): %s", res.status_code, res.text[:200])
            return False
        return True
    except Exception as e:
        logger.error("Brevo Ticket Email Error: %r", e)
        return False


def send_customer_ticket_email_async(config, to_email, customer_name, booking_data, food_items_desc="", receipt_url=None):
    """Dispatch confirmation email on a background daemon thread so checkout stays fast."""
    if not config.get("BREVO_API_KEY") or not config.get("BREVO_SENDER_EMAIL") or not to_email or "@" not in to_email:
        return None

    cfg_copy = dict(config)
    data_copy = dict(booking_data)
    if not cfg_copy.get("ASYNC_EMAIL", True):
        send_customer_ticket_email(cfg_copy, to_email, customer_name, data_copy, food_items_desc, receipt_url)
        return None

    thread = threading.Thread(
        target=send_customer_ticket_email,
        args=(cfg_copy, to_email, customer_name, data_copy, food_items_desc, receipt_url),
        daemon=True,
        name=f"email-{data_copy.get('ticket_id', 'pass')}",
    )
    thread.start()
    return thread


def build_signed_receipt_url(base_url, ticket_id, secret_key):
    sig = get_ticket_signature(ticket_id, secret_key=secret_key)
    return f"{base_url.rstrip('/')}/ticket/{quote(ticket_id, safe='')}?sig={sig}"


def send_cancellation_email(config, to_email, customer_name, booking_data):
    api_key = config.get("BREVO_API_KEY", "")
    sender_email = config.get("BREVO_SENDER_EMAIL", "")
    if not api_key or not sender_email or not to_email or "@" not in to_email:
        return False

    raw_ticket_id = str(booking_data.get("ticket_id", "")).strip().upper()
    movie_title = escape(booking_data.get("movie", "Cinema Screening"))
    show_date = escape(booking_data.get("show_date", ""))
    show_time = escape(booking_data.get("show_time", ""))
    seats = escape(booking_data.get("seats", ""))
    total_price = float(booking_data.get("total_price") or 0.0)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Booking Cancelled</title></head>
<body style="margin:0;padding:28px 12px;background-color:#07090e;font-family:sans-serif;color:#f8fafc;">
  <table align="center" width="100%" style="max-width:520px;margin:auto;background:#0f1523;border-radius:18px;border:1px solid #1e293b;">
    <tr><td style="padding:22px 26px;background:#1f1215;">
      <h1 style="color:#ffffff;margin:0;">🎬 TJP CINEMA</h1>
      <span style="color:#ef4444;font-weight:700;">BOOKING CANCELLED</span>
    </td></tr>
    <tr><td style="padding:22px 26px;color:#cbd5e1;">
      <p>Hi {escape(customer_name or 'Guest')},</p>
      <p>Your demo booking <strong style="color:#f59e0b;font-family:monospace;">{escape(raw_ticket_id)}</strong> has been cancelled and the seats have been released:</p>
      <p><strong>{movie_title}</strong><br>{show_date} &bull; {show_time}<br>Seats: <strong>{seats}</strong><br>Demo Total: Rs. {total_price:,.2f} (no payment was charged)</p>
    </td></tr>
  </table>
</body>
</html>"""

    payload = {
        "sender": {"name": "TJP Cinema Box Office", "email": sender_email},
        "to": [{"email": to_email, "name": customer_name or "Guest"}],
        "subject": f"Booking Cancelled: {booking_data.get('movie', 'Screening')} [{raw_ticket_id}]",
        "htmlContent": html,
    }
    headers = {"accept": "application/json", "api-key": api_key, "content-type": "application/json"}
    try:
        res = requests.post(BREVO_ENDPOINT, json=payload, headers=headers, timeout=15)
        return res.status_code in {200, 201, 202}
    except Exception as e:
        logger.error("Brevo Cancellation Email Error: %r", e)
        return False


def send_cancellation_email_async(config, to_email, customer_name, booking_data):
    if not config.get("BREVO_API_KEY") or not config.get("BREVO_SENDER_EMAIL") or not to_email or "@" not in to_email:
        return None
    cfg_copy = dict(config)
    data_copy = dict(booking_data)
    if not cfg_copy.get("ASYNC_EMAIL", True):
        send_cancellation_email(cfg_copy, to_email, customer_name, data_copy)
        return None
    thread = threading.Thread(
        target=send_cancellation_email,
        args=(cfg_copy, to_email, customer_name, data_copy),
        daemon=True,
        name=f"cancel-email-{data_copy.get('ticket_id', 'pass')}",
    )
    thread.start()
    return thread


def send_daily_revenue_report(config, supabase):
    if not supabase:
        raise RuntimeError("Database connection not configured.")

    ist_zone = config["IST_ZONE"]
    today_str, rows = get_bookings_for_ist_day(supabase, ist_zone)

    total_tickets = 0
    cancelled_tickets = 0
    total_seats = 0
    total_revenue = 0.0
    total_food = 0.0

    for r in rows:
        if r.get("cancelled_at") or str(r.get("status", "")).lower() == "cancelled":
            cancelled_tickets += 1
            continue
        total_tickets += 1
        raw_seats = r.get("seats") or ""
        seat_count = len([s for s in str(raw_seats).split(",") if s.strip()])
        total_seats += seat_count
        price = r.get("total_price")
        if price is not None:
            try:
                total_revenue += float(price)
            except (ValueError, TypeError):
                total_revenue += seat_count * 250.0
        food_val = r.get("food_total")
        if food_val is not None:
            try:
                total_food += float(food_val)
            except (ValueError, TypeError):
                pass

    api_key = config.get("BREVO_API_KEY", "")
    recipient = config.get("ADMIN_REPORT_EMAIL", "")
    sender = config.get("BREVO_SENDER_EMAIL", "")

    summary = {
        "date": today_str,
        "total_tickets": total_tickets,
        "cancelled_tickets": cancelled_tickets,
        "total_seats": total_seats,
        "total_revenue": total_revenue,
        "total_food": total_food,
        "email_sent": False,
    }

    if api_key and recipient and "@" in recipient and sender:
        now_str = datetime.now(ist_zone).strftime("%d %b %Y, %I:%M %p")
        report_html = f"""<div style="font-family:Arial,sans-serif;max-width:550px;margin:auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;background:#ffffff;color:#1a202c;">
  <h2 style="color:#d97706;margin-top:0;">📊 TJP Cinema — Daily Demo Briefing ({today_str})</h2>
  <p style="color:#718096;font-size:0.9rem;">Dispatched on: <strong>{now_str} (IST)</strong></p>
  <hr style="border:none;border-top:1px solid #edf2f7;margin:18px 0;">
  <p><strong>Active Bookings:</strong> {total_tickets}</p>
  <p><strong>Cancelled Bookings:</strong> {cancelled_tickets}</p>
  <p><strong>Seats Reserved:</strong> {total_seats}</p>
  <p><strong>Concessions Total:</strong> Rs. {total_food:,.2f}</p>
  <div style="background:#f0fdf4;border-left:4px solid #16a34a;padding:12px 16px;margin-top:15px;">
    <h3 style="margin:0;color:#16a34a;">Today's Gross Demo Total: Rs. {total_revenue:,.2f}</h3>
  </div>
</div>"""
        payload = {
            "sender": {"name": "TJP Cinema Ops", "email": sender},
            "to": [{"email": recipient, "name": "Cinema Owner"}],
            "subject": f"📊 Daily Revenue Briefing — {today_str}",
            "htmlContent": report_html,
        }
        headers = {"accept": "application/json", "api-key": api_key, "content-type": "application/json"}
        res = requests.post(BREVO_ENDPOINT, json=payload, headers=headers, timeout=20)
        summary["email_sent"] = res.status_code in {200, 201, 202}
        if not summary["email_sent"]:
            logger.warning("Daily report Brevo warning (%s): %s", res.status_code, res.text[:200])

    return summary
