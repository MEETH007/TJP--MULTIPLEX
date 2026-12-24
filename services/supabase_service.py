"""Supabase database operations with pagination, atomic check-in, and transactional RPCs."""

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)
DEFAULT_PAGE_SIZE = 1000


def fetch_all_rows(query_factory, page_size=DEFAULT_PAGE_SIZE):
    """Paginate past Supabase's default 1,000-row response cap using .range()."""
    all_rows = []
    offset = 0
    while True:
        query = query_factory()
        if hasattr(query, "range"):
            res = query.range(offset, offset + page_size - 1).execute()
        else:
            res = query.execute()
            return list(res.data or [])
        batch = list(res.data or [])
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return all_rows


def get_booked_seats(supabase, movie_id, show_date, show_time):
    """Retrieve permanently booked seats. Fails closed on DB errors."""
    try:
        rows = fetch_all_rows(
            lambda: supabase.table("booking_seats")
            .select("seat_code")
            .eq("movie_id", movie_id)
            .eq("show_date", show_date)
            .eq("show_time", show_time)
        )
        booked = set()
        for row in rows:
            code = str(row.get("seat_code", "")).strip().upper()
            if code:
                booked.add(code)
        return booked
    except Exception as e:
        logger.error("CRITICAL get_booked_seats fail-closed error: %r", e)
        raise RuntimeError("Database connection failure. Halting to prevent double booking.") from e


def get_seat_status_maps(supabase, movie_id, show_date, show_time, current_session_id):
    """Return (booked_set, locked_by_others, locked_by_me)."""
    booked_set = get_booked_seats(supabase, movie_id, show_date, show_time)
    locked_by_others = set()
    locked_by_me = set()

    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        rows = fetch_all_rows(
            lambda: supabase.table("seat_locks")
            .select("seat_code, session_id")
            .eq("movie_id", movie_id)
            .eq("show_date", show_date)
            .eq("show_time", show_time)
            .gt("expires_at", now_iso)
        )
        for lock in rows:
            code = str(lock.get("seat_code", "")).strip().upper()
            if not code or code in booked_set:
                continue
            if lock.get("session_id") == current_session_id:
                locked_by_me.add(code)
            else:
                locked_by_others.add(code)
    except Exception as e:
        logger.warning("get_seat_status_maps lock warning: %r", e)

    return booked_set, locked_by_others, locked_by_me


def release_all_session_locks(supabase, session_id):
    """Release all active seat holds owned by a session across every show."""
    try:
        supabase.table("seat_locks").delete().eq("session_id", session_id).execute()
    except Exception as e:
        logger.warning("Could not release prior session locks: %r", e)


