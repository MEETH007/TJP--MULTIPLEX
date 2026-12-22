"""Supabase database operations for TJP Cinema."""

from datetime import datetime, timedelta, timezone


def get_booked_seats(supabase, movie_id, show_date, show_time):
    """Retrieve permanently booked seats. Fails closed on DB errors."""
    try:
        res = (
            supabase.table("booking_seats")
            .select("seat_code")
            .eq("movie_id", movie_id)
            .eq("show_date", show_date)
            .eq("show_time", show_time)
            .execute()
        )
        booked = set()
        for row in (res.data or []):
            code = str(row.get("seat_code", "")).strip().upper()
            if code:
                booked.add(code)
        return booked
    except Exception as e:
        print("CRITICAL get_booked_seats fail-closed error:", repr(e))
        raise RuntimeError("Database connection failure. Halting to prevent double booking.") from e


def get_seat_status_maps(supabase, movie_id, show_date, show_time, current_session_id):
    """Return (booked_set, locked_by_others, locked_by_me)."""
    booked_set = get_booked_seats(supabase, movie_id, show_date, show_time)
    locked_by_others = set()
    locked_by_me = set()

    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        res = (
            supabase.table("seat_locks")
            .select("seat_code, session_id")
            .eq("movie_id", movie_id)
            .eq("show_date", show_date)
            .eq("show_time", show_time)
            .gt("expires_at", now_iso)
            .execute()
        )
        for lock in (res.data or []):
            code = str(lock.get("seat_code", "")).strip().upper()
            if not code or code in booked_set:
                continue
            if lock.get("session_id") == current_session_id:
                locked_by_me.add(code)
            else:
                locked_by_others.add(code)
    except Exception as e:
        print("get_seat_status_maps lock warning:", repr(e))

    return booked_set, locked_by_others, locked_by_me


def lock_seats_atomic(supabase, movie_id, movie_title, show_date, show_time, session_id, seats, ttl_minutes):
    """Call Postgres RPC to atomically lock seats. Returns (ok, conflict_seats)."""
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
        return False, result_data.get("seats", [])

    return True, []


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


def create_booking_with_seats(supabase, booking_payload, seat_rows):
    """Insert booking and booking_seats, rolling back the booking row if seat insert fails."""
    ticket_id = booking_payload["ticket_id"]
    supabase.table("bookings").insert(booking_payload).execute()
    try:
        supabase.table("booking_seats").insert(seat_rows).execute()
    except Exception:
        # Best-effort compensating rollback to avoid orphan booking rows
        try:
            supabase.table("bookings").delete().eq("ticket_id", ticket_id).execute()
        except Exception as rollback_err:
            print("CRITICAL rollback warning for orphan booking", ticket_id, repr(rollback_err))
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
        print("Seat lock cleanup warning:", repr(lock_err))


def get_booking_by_ticket_id(supabase, ticket_id):
    res = supabase.table("bookings").select("*").eq("ticket_id", ticket_id).execute()
    return res.data[0] if res.data else None


def mark_ticket_checked_in(supabase, ticket_id):
    now_iso = datetime.now(timezone.utc).isoformat()
    supabase.table("bookings").update({"checked_in_at": now_iso}).eq("ticket_id", ticket_id).execute()
    return now_iso


def get_all_bookings(supabase):
    res = supabase.table("bookings").select("*").order("created_at", desc=True).execute()
    return res.data or []


def get_bookings_for_ist_day(supabase, ist_zone, target_date=None):
    """Fetch bookings created during the given IST calendar day using proper UTC bounds."""
    now_ist = datetime.now(ist_zone)
    day_date = target_date or now_ist.date()
    start_ist = datetime(day_date.year, day_date.month, day_date.day, 0, 0, 0, tzinfo=ist_zone)
    end_ist = start_ist + timedelta(days=1)

    res = (
        supabase.table("bookings")
        .select("*")
        .gte("created_at", start_ist.astimezone(timezone.utc).isoformat())
        .lt("created_at", end_ist.astimezone(timezone.utc).isoformat())
        .execute()
    )
    return day_date.strftime("%Y-%m-%d"), (res.data or [])


def get_booked_seat_counts_by_date(supabase, show_date):
    counts = {}
    res = (
        supabase.table("booking_seats")
        .select("movie_id, show_time")
        .eq("show_date", show_date)
        .execute()
    )
    for row in (res.data or []):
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