def _parse_iso_utc(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def lock_seats_atomic(supabase, movie_id, movie_title, show_date, show_time, session_id, seats, ttl_minutes):
    """Call Postgres RPC to atomically lock seats. Returns (ok, conflict_seats, expires_at_iso).

    Preserves the session's earliest active unexpired hold timer so re-locking
    cannot extend a hold indefinitely, and enforces one active show hold per session
    even on older DBs where lock_seats_atomic hasn't been re-applied yet.
    """
    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    preserved_expiry_dt = None
    try:
        prior = (
            supabase.table("seat_locks")
            .select("expires_at")
            .eq("session_id", session_id)
            .gt("expires_at", now_iso)
            .execute()
        )
        for row in (prior.data or []):
            dt = _parse_iso_utc(row.get("expires_at"))
            if dt and dt > now_utc:
                if preserved_expiry_dt is None or dt < preserved_expiry_dt:
                    preserved_expiry_dt = dt
    except Exception as prior_err:
        logger.warning("Prior hold expiry check warning: %r", prior_err)

    rpc_res = supabase.rpc(
        "lock_seats_atomic",
        {
            "p_movie_id": movie_id,
            "p_movie_title": movie_title,
            "p_show_date": show_date,
            "p_show_time": show_time,
            "p_session_id": session_id,
            "p_seats": list(seats),
            "p_ttl_minutes": ttl_minutes,
        },
    ).execute()

    result_data = rpc_res.data
    if isinstance(result_data, list) and len(result_data) > 0:
        result_data = result_data[0]

    if isinstance(result_data, dict) and result_data.get("status") == "conflict":
        return False, result_data.get("seats", []), None

    rpc_expiry_dt = _parse_iso_utc(result_data.get("expires_at")) if isinstance(result_data, dict) else None
    fresh_expiry_dt = rpc_expiry_dt or (now_utc + timedelta(minutes=ttl_minutes))
    final_expiry_dt = min(fresh_expiry_dt, preserved_expiry_dt) if preserved_expiry_dt else fresh_expiry_dt
    final_expiry_iso = final_expiry_dt.isoformat()

    # Belt-and-suspenders for older DB RPCs: clamp expiry & clear other-show holds
    try:
        existing = (
            supabase.table("seat_locks")
            .select("id, movie_id, show_date, show_time, expires_at")
            .eq("session_id", session_id)
            .execute()
        )
        for row in (existing.data or []):
            if (
                row.get("movie_id") != movie_id
                or str(row.get("show_date")) != str(show_date)
                or row.get("show_time") != show_time
            ):
                if row.get("id") is not None:
                    supabase.table("seat_locks").delete().eq("id", row["id"]).execute()
            elif preserved_expiry_dt and row.get("id") is not None:
                row_dt = _parse_iso_utc(row.get("expires_at"))
                if row_dt is None or row_dt > final_expiry_dt:
                    supabase.table("seat_locks").update({"expires_at": final_expiry_iso}).eq("id", row["id"]).execute()
    except Exception as cleanup_err:
        logger.warning("Other-show lock cleanup warning: %r", cleanup_err)

    return True, [], final_expiry_iso


def verify_active_locks(supabase, movie_id, show_date, show_time, session_id, seats):
    """Verify the current session holds unexpired DB locks for every requested seat."""
    now_iso = datetime.now(timezone.utc).isoformat()
    res = (
        supabase.table("seat_locks")
        .select("seat_code")
        .eq("movie_id", movie_id)
        .eq("show_date", show_date)
        .eq("show_time", show_time)
        .eq("session_id", session_id)
        .gt("expires_at", now_iso)
        .in_("seat_code", list(seats))
        .execute()
    )
    held_codes = {str(r.get("seat_code", "")).strip().upper() for r in (res.data or [])}
    return all(str(s).strip().upper() in held_codes for s in seats)


def confirm_booking_transactional(supabase, booking_payload, seat_rows, session_id):
    """Atomically verify locks, insert booking + seats, and release locks.

    Uses the `confirm_booking_atomic` Postgres RPC when deployed; falls back to
    explicit lock verification + compensating rollback if the RPC is not yet installed.
    Returns ("ok" | "lock_expired").
    """
    seats = [r["seat_code"] for r in seat_rows]
    rpc_params = {
        "p_ticket_id": booking_payload["ticket_id"],
        "p_name": booking_payload["name"],
        "p_email": booking_payload["email"],
        "p_movie_id": booking_payload["movie_id"],
        "p_movie": booking_payload["movie"],
        "p_show_date": booking_payload["show_date"],
        "p_show_time": booking_payload["show_time"],
        "p_session_id": session_id,
        "p_seats": seats,
        "p_ticket_total": booking_payload["ticket_total"],
        "p_food_total": booking_payload["food_total"],
        "p_total_price": booking_payload["total_price"],
        "p_user_id": booking_payload.get("user_id"),
    }
    try:
        try:
            rpc_res = supabase.rpc("confirm_booking_atomic", rpc_params).execute()
        except Exception as arg_err:
            err_lower = str(arg_err).lower()
            if "p_user_id" in err_lower or "pgrst202" in err_lower or "could not find the function" in err_lower:
                # Try legacy 12-arg signature without p_user_id
                legacy_params = {k: v for k, v in rpc_params.items() if k != "p_user_id"}
                rpc_res = supabase.rpc("confirm_booking_atomic", legacy_params).execute()
            else:
                raise

        result_data = rpc_res.data
        if isinstance(result_data, list) and len(result_data) > 0:
            result_data = result_data[0]
        if isinstance(result_data, dict) and result_data.get("status") == "lock_expired":
            return "lock_expired"
        return "ok"
    except Exception as rpc_err:
        err_text = str(rpc_err).lower()
        rpc_missing = any(
            marker in err_text
            for marker in ("pgrst202", "could not find the function", "does not exist", "unknown rpc")
        )
        if not rpc_missing:
            raise
        logger.warning("confirm_booking_atomic RPC not found; using compensating-rollback fallback.")

    if not verify_active_locks(
        supabase,
        booking_payload["movie_id"],
        booking_payload["show_date"],
        booking_payload["show_time"],
        session_id,
        seats,
    ):
        return "lock_expired"

    create_booking_with_seats(supabase, booking_payload, seat_rows)
    release_session_locks(
        supabase,
        booking_payload["movie_id"],
        booking_payload["show_date"],
        booking_payload["show_time"],
        session_id,
    )
    return "ok"


def cancel_booking_atomic(supabase, ticket_id, user_id=None):
    """Atomically cancel a booking and delete its booking_seats so seats are released.

    Returns status string: "ok", "not_found", "forbidden", "already_cancelled",
    or "already_checked_in".
    """
    try:
        rpc_res = supabase.rpc(
            "cancel_booking_atomic",
            {"p_ticket_id": ticket_id, "p_user_id": user_id},
        ).execute()
        result_data = rpc_res.data
        if isinstance(result_data, list) and len(result_data) > 0:
            result_data = result_data[0]
        if isinstance(result_data, dict) and result_data.get("status"):
            return result_data["status"]
    except Exception as rpc_err:
        err_text = str(rpc_err).lower()
        rpc_missing = any(
            marker in err_text
            for marker in ("pgrst202", "could not find the function", "does not exist", "unknown rpc")
        )
        if not rpc_missing:
            raise
        logger.warning("cancel_booking_atomic RPC not found; using conditional update fallback.")

    booking = get_booking_by_ticket_id(supabase, ticket_id)
    if not booking:
        return "not_found"
    if user_id is not None and booking.get("user_id") != user_id:
        return "forbidden"
    if booking.get("cancelled_at") or str(booking.get("status", "")).lower() == "cancelled":
        return "already_cancelled"
    if booking.get("checked_in_at"):
        return "already_checked_in"

    now_iso = datetime.now(timezone.utc).isoformat()
    res = (
        supabase.table("bookings")
        .update({"cancelled_at": now_iso, "status": "cancelled"})
        .eq("ticket_id", ticket_id)
        .is_("cancelled_at", "null")
        .is_("checked_in_at", "null")
        .execute()
    )
    if not res.data:
        return "already_cancelled"

    supabase.table("booking_seats").delete().eq("ticket_id", ticket_id).execute()
    return "ok"


def get_user_by_email(supabase, email):
    normalized = str(email or "").strip().lower()
    if not normalized:
        return None
    res = supabase.table("users").select("*").eq("email", normalized).execute()
    return res.data[0] if res.data else None


def get_user_by_id(supabase, user_id):
    if not user_id:
        return None
    res = supabase.table("users").select("id, name, email, created_at").eq("id", user_id).execute()
    return res.data[0] if res.data else None


def get_all_users(supabase):
    """Fetch registered customer accounts without password hashes."""
    return fetch_all_rows(
        lambda: supabase.table("users")
        .select("id, name, email, created_at")
        .order("created_at", desc=True)
    )


def create_user(supabase, name, email, password_hash):
    payload = {
        "name": str(name).strip()[:120],
        "email": str(email).strip().lower()[:160],
        "password_hash": password_hash,
    }
    res = supabase.table("users").insert(payload).execute()
    return res.data[0] if res.data else None


def get_bookings_for_user(supabase, user_id):
    if not user_id:
        return []
    return fetch_all_rows(
        lambda: supabase.table("bookings")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
    )


def create_booking_with_seats(supabase, booking_payload, seat_rows):
    """Insert booking and booking_seats, rolling back the booking row if seat insert fails."""
    ticket_id = booking_payload["ticket_id"]
    supabase.table("bookings").insert(booking_payload).execute()
    try:
        supabase.table("booking_seats").insert(seat_rows).execute()
    except Exception:
        try:
            supabase.table("bookings").delete().eq("ticket_id", ticket_id).execute()
        except Exception as rollback_err:
            logger.error("CRITICAL rollback warning for orphan booking %s: %r", ticket_id, rollback_err)
        raise


def release_session_locks(supabase, movie_id, show_date, show_time, session_id):
    try:
        (
            supabase.table("seat_locks")
            .delete()
            .eq("movie_id", movie_id)
            .eq("show_date", show_date)
            .eq("show_time", show_time)
            .eq("session_id", session_id)
            .execute()
        )
    except Exception as lock_err:
        logger.warning("Seat lock cleanup warning: %r", lock_err)


def get_booking_by_ticket_id(supabase, ticket_id):
    res = supabase.table("bookings").select("*").eq("ticket_id", ticket_id).execute()
    return res.data[0] if res.data else None


def mark_ticket_checked_in(supabase, ticket_id):
    """Atomically mark a ticket checked in only if not checked in and not cancelled.

    Returns the ISO timestamp if this request performed the check-in, or None if
    another scanner already admitted the ticket or it was cancelled.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    res = (
        supabase.table("bookings")
        .update({"checked_in_at": now_iso})
        .eq("ticket_id", ticket_id)
        .is_("checked_in_at", "null")
        .is_("cancelled_at", "null")
        .execute()
    )
    return now_iso if res.data else None


def get_all_bookings(supabase):
    return fetch_all_rows(
        lambda: supabase.table("bookings").select("*").order("created_at", desc=True)
    )


def get_bookings_for_ist_day(supabase, ist_zone, target_date=None):
    """Fetch ALL bookings created during the given IST calendar day using UTC bounds & pagination."""
    now_ist = datetime.now(ist_zone)
    day_date = target_date or now_ist.date()
    start_ist = datetime(day_date.year, day_date.month, day_date.day, 0, 0, 0, tzinfo=ist_zone)
    end_ist = start_ist + timedelta(days=1)
    start_utc = start_ist.astimezone(timezone.utc).isoformat()
    end_utc = end_ist.astimezone(timezone.utc).isoformat()

    rows = fetch_all_rows(
        lambda: supabase.table("bookings")
        .select("*")
        .gte("created_at", start_utc)
        .lt("created_at", end_utc)
    )
    return day_date.strftime("%Y-%m-%d"), rows


def get_booked_seat_counts_by_date(supabase, show_date):
    counts = {}
    rows = fetch_all_rows(
        lambda: supabase.table("booking_seats")
        .select("movie_id, show_time")
        .eq("show_date", show_date)
    )
    for row in rows:
        m_id = row.get("movie_id")
        s_time = (row.get("show_time") or "").strip().lower()
        key = f"{m_id}_{s_time}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def purge_all_records(supabase):
    """Clear booking_seats, seat_locks, and bookings."""
    supabase.table("booking_seats").delete().neq("id", 0).execute()
    supabase.table("seat_locks").delete().neq("session_id", "0").execute()
    supabase.table("bookings").delete().neq("ticket_id", "0").execute()
