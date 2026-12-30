"""Automated verification tests for TJP Cinema (in-memory fake Supabase)."""

import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

os.environ["TJP_SKIP_AUTO_CREATE"] = "1"

import pytest

from app import create_app
from data import (
    MOVIES,
    VALID_SEATS,
    evaluate_ticket_window,
    get_all_shows,
    is_show_started,
    parse_show_datetime,
)
from extensions import limiter
from services.ai_service import build_concierge_reply, sanitize_ai_reply
from services.email_service import send_daily_revenue_report
from services.security import (
    get_ticket_signature,
    parse_and_verify_ticket_input,
    sign_ticket_id,
)
from services.supabase_service import (
    get_all_bookings,
    get_booked_seat_counts_by_date,
    get_bookings_for_ist_day,
    mark_ticket_checked_in,
)

IST = ZoneInfo("Asia/Kolkata")


class _FakeResult:
    def __init__(self, data):
        self.data = data


class _FakeQuery:
    def __init__(self, db, table_name):
        self.db = db
        self.table_name = table_name
        self.action = "select"
        self.payload = None
        self.filters = []
        self.order_key = None
        self.order_desc = False
        self.range_bounds = None

    def select(self, *_args, **_kwargs):
        self.action = "select"
        return self

    def insert(self, payload):
        self.action = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.action = "update"
        self.payload = payload
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, col, val):
        self.filters.append(("eq", col, val))
        return self

    def neq(self, col, val):
        self.filters.append(("neq", col, val))
        return self

    def gt(self, col, val):
        self.filters.append(("gt", col, val))
        return self

    def gte(self, col, val):
        self.filters.append(("gte", col, val))
        return self

    def lt(self, col, val):
        self.filters.append(("lt", col, val))
        return self

    def is_(self, col, val):
        self.filters.append(("is", col, val))
        return self

    def in_(self, col, vals):
        self.filters.append(("in", col, set(vals)))
        return self

    def order(self, col, desc=False):
        self.order_key = col
        self.order_desc = desc
        return self

    def range(self, start, end):
        self.range_bounds = (start, end)
        return self

    def _matches(self, row):
        for op, col, val in self.filters:
            rv = row.get(col)
            if op == "eq" and rv != val:
                return False
            if op == "neq" and rv == val:
                return False
            if op == "gt" and not (rv is not None and str(rv) > str(val)):
                return False
            if op == "gte" and not (rv is not None and str(rv) >= str(val)):
                return False
            if op == "lt" and not (rv is not None and str(rv) < str(val)):
                return False
            if op == "is":
                if str(val).lower() == "null" and rv is not None:
                    return False
            if op == "in" and rv not in val:
                return False
        return True

    def execute(self):
        rows = self.db.tables.setdefault(self.table_name, [])
        if self.action == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self.order_key:
                matched.sort(key=lambda r: str(r.get(self.order_key, "")), reverse=self.order_desc)
            if self.range_bounds is not None:
                start, end = self.range_bounds
                # Enforce Supabase-like max 1000 rows per page
                effective_end = min(end, start + 999)
                matched = matched[start : effective_end + 1]
            else:
                matched = matched[:1000]
            return _FakeResult(matched)

        if self.action == "insert":
            if self.table_name == "booking_seats" and self.db.fail_booking_seats_insert:
                raise RuntimeError("duplicate key value violates unique constraint")
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            for item in items:
                record = dict(item)
                if self.table_name == "booking_seats":
                    self.db._seat_id += 1
                    record.setdefault("id", self.db._seat_id)
                elif self.table_name == "seat_locks":
                    self.db._lock_id += 1
                    record.setdefault("id", self.db._lock_id)
                elif self.table_name == "users":
                    self.db._user_id += 1
                    record.setdefault("id", f"00000000-0000-0000-0000-{self.db._user_id:012d}")
                    record.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                rows.append(record)
            return _FakeResult([dict(r) for r in rows[-len(items):]])

        if self.action == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self.payload)
                    updated.append(dict(r))
            return _FakeResult(updated)

        if self.action == "delete":
            kept = []
            removed = []
            for r in rows:
                if self._matches(r):
                    removed.append(r)
                else:
                    kept.append(r)
            self.db.tables[self.table_name] = kept
            return _FakeResult(removed)

        raise AssertionError(f"Unsupported action: {self.action}")


class _FakeRpc:
    def __init__(self, db, name, params):
        self.db = db
        self.name = name
        self.params = params

    def execute(self):
        now = datetime.now(timezone.utc)
        if self.name == "lock_seats_atomic":
            movie_id = self.params["p_movie_id"]
            show_date = self.params["p_show_date"]
            show_time = self.params["p_show_time"]
            session_id = self.params["p_session_id"]
            seats = self.params["p_seats"]
            ttl = self.params["p_ttl_minutes"]

            self.db.tables["seat_locks"] = [
                l for l in self.db.tables["seat_locks"] if l["expires_at"] > now.isoformat()
            ]
            booked = {
                r["seat_code"] for r in self.db.tables["booking_seats"]
                if r["movie_id"] == movie_id and r["show_date"] == show_date and r["show_time"] == show_time
            }
            other_locks = {
                l["seat_code"] for l in self.db.tables["seat_locks"]
                if l["movie_id"] == movie_id and l["show_date"] == show_date
                and l["show_time"] == show_time and l["session_id"] != session_id
            }
            conflicts = sorted([s for s in seats if s in booked or s in other_locks])
            if conflicts:
                return _FakeResult({"status": "conflict", "seats": conflicts})

            # Preserve existing unexpired hold timer for this session
            existing_expiries = [
                l["expires_at"] for l in self.db.tables["seat_locks"]
                if l["session_id"] == session_id and l["expires_at"] > now.isoformat()
            ]

            # Release ALL prior locks for this session across ALL shows
            if self.db.rpc_releases_all_shows:
                self.db.tables["seat_locks"] = [
                    l for l in self.db.tables["seat_locks"] if l["session_id"] != session_id
                ]
            else:
                self.db.tables["seat_locks"] = [
                    l for l in self.db.tables["seat_locks"]
                    if not (
                        l["movie_id"] == movie_id and l["show_date"] == show_date
                        and l["show_time"] == show_time and l["session_id"] == session_id
                    )
                ]
            fresh_expiry = (now + timedelta(minutes=ttl)).isoformat()
            expires_at = min([fresh_expiry, *existing_expiries]) if existing_expiries else fresh_expiry
            for s in seats:
                self.db._lock_id += 1
                self.db.tables["seat_locks"].append({
                    "id": self.db._lock_id,
                    "movie_id": movie_id,
                    "movie_title": self.params["p_movie_title"],
                    "show_date": show_date,
                    "show_time": show_time,
                    "seat_code": s,
                    "session_id": session_id,
                    "expires_at": expires_at,
                })
            return _FakeResult({"status": "ok", "seats": seats, "expires_at": expires_at})

        if self.name == "confirm_booking_atomic":
            if not self.db.has_confirm_rpc:
                raise RuntimeError("PGRST202: Could not find the function confirm_booking_atomic")
            movie_id = self.params["p_movie_id"]
            show_date = self.params["p_show_date"]
            show_time = self.params["p_show_time"]
            session_id = self.params["p_session_id"]
            seats = self.params["p_seats"]
            held = {
                l["seat_code"] for l in self.db.tables["seat_locks"]
                if l["movie_id"] == movie_id and l["show_date"] == show_date
                and l["show_time"] == show_time and l["session_id"] == session_id
                and l["expires_at"] > now.isoformat()
            }
            if not all(s in held for s in seats):
                return _FakeResult({"status": "lock_expired"})
            if self.db.fail_booking_seats_insert:
                raise RuntimeError("duplicate key value violates unique constraint")
            self.db.tables["bookings"].append({
                "ticket_id": self.params["p_ticket_id"],
                "name": self.params["p_name"],
                "email": self.params["p_email"],
                "movie_id": movie_id,
                "movie": self.params["p_movie"],
                "show_date": show_date,
                "show_time": show_time,
                "seats": ",".join(seats),
                "ticket_total": self.params["p_ticket_total"],
                "food_total": self.params["p_food_total"],
                "total_price": self.params["p_total_price"],
                "created_at": now.isoformat(),
                "user_id": self.params.get("p_user_id"),
                "cancelled_at": None,
                "status": "confirmed",
            })
            for s in seats:
                self.db._seat_id += 1
                self.db.tables["booking_seats"].append({
                    "id": self.db._seat_id,
                    "ticket_id": self.params["p_ticket_id"],
                    "movie_id": movie_id,
                    "show_date": show_date,
                    "show_time": show_time,
                    "seat_code": s,
                })
            self.db.tables["seat_locks"] = [
                l for l in self.db.tables["seat_locks"]
                if not (
                    l["movie_id"] == movie_id and l["show_date"] == show_date
                    and l["show_time"] == show_time and l["session_id"] == session_id
                )
            ]
            return _FakeResult({"status": "ok", "ticket_id": self.params["p_ticket_id"]})

        if self.name == "cancel_booking_atomic":
            ticket_id = self.params["p_ticket_id"]
            user_id = self.params.get("p_user_id")
            booking = next((b for b in self.db.tables["bookings"] if b["ticket_id"] == ticket_id), None)
            if not booking:
                return _FakeResult({"status": "not_found"})
            if user_id is not None and booking.get("user_id") != user_id:
                return _FakeResult({"status": "forbidden"})
            if booking.get("cancelled_at") or booking.get("status") == "cancelled":
                return _FakeResult({"status": "already_cancelled"})
            if booking.get("checked_in_at"):
                return _FakeResult({"status": "already_checked_in"})
            booking["cancelled_at"] = now.isoformat()
            booking["status"] = "cancelled"
            self.db.tables["booking_seats"] = [
                s for s in self.db.tables["booking_seats"] if s["ticket_id"] != ticket_id
            ]
            return _FakeResult({"status": "ok", "ticket_id": ticket_id, "cancelled_at": booking["cancelled_at"]})

        raise RuntimeError(f"Unknown RPC {self.name}")


class FakeSupabase:
    def __init__(self):
        self.tables = {"bookings": [], "booking_seats": [], "seat_locks": [], "users": []}
        self.fail_booking_seats_insert = False
        self.has_confirm_rpc = True
        self.rpc_releases_all_shows = True
        self._seat_id = 0
        self._lock_id = 0
        self._user_id = 0

    def table(self, name):
        return _FakeQuery(self, name)

    def rpc(self, name, params):
        return _FakeRpc(self, name, params)


@pytest.fixture
def env():
    db = FakeSupabase()
    app = create_app(
        test_config={
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-for-tjp-cinema-tests-only",
            "SUPABASE_URL": "https://fake.supabase.co",
            "SUPABASE_KEY": "fake-key",
            "BOOKINGS_PASSWORD": "ledger-pass",
            "ADMIN_RESET_PASSWORD": "wipe-pass",
            "SESSION_COOKIE_SECURE": False,
            "BREVO_API_KEY": "",
            "BREVO_SENDER_EMAIL": "",
            "ASYNC_EMAIL": False,
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
            "RATELIMIT_LOGIN": "5 per minute",
            "RATELIMIT_LOCK_SEATS": "15 per minute",
            "RATELIMIT_AI": "15 per minute",
        },
        supabase_client=db,
        gemini_client=None,
    )
    limiter.reset()
    return app, db, app.test_client()


def _tomorrow_iso():
    return (datetime.now(IST).date() + timedelta(days=1)).isoformat()


def _extract_csrf(html_bytes):
    m = re.search(rb'name="csrf-token" content="([^"]+)"', html_bytes)
    assert m, "CSRF meta tag not found in page"
    return m.group(1).decode("utf-8")


def _extract_checkout_token(html_bytes):
    m = re.search(rb'name="checkout_token" value="([^"]+)"', html_bytes)
    assert m, "checkout_token hidden input not found"
    return m.group(1).decode("utf-8")


def _sign_in(client, user_id="test-user", name="Test Guest", email="guest@example.com"):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_name"] = name
        sess["user_email"] = email


def test_seat_map_includes_row_i_and_total_442():
    assert len(VALID_SEATS) == 442
    assert "I1" in VALID_SEATS
    assert "I15" in VALID_SEATS
    assert "I31" in VALID_SEATS
    assert "I32" not in VALID_SEATS


def test_no_overlapping_shows_on_same_screen():
    today = datetime.now(IST).date().isoformat()
    by_screen = {}
    for show in get_all_shows(MOVIES):
        dt = parse_show_datetime(today, show["time"], IST)
        assert dt is not None
        by_screen.setdefault(show["screen"], []).append((dt, show["movie"], show["time"]))

    for screen, slots in by_screen.items():
        slots.sort(key=lambda x: x[0])
        for i in range(1, len(slots)):
            gap_mins = (slots[i][0] - slots[i - 1][0]).total_seconds() / 60
            assert gap_mins >= 180, f"Overlap on {screen}: {slots[i-1]} vs {slots[i]} ({gap_mins}m)"


def test_posters_no_wrong_images_and_svgs_exist():
    spider = next(m for m in MOVIES if "Spider-Man" in m["title"])
    dune = next(m for m in MOVIES if "Dune" in m["title"])
    assert "No_Way_Home" not in spider["poster_url"]
    assert "Dune_Part_Two" not in dune["poster_url"]
    assert "spiderman_brand_new_day" in spider["poster_url"]
    assert "dune_part_three" in dune["poster_url"]


def test_supabase_schema_enables_rls_and_locks_down_rpcs():
    root = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(root, "supabase_schema.sql"), encoding="utf-8") as f:
        sql = f.read().lower()
    for table in ("movies", "showtimes", "users", "bookings", "booking_seats", "seat_locks"):
        assert f"alter table public.{table} enable row level security;" in sql
        assert f"revoke all on table public.{table} from anon, authenticated;" in sql
    assert "confirm_booking_atomic" in sql
    assert "cancel_booking_atomic" in sql
    assert "from public, anon, authenticated;" in sql
    assert "to service_role;" in sql


def test_healthz_and_all_pages_render_with_prebook_dates(env):
    _, _, client = env
    assert client.get("/healthz").get_json() == {"status": "ok"}

    tomorrow = _tomorrow_iso()
    home = client.get(f"/?date={tomorrow}")
    assert home.status_code == 200
    assert b"Odyssey (IMAX)" in home.data
    assert b"Demo mode" in home.data

    _sign_in(client)
    seats = client.get(f"/select-seats?movie_id=0&time=09:30%20AM&date={tomorrow}")
    assert seats.status_code == 200
    assert b'data-seat="I10"' in seats.data
    assert b"(stage.offsetWidth - viewport.clientWidth) / 2" in seats.data
    assert tomorrow.encode("utf-8") in seats.data

    admin = client.get("/bookings")
    assert admin.status_code == 200
    assert b"Ledger Locked" in admin.data


def test_past_shows_rejected_across_booking_flow(env):
    _, db, client = env
    _sign_in(client)
    csrf = _extract_csrf(client.get("/").data)

    # Yesterday date rejected on /select-seats and /api/lock-seats
    yesterday = (datetime.now(IST).date() - timedelta(days=1)).isoformat()
    r_select = client.get(f"/select-seats/0?date={yesterday}", follow_redirects=False)
    assert r_select.status_code == 302

    r_lock = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": yesterday, "seats": ["A1"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_lock.status_code == 400

    # Even if a hold was created right before showtime started, /confirm-booking rejects it
    assert is_show_started(yesterday, "09:30 AM", IST) is True
    with client.session_transaction() as sess:
        sess["active_hold"] = {
            "show_id": 0,
            "movie_id": 0,
            "movie": "Odyssey (IMAX)",
            "show_date": yesterday,
            "show_time": "09:30 AM",
            "seats": ["A1"],
            "price_per_seat": 650.0,
            "ticket_total": 650.0,
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            "checkout_token": "tok-past",
        }
    r_confirm = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "name": "Late Guest", "email": "late@example.com", "checkout_token": "tok-past"},
        follow_redirects=True,
    )
    assert b"already started" in r_confirm.data
    assert db.tables["bookings"] == []


def test_single_visitor_lock_releases_previous_show_holds(env):
    _, db, client = env
    _sign_in(client)
    csrf = _extract_csrf(client.get("/").data)
    tomorrow = _tomorrow_iso()

    # Even if DB still runs older RPC that only releases same-show locks, app cleans other shows
    db.rpc_releases_all_shows = False

    r1 = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["A1", "A2"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r1.status_code == 200
    assert len(db.tables["seat_locks"]) == 2

    r2 = client.post(
        "/api/lock-seats",
        json={"show_id": 2, "show_date": tomorrow, "seats": ["B5"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200
    assert len(db.tables["seat_locks"]) == 1
    assert db.tables["seat_locks"][0]["seat_code"] == "B5"
    assert db.tables["seat_locks"][0]["movie_id"] == 1


def test_csrf_protection_enforced(env):
    _, _, client = env
    resp = client.post("/api/lock-seats", json={"show_id": 0, "seats": ["I10"]})
    assert resp.status_code == 403


def test_lock_seats_validation_returns_400_and_row_i_succeeds(env):
    _, db, client = env
    _sign_in(client)
    csrf = _extract_csrf(client.get("/").data)
    tomorrow = _tomorrow_iso()

    bad = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": []},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code == 400

    bad_show = client.post(
        "/api/lock-seats",
        json={"show_id": True, "show_date": tomorrow, "seats": ["I10"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_show.status_code == 400

    ok = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": [" i10 ", "I11", "i10"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    assert ok.get_json()["seats"] == ["I10", "I11"]
    assert len(db.tables["seat_locks"]) == 2


def test_seat_lock_conflict_returns_409(env):
    app, _, client1 = env
    client2 = app.test_client()
    _sign_in(client1, user_id="u1", email="u1@example.com")
    _sign_in(client2, user_id="u2", email="u2@example.com")
    tomorrow = _tomorrow_iso()

    csrf1 = _extract_csrf(client1.get("/").data)
    csrf2 = _extract_csrf(client2.get("/").data)

    assert client1.post(
        "/api/lock-seats", json={"show_id": 0, "show_date": tomorrow, "seats": ["A1", "A2"]}, headers={"X-CSRF-Token": csrf1}
    ).status_code == 200
    r2 = client2.post(
        "/api/lock-seats", json={"show_id": 0, "show_date": tomorrow, "seats": ["A2", "A3"]}, headers={"X-CSRF-Token": csrf2}
    )
    assert r2.status_code == 409
    assert "A2" in r2.get_json()["message"]


def test_full_checkout_idempotent_double_click_demo_labels_and_receipt_ownership(env):
    app, db, client = env
    stranger = app.test_client()
    tomorrow = _tomorrow_iso()
    _sign_in(client, user_id="meeth-1", name="Meeth", email="meeth@example.com")
    csrf = _extract_csrf(client.get(f"/select-seats/0?date={tomorrow}").data)

    # Select I5 (Front Classic Rs. 450) + F5 (Mid Elite Rs. 650) = Rs. 1,100 on IMAX
    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["I5", "F5"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200

    food_page = client.post(
        "/food-and-snacks",
        data={"csrf_token": csrf, "show_id": "0", "seats": "A1"},
        follow_redirects=False,
    )
    assert food_page.status_code == 200
    assert b"I5, F5" in food_page.data
    assert b"No Real Payment" in food_page.data
    checkout_token = _extract_checkout_token(food_page.data)

    confirm_data = {
        "csrf_token": csrf,
        "checkout_token": checkout_token,
        "name": "Meeth",
        "email": "meeth@example.com",
        "qty_butter_popcorn": "2",
        "food_total": "1",
    }
    confirm1 = client.post("/confirm-booking", data=confirm_data, follow_redirects=True)
    assert confirm1.status_code == 200
    assert len(db.tables["bookings"]) == 1
    booking = db.tables["bookings"][0]
    assert booking["ticket_total"] == 1100.0
    assert booking["food_total"] == 420.0
    assert booking["total_price"] == 1520.0
    assert booking["seats"] == "I5,F5"
    assert db.tables["seat_locks"] == []
    assert b"Classic Butter Popcorn" in confirm1.data
    assert b"No payment charged" in confirm1.data or b"No real payment charged" in confirm1.data

    # Idempotent double-click returns the SAME ticket receipt with zero errors or duplicate rows
    confirm2 = client.post("/confirm-booking", data=confirm_data, follow_redirects=True)
    assert confirm2.status_code == 200
    assert len(db.tables["bookings"]) == 1
    assert booking["ticket_id"].encode("utf-8") in confirm2.data

    # Stranger WITHOUT sig gets 403
    assert stranger.get(f"/ticket/{booking['ticket_id']}").status_code == 403

    # Stranger WITH valid HMAC sig can view the pass
    sig = get_ticket_signature(booking["ticket_id"], app.config["SECRET_KEY"])
    assert stranger.get(f"/ticket/{booking['ticket_id']}?sig={sig}").status_code == 200


def test_checkout_fallback_rolls_back_orphan_booking_when_rpc_absent(env):
    _, db, client = env
    _sign_in(client)
    tomorrow = _tomorrow_iso()
    db.has_confirm_rpc = False
    csrf = _extract_csrf(client.get("/").data)

    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["B1"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200

    db.fail_booking_seats_insert = True
    resp = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "name": "Test Guest", "email": "test@example.com"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"already booked" in resp.data
    assert db.tables["bookings"] == []


def test_gate_scanner_checks_dates_atomic_checkin_and_signature(env):
    app, db, client = env
    now_ist = datetime.now(IST)
    today_iso = now_ist.date().isoformat()
    # Pick current IST time so the ticket is strictly inside the [show-60m, show+3h] gate window
    future_time = now_ist.strftime("%I:%M %p")

    tid_valid = "TJP-1234ABCD"
    tid_old = "TJP-20200001"
    tid_future = "TJP-20990001"
    db.tables["bookings"].extend([
        {
            "ticket_id": tid_valid, "name": "Meeth", "email": "m@example.com",
            "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": today_iso,
            "show_time": future_time, "seats": "I10", "total_price": 650.0,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        {
            "ticket_id": tid_old, "name": "Old Guest", "email": "o@example.com",
            "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": "2020-01-01",
            "show_time": "10:00 AM", "seats": "A1", "total_price": 650.0,
            "created_at": "2020-01-01T04:00:00+00:00",
        },
        {
            "ticket_id": tid_future, "name": "Future Guest", "email": "f@example.com",
            "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": _tomorrow_iso(),
            "show_time": "10:00 AM", "seats": "A2", "total_price": 650.0,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    ])

    csrf = _extract_csrf(client.get("/bookings").data)
    authed_page = client.post(
        "/bookings",
        data={"csrf_token": csrf, "action": "authenticate", "admin_pass": "ledger-pass"},
        follow_redirects=True,
    )
    csrf = _extract_csrf(authed_page.data)

    # Old 2020 ticket rejected as EXPIRED
    r_old = client.post("/scan", data={"csrf_token": csrf, "ticket_id": tid_old})
    assert b"Ticket Expired" in r_old.data
    assert b"Pass Verified" not in r_old.data

    # Tomorrow ticket rejected as WRONG_DATE
    r_fut = client.post("/scan", data={"csrf_token": csrf, "ticket_id": tid_future})
    assert b"Wrong Screening Date" in r_fut.data

    # Today's valid signed QR admitted
    signed = sign_ticket_id(tid_valid, app.config["SECRET_KEY"])
    r1 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": signed})
    assert b"Pass Verified" in r1.data
    assert b"QR Signature Verified" in r1.data

    # Atomic conditional update returns None on second concurrent scanner
    assert mark_ticket_checked_in(db, tid_valid) is None

    # Second scan shows ALREADY_USED
    r2 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": tid_valid})
    assert b"Already Checked In" in r2.data
    assert b"Pass Verified" not in r2.data

    # Tampered signature rejected
    r3 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": f"{tid_valid}.0000000000000000"})
    assert b"Invalid / Tampered QR Signature" in r3.data


def test_evaluate_ticket_window_grace_period():
    now_ist = datetime(2026, 12, 22, 17, 49, tzinfo=IST)
    assert evaluate_ticket_window("2020-01-01", "10:00 AM", IST, now_ist=now_ist)[0] == "EXPIRED"
    assert evaluate_ticket_window("2026-12-22", "10:00 AM", IST, grace_hours=3, now_ist=now_ist)[0] == "EXPIRED"
    assert evaluate_ticket_window("2026-12-22", "04:00 PM", IST, grace_hours=3, now_ist=now_ist)[0] == "OK"
    assert evaluate_ticket_window("2026-12-23", "10:00 AM", IST, grace_hours=3, now_ist=now_ist)[0] == "WRONG_DATE"


def test_admin_login_rate_limited(env):
    _, _, client = env
    csrf = _extract_csrf(client.get("/bookings").data)
    statuses = []
    for _ in range(7):
        resp = client.post(
            "/bookings",
            data={"csrf_token": csrf, "action": "authenticate", "admin_pass": "wrong"},
        )
        statuses.append(resp.status_code)
    assert 429 in statuses


def test_pagination_fetches_more_than_1000_rows(env):
    app, db, _ = env
    now_utc = datetime.now(timezone.utc).isoformat()
    today_iso = datetime.now(IST).date().isoformat()
    for i in range(1250):
        db.tables["bookings"].append({
            "ticket_id": f"TJP-{i:08X}",
            "seats": "A1",
            "total_price": 100.0,
            "food_total": 0.0,
            "created_at": now_utc,
        })
        db.tables["booking_seats"].append({
            "id": i + 1,
            "ticket_id": f"TJP-{i:08X}",
            "movie_id": 0,
            "show_date": today_iso,
            "show_time": "04:00 PM",
            "seat_code": f"S{i}",
        })

    assert len(get_all_bookings(db)) == 1250
    _, day_rows = get_bookings_for_ist_day(db, IST)
    assert len(day_rows) == 1250
    counts = get_booked_seat_counts_by_date(db, today_iso)
    assert counts["0_04:00 pm"] == 1250


def test_chatbot_fallback_matches_whole_words_only(env):
    app, db, _ = env
    reply = build_concierge_reply(
        "which movie is this?",
        gemini_client=None,
        candidate_models=[],
        supabase=db,
        ist_zone=IST,
        total_seats_per_show=442,
    )
    assert "Welcome to TJP Cinema! I am Lumière" not in reply

    greet = build_concierge_reply(
        "Hi Lumière!",
        gemini_client=None,
        candidate_models=[],
        supabase=db,
        ist_zone=IST,
        total_seats_per_show=442,
    )
    assert "Welcome to TJP Cinema!" in greet


def test_daily_report_uses_ist_to_utc_bounds(env):
    app, db, _ = env
    now_ist = datetime.now(IST)
    start_ist = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 15, 0, tzinfo=IST)
    yesterday_ist = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=IST) - timedelta(minutes=10)

    db.tables["bookings"].extend([
        {"ticket_id": "TJP-00000001", "seats": "A1,A2", "total_price": 500, "food_total": 100,
         "created_at": start_ist.astimezone(timezone.utc).isoformat()},
        {"ticket_id": "TJP-00000002", "seats": "B1", "total_price": 300, "food_total": 0,
         "created_at": yesterday_ist.astimezone(timezone.utc).isoformat()},
    ])
    summary = send_daily_revenue_report(app.config, db)
    assert summary["total_tickets"] == 1
    assert summary["total_seats"] == 2
    assert summary["total_revenue"] == 500.0
    assert summary["total_food"] == 100.0


def test_qr_token_verification_helper():
    secret = "abc-secret"
    tid = "TJP-DEADBEEF"
    token = sign_ticket_id(tid, secret)
    assert parse_and_verify_ticket_input(token, secret) == (tid, "SIGNED_VALID")
    assert parse_and_verify_ticket_input(token, "wrong-secret") == (tid, "SIGNED_INVALID")
    assert parse_and_verify_ticket_input(tid, secret) == (tid, "MANUAL")
    assert parse_and_verify_ticket_input("not-a-ticket", secret) == (None, "INVALID_FORMAT")


def test_ai_reply_sanitization_blocks_xss_and_allows_booking_token():
    raw = 'Try <script>alert(1)</script><img src=x onerror=alert(2)> [BOOK:0:07:30 PM]\nEnjoy!'
    out = sanitize_ai_reply(raw)
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<img" not in out
    assert '<a href="/select-seats?movie_id=0&amp;time=07%3A30%20PM" class="concierge-link">Book 07:30 PM &rarr;</a>' in out
    assert "<br>" in out


def test_user_account_register_login_book_and_cancel_releases_seats(env):
    app, db, client = env
    other = app.test_client()
    tomorrow = _tomorrow_iso()

    # Unauthenticated /my-bookings redirects to login
    assert client.get("/my-bookings", follow_redirects=False).status_code == 302

    csrf = _extract_csrf(client.get("/register").data)
    # Weak password rejected
    weak = client.post(
        "/register",
        data={"csrf_token": csrf, "name": "Alice", "email": "alice@example.com", "password": "short", "confirm_password": "short"},
    )
    assert weak.status_code == 400

    # Valid registration succeeds and logs user in
    reg = client.post(
        "/register",
        data={"csrf_token": csrf, "name": "Alice", "email": "ALICE@example.com", "password": "Password123!", "confirm_password": "Password123!"},
        follow_redirects=True,
    )
    assert reg.status_code == 200
    assert b"My Bookings" in reg.data
    assert len(db.tables["users"]) == 1
    assert db.tables["users"][0]["email"] == "alice@example.com"
    assert db.tables["users"][0]["password_hash"] != "Password123!"

    # Rotate CSRF after auth
    csrf = _extract_csrf(client.get("/").data)

    # Book seats linked to Alice's account
    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["I8", "I9"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200
    food = client.post("/food-and-snacks", data={"csrf_token": csrf, "show_id": "0"})
    assert b'value="Alice"' in food.data
    assert b'value="alice@example.com"' in food.data

    checkout_token = _extract_checkout_token(food.data)
    confirm = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "checkout_token": checkout_token, "name": "Alice", "email": "alice@example.com"},
        follow_redirects=True,
    )
    assert confirm.status_code == 200
    booking = db.tables["bookings"][0]
    assert booking["user_id"] == db.tables["users"][0]["id"]
    assert len(db.tables["booking_seats"]) == 2

    # Another user registers and CANNOT view or cancel Alice's booking
    csrf_other = _extract_csrf(other.get("/register").data)
    other.post(
        "/register",
        data={"csrf_token": csrf_other, "name": "Bob", "email": "bob@example.com", "password": "Password123!", "confirm_password": "Password123!"},
        follow_redirects=True,
    )
    csrf_other = _extract_csrf(other.get("/my-bookings").data)
    assert other.get(f"/ticket/{booking['ticket_id']}").status_code == 403
    assert other.post(f"/bookings/{booking['ticket_id']}/cancel", data={"csrf_token": csrf_other}).status_code == 403

    # Bob cannot lock Alice's booked seats yet
    assert other.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["I8"]},
        headers={"X-CSRF-Token": csrf_other},
    ).status_code == 409

    # Alice cancels her booking -> seats are immediately released!
    cancel = client.post(
        f"/bookings/{booking['ticket_id']}/cancel",
        data={"csrf_token": csrf, "next": "/my-bookings"},
        follow_redirects=True,
    )
    assert cancel.status_code == 200
    assert b"has been cancelled" in cancel.data
    assert db.tables["bookings"][0]["status"] == "cancelled"
    assert db.tables["booking_seats"] == []

    # Cancelled receipt hides QR code
    receipt = client.get(f"/ticket/{booking['ticket_id']}")
    assert receipt.status_code == 200
    assert b"QR Pass Revoked" in receipt.data
    assert b"quickchart.io/qr" not in receipt.data

    # Bob CAN now lock the released seat I8!
    assert other.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["I8"]},
        headers={"X-CSRF-Token": csrf_other},
    ).status_code == 200

    # Logout and login again works cleanly
    client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)
    csrf_login = _extract_csrf(client.get("/login").data)
    bad_login = client.post(
        "/login",
        data={"csrf_token": csrf_login, "email": "alice@example.com", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401
    good_login = client.post(
        "/login",
        data={"csrf_token": csrf_login, "email": "alice@example.com", "password": "Password123!"},
        follow_redirects=True,
    )
    assert good_login.status_code == 200
    assert b"My Bookings" in good_login.data


def test_cancellation_cutoff_gate_rejection_and_report_excludes_cancelled(env):
    app, db, client = env
    from data import can_cancel_booking

    now_ist = datetime(2026, 12, 23, 15, 30, tzinfo=IST)
    soon_booking = {
        "ticket_id": "TJP-SOON0001", "show_date": "2026-12-23", "show_time": "04:00 PM",
        "status": "confirmed", "cancelled_at": None, "checked_in_at": None,
    }
    ok, reason = can_cancel_booking(soon_booking, IST, cutoff_minutes=60, now_ist=now_ist)
    assert ok is False
    assert "60 minutes" in reason

    # Admin can override cutoff for un-checked-in booking
    assert can_cancel_booking(soon_booking, IST, cutoff_minutes=60, is_admin=True, now_ist=now_ist)[0] is True

    # Checked-in booking cannot be cancelled even by admin
    checked_booking = {**soon_booking, "checked_in_at": datetime.now(timezone.utc).isoformat()}
    assert can_cancel_booking(checked_booking, IST, is_admin=True, now_ist=now_ist)[0] is False

    # Gate rejects cancelled ticket & daily revenue report excludes it
    today_utc = datetime.now(timezone.utc).isoformat()
    today_iso = datetime.now(IST).date().isoformat()
    db.tables["bookings"].extend([
        {
            "ticket_id": "TJP-CA000001", "name": "Cancel Guest", "email": "c@example.com",
            "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": today_iso,
            "show_time": "11:45 PM", "seats": "A1", "total_price": 650.0,
            "food_total": 0.0, "created_at": today_utc,
            "cancelled_at": today_utc, "status": "cancelled",
        },
        {
            "ticket_id": "TJP-AC000001", "name": "Active Guest", "email": "a@example.com",
            "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": today_iso,
            "show_time": "11:45 PM", "seats": "A2", "total_price": 500.0,
            "food_total": 100.0, "created_at": today_utc,
            "cancelled_at": None, "status": "confirmed",
        },
    ])

    summary = send_daily_revenue_report(app.config, db)
    assert summary["total_tickets"] == 1
    assert summary["cancelled_tickets"] == 1
    assert summary["total_revenue"] == 500.0
    assert summary["total_food"] == 100.0

    # Gate scanner blocks cancelled ticket
    csrf = _extract_csrf(client.get("/bookings").data)
    authed_page = client.post(
        "/bookings",
        data={"csrf_token": csrf, "action": "authenticate", "admin_pass": "ledger-pass"},
        follow_redirects=True,
    )
    csrf = _extract_csrf(authed_page.data)
    scan = client.post("/scan", data={"csrf_token": csrf, "ticket_id": "TJP-CA000001"})
    assert b"Booking Cancelled" in scan.data
    assert b"Pass Verified" not in scan.data
    assert mark_ticket_checked_in(db, "TJP-CA000001") is None

    # Admin can cancel active booking from ledger
    admin_cancel = client.post(
        "/bookings/TJP-AC000001/cancel",
        data={"csrf_token": csrf, "next": "/bookings"},
        follow_redirects=True,
    )
    assert admin_cancel.status_code == 200
    assert b"has been cancelled" in admin_cancel.data
    assert next(b for b in db.tables["bookings"] if b["ticket_id"] == "TJP-AC000001")["status"] == "cancelled"


def test_gemini_model_filter_excludes_deprecated_and_image_models():
    from services.ai_service import DEFAULT_CANDIDATE_MODELS, _is_valid_chat_model

    assert "gemini-3.5-flash-lite" in DEFAULT_CANDIDATE_MODELS
    assert "gemini-3.8-flash" in DEFAULT_CANDIDATE_MODELS
    assert "gemini-flash-latest" not in DEFAULT_CANDIDATE_MODELS
    assert not any(m.startswith(("gemini-2.0", "gemini-2.5")) for m in DEFAULT_CANDIDATE_MODELS)

    assert _is_valid_chat_model("gemini-3.8-flash") is True
    assert _is_valid_chat_model("models/gemini-3.5-flash-lite") is True
    assert _is_valid_chat_model("gemini-2.5-flash") is False
    assert _is_valid_chat_model("gemini-2.5-pro") is False
    assert _is_valid_chat_model("gemini-2.0-flash") is False
    assert _is_valid_chat_model("gemini-2.5-flash-image") is False
    assert _is_valid_chat_model("gemini-3.5-flash-image-preview") is False
    assert _is_valid_chat_model("gemini-3.5-flash-tts") is False


def test_started_shows_hidden_not_struck_out_on_home(env):
    _, _, client = env
    home = client.get("/")
    assert home.status_code == 200
    assert b"slot-btn started" not in home.data
    assert b'aria-disabled="true"' not in home.data


def test_admin_hidden_from_public_nav_and_unlockable_via_lumiere(env):
    _, _, client = env
    home_html = client.get("/").data
    # Public navbar hides Admin and Gate Scanner links
    assert b'href="/bookings"' not in home_html
    assert b'href="/scan"' not in home_html

    csrf = _extract_csrf(home_html)

    # Asking Lumière for admin returns inline password prompt (never calls Gemini)
    prompt_res = client.post(
        "/api/ai-concierge",
        json={"message": "open admin panel"},
        headers={"X-CSRF-Token": csrf},
    )
    assert prompt_res.status_code == 200
    prompt_data = prompt_res.get_json()
    assert prompt_data["action"] == "prompt_admin_password"

    # Wrong passcode returns 401
    bad = client.post(
        "/api/admin-unlock",
        json={"passcode": "wrong-pass"},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code == 401

    # Right passcode unlocks session, rotates CSRF, and returns /bookings redirect
    ok = client.post(
        "/api/admin-unlock",
        json={"passcode": "ledger-pass"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    ok_data = ok.get_json()
    assert ok_data["success"] is True
    assert ok_data["redirect"] == "/bookings"
    assert ok_data["csrf_token"]

    # Now Admin & Gate Scanner links appear in navbar
    authed_home = client.get("/").data
    assert b'href="/bookings"' in authed_home
    assert b'href="/scan"' in authed_home

    # Asking Lumière again while already unlocked returns direct links instead of password prompt
    csrf2 = ok_data["csrf_token"]
    already = client.post(
        "/api/ai-concierge",
        json={"message": "admin"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert already.status_code == 200
    assert "action" not in already.get_json()
    assert "/bookings" in already.get_json()["reply"]

    # Locking via Lumière clears session, rotates CSRF, and redirects home
    locked = client.post(
        "/api/ai-concierge",
        json={"message": "please lock admin panel"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert locked.status_code == 200
    locked_data = locked.get_json()
    assert locked_data["redirect"] == "/"
    assert locked_data["csrf_token"]
    locked_home = client.get("/").data
    assert b'href="/bookings"' not in locked_home
    assert b'href="/scan"' not in locked_home

    # Natural/polite unlock phrasing triggers prompt, unrelated question does not
    csrf3 = locked_data["csrf_token"]
    for phrase in ("please open admin", "can I access the admin panel?", "hey lumiere, take me to admin"):
        r = client.post("/api/ai-concierge", json={"message": phrase}, headers={"X-CSRF-Token": csrf3})
        assert r.status_code == 200
        assert r.get_json().get("action") == "prompt_admin_password"

    unrelated = client.post(
        "/api/ai-concierge",
        json={"message": "is there an admin fee?"},
        headers={"X-CSRF-Token": csrf3},
    )
    assert unrelated.status_code == 200
    assert unrelated.get_json().get("action") != "prompt_admin_password"


def test_admin_lock_button_redirects_home_and_lists_registered_accounts(env):
    _, db, client = env
    secret_hash = "scrypt:32768:8:1$secret$hashvalue123"
    db.tables["users"].append({
        "id": "user-1",
        "name": "Aarav Sharma",
        "email": "aarav@example.com",
        "password_hash": secret_hash,
        "created_at": "2026-12-23T09:15:00+00:00",
    })
    db.tables["bookings"].extend([
        {
            "ticket_id": "TJP-AA000001", "user_id": "user-1", "name": "Aarav Sharma",
            "email": "aarav@example.com", "movie_id": 0, "movie": "Odyssey (IMAX)",
            "show_date": _tomorrow_iso(), "show_time": "04:00 PM", "seats": "A1",
            "total_price": 650.0, "status": "confirmed",
            "created_at": "2026-12-23T10:00:00+00:00",
        },
        {
            "ticket_id": "TJP-AA000002", "user_id": "user-1", "name": "Aarav Sharma",
            "email": "aarav@example.com", "movie_id": 0, "movie": "Odyssey (IMAX)",
            "show_date": _tomorrow_iso(), "show_time": "07:30 PM", "seats": "A2",
            "total_price": 650.0, "status": "cancelled",
            "cancelled_at": "2026-12-23T11:00:00+00:00",
            "created_at": "2026-12-23T10:30:00+00:00",
        },
    ])

    # Locked /bookings does not expose registered account data
    locked_page = client.get("/bookings")
    assert b"aarav@example.com" not in locked_page.data
    csrf = _extract_csrf(locked_page.data)

    # Unlock via ledger form -> sees account, booking counts (1 active / 2 total), and NO password hash
    authed = client.post(
        "/bookings",
        data={"csrf_token": csrf, "action": "authenticate", "admin_pass": "ledger-pass"},
        follow_redirects=True,
    )
    assert authed.status_code == 200
    assert b"Registered Accounts" in authed.data
    assert b"Aarav Sharma" in authed.data
    assert b"aarav@example.com" in authed.data
    assert b"2026-12-23" in authed.data
    assert secret_hash.encode() not in authed.data

    # Clicking Lock redirects to home page (/)
    csrf_authed = _extract_csrf(authed.data)
    logout_res = client.post(
        "/bookings",
        data={"csrf_token": csrf_authed, "action": "logout"},
        follow_redirects=False,
    )
    assert logout_res.status_code in (301, 302)
    assert logout_res.headers["Location"].endswith("/")


def test_ai_context_omits_started_shows_and_home_links_tomorrow(env, monkeypatch):
    import sys
    import types as pytypes

    _, db, client = env
    now_ist = datetime.now(IST)
    if now_ist.hour == 0 and now_ist.minute < 5:
        pytest.skip("Too close to midnight IST for 12:01 AM started-show check")

    # Configure a movie whose only show today (12:01 AM) has already started
    db.tables["movies"] = [{
        "id": 99,
        "title": "Early Bird Classic",
        "screen": "Screen 1 • IMAX",
        "price": 400.0,
        "poster_url": "https://example.com/poster.jpg",
        "trailer_url": "",
        "is_active": True,
    }]
    db.tables["showtimes"] = [{
        "movie_id": 99,
        "show_time": "12:01 AM",
        "is_active": True,
    }]

    home = client.get("/")
    assert home.status_code == 200
    assert b"No remaining shows today" in home.data
    assert b"Book tomorrow" in home.data
    assert f"date={_tomorrow_iso()}".encode() in home.data

    captured = {}

    class _FakeConfig:
        def __init__(self, system_instruction=None, **kwargs):
            self.system_instruction = system_instruction

    fake_types = pytypes.SimpleNamespace(GenerateContentConfig=_FakeConfig)
    fake_genai = pytypes.SimpleNamespace(types=fake_types)
    fake_google = pytypes.SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    class _FakeResp:
        text = "Please choose tomorrow's screening."

    class _FakeModels:
        def generate_content(self, model, contents, config):
            captured["system_instruction"] = config.system_instruction
            return _FakeResp()

    class _FakeGemini:
        models = _FakeModels()

    catalog = [{**db.tables["movies"][0], "times": ["12:01 AM"]}]
    reply = build_concierge_reply(
        "What times for Early Bird Classic?",
        gemini_client=_FakeGemini(),
        candidate_models=["gemini-3.5-flash-lite"],
        supabase=db,
        ist_zone=IST,
        total_seats_per_show=442,
        movies=catalog,
    )
    assert "tomorrow" in reply
    assert "12:01 AM" not in captured["system_instruction"]
    assert "(started)" not in captured["system_instruction"]
    assert "No remaining shows today" in captured["system_instruction"]


def test_open_redirect_blocks_control_chars_and_external_hosts(env):
    from services.security import is_safe_next_url

    assert is_safe_next_url("/my-bookings") is True
    assert is_safe_next_url("/select-seats/0?date=2026-12-25") is True
    for bad in ("/\t/evil.example", "/\n/evil.example", "/\r/evil.example", "//evil.example", "\\\\evil.example", "https://evil.example", "/\x7f/evil"):
        assert is_safe_next_url(bad) is False, f"Should reject {bad!r}"

    _, db, client = env
    from werkzeug.security import generate_password_hash
    db.tables["users"].append({
        "id": "u-redir",
        "name": "Meeth",
        "email": "redir@example.com",
        "password_hash": generate_password_hash("password123"),
    })
    csrf = _extract_csrf(client.get("/login").data)
    res = client.post(
        "/login",
        data={
            "csrf_token": csrf,
            "email": "redir@example.com",
            "password": "password123",
            "next": "/\t/evil.example",
        },
        follow_redirects=False,
    )
    assert res.status_code in (301, 302)
    assert "evil.example" not in res.headers["Location"]
    assert res.headers["Location"].endswith("/my-bookings")


def test_logout_clears_entire_session(env):
    _, db, client = env
    from werkzeug.security import generate_password_hash
    db.tables["users"].append({
        "id": "u-out",
        "name": "Meeth",
        "email": "out@example.com",
        "password_hash": generate_password_hash("password123"),
    })
    db.tables["bookings"].append({
        "ticket_id": "TJP-00AA1122", "user_id": "u-out", "name": "Meeth",
        "email": "out@example.com", "movie_id": 0, "movie": "Odyssey (IMAX)",
        "show_date": _tomorrow_iso(), "show_time": "04:00 PM", "seats": "F5",
        "total_price": 650.0, "status": "confirmed",
    })
    csrf = _extract_csrf(client.get("/login").data)
    assert client.post(
        "/login",
        data={"csrf_token": csrf, "email": "out@example.com", "password": "password123"},
    ).status_code in (301, 302)

    csrf2 = _extract_csrf(client.get("/").data)
    # Unlock admin and simulate owning a guest ticket in the same session
    assert client.post(
        "/api/admin-unlock",
        json={"passcode": "ledger-pass"},
        headers={"X-CSRF-Token": csrf2},
    ).status_code == 200
    with client.session_transaction() as sess:
        sess["owned_tickets"] = ["TJP-00AA1122"]

    csrf3 = _extract_csrf(client.get("/").data)
    client.post("/logout", data={"csrf_token": csrf3}, follow_redirects=False)

    # Admin, gate scanner, and previous ticket pass are ALL revoked after logout
    assert client.get("/scan", follow_redirects=False).status_code in (301, 302)
    assert b"Ledger Locked" in client.get("/bookings").data
    assert client.get("/ticket/TJP-00AA1122").status_code == 403


def test_proxy_fix_separates_rate_limits_by_client_ip(env):
    _, _, client = env
    csrf = _extract_csrf(client.get("/").data)
    # Exhaust IP 1's 5/min login limit
    for _ in range(5):
        r = client.post(
            "/api/admin-unlock",
            json={"passcode": "wrong"},
            headers={"X-CSRF-Token": csrf, "X-Forwarded-For": "203.0.113.10"},
        )
        assert r.status_code == 401
    blocked = client.post(
        "/api/admin-unlock",
        json={"passcode": "wrong"},
        headers={"X-CSRF-Token": csrf, "X-Forwarded-For": "203.0.113.10"},
    )
    assert blocked.status_code == 429

    # Different client IP is NOT blocked by IP 1's failed logins
    other_ip = client.post(
        "/api/admin-unlock",
        json={"passcode": "wrong"},
        headers={"X-CSRF-Token": csrf, "X-Forwarded-For": "203.0.113.99"},
    )
    assert other_ip.status_code == 401


def test_non_dict_json_payloads_return_400_instead_of_500(env):
    _, _, client = env
    _sign_in(client)
    csrf = _extract_csrf(client.get("/").data)
    for path in ("/api/lock-seats", "/api/admin-unlock", "/api/ai-concierge"):
        for payload in (["bad"], "not-an-object", 123):
            res = client.post(path, json=payload, headers={"X-CSRF-Token": csrf})
            assert res.status_code == 400, f"{path} with {payload!r} returned {res.status_code}"


def test_relocking_seats_preserves_hold_timer(env):
    _, db, client = env
    _sign_in(client)
    tomorrow = _tomorrow_iso()
    csrf = _extract_csrf(client.get("/").data)

    r1 = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["F5"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r1.status_code == 200
    # Backdate the existing lock so only 3 minutes remain
    earlier = (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat()
    for row in db.tables["seat_locks"]:
        row["expires_at"] = earlier

    # Re-lock seats -> expiry must NOT extend past `earlier`
    r2 = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["F5", "F6"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r2.status_code == 200
    assert r2.get_json()["expires_at"] <= earlier
    assert all(l["expires_at"] <= earlier for l in db.tables["seat_locks"])


def test_qr_and_receipt_signatures_are_domain_separated(env):
    from services.security import get_ticket_qr_signature, get_ticket_receipt_signature

    app, db, _ = env
    secret = app.config["SECRET_KEY"]
    tid = "TJP-1234ABCD"
    qr_sig = get_ticket_qr_signature(tid, secret)
    receipt_sig = get_ticket_receipt_signature(tid, secret)
    assert qr_sig != receipt_sig

    db.tables["bookings"].append({
        "ticket_id": tid, "name": "Guest", "email": "g@example.com",
        "movie_id": 0, "movie": "Odyssey (IMAX)", "show_date": _tomorrow_iso(),
        "show_time": "04:00 PM", "seats": "F5", "total_price": 650.0,
    })

    # QR signature MUST NOT unlock the receipt URL
    stranger = app.test_client()
    assert stranger.get(f"/ticket/{tid}?sig={qr_sig}").status_code == 403
    assert stranger.get(f"/ticket/{tid}?sig={receipt_sig}").status_code == 200

    # Receipt signature MUST NOT pass gate QR verification
    assert parse_and_verify_ticket_input(f"{tid}.{receipt_sig}", secret_key=secret)[1] == "SIGNED_INVALID"
    assert parse_and_verify_ticket_input(f"{tid}.{qr_sig}", secret_key=secret) == (tid, "SIGNED_VALID")


def test_evaluate_ticket_window_rejects_early_and_midnight_tickets():
    # 7:45 PM ticket at 12:05 AM same day -> TOO_EARLY
    same_day_midnight = datetime(2026, 12, 24, 0, 5, tzinfo=IST)
    assert evaluate_ticket_window("2026-12-24", "07:45 PM", IST, early_minutes=60, now_ist=same_day_midnight)[0] == "TOO_EARLY"
    # 7:45 PM ticket at 12:05 AM next day -> EXPIRED
    next_day_midnight = datetime(2026, 12, 25, 0, 5, tzinfo=IST)
    assert evaluate_ticket_window("2026-12-24", "07:45 PM", IST, early_minutes=60, now_ist=next_day_midnight)[0] == "EXPIRED"
    # 7:45 PM ticket at 7:00 PM same day -> OK
    doors_open = datetime(2026, 12, 24, 19, 0, tzinfo=IST)
    assert evaluate_ticket_window("2026-12-24", "07:45 PM", IST, early_minutes=60, now_ist=doors_open)[0] == "OK"


def test_ai_fallback_answers_cancellation_instead_of_doomsday(env):
    _, db, _ = env
    reply = build_concierge_reply(
        "How do I cancel my booking?",
        gemini_client=None,
        candidate_models=[],
        supabase=db,
        ist_zone=IST,
        total_seats_per_show=442,
    )
    assert "my bookings" in reply.lower()
    assert "60 minutes" in reply.lower()
    assert "doomsday" not in reply.lower()
    assert "avengers" not in reply.lower()


def test_tiered_pricing_tiers_home_cards_footer_and_block_autopick(env):
    from data import MOVIES, calculate_seats_ticket_total, get_seat_tier

    # Front rows O-H = Classic; Mid G-E & Rear D-A = Elite
    for r in ("O", "N", "M", "L", "K", "J", "I", "H"):
        assert get_seat_tier(f"{r}5") == "Classic"
    for r in ("G", "F", "E", "D", "C", "B", "A"):
        assert get_seat_tier(f"{r}5") == "Elite"

    odyssey, doomsday, spidey, dune, encore = MOVIES[0], MOVIES[1], MOVIES[2], MOVIES[3], MOVIES[4]
    assert doomsday["title"] == "Avengers Doomsday"
    assert (odyssey["classic_price"], odyssey["elite_price"]) == (450.0, 650.0)
    assert (dune["classic_price"], dune["elite_price"]) == (450.0, 650.0)
    assert (doomsday["classic_price"], doomsday["elite_price"]) == (200.0, 350.0)
    assert (spidey["classic_price"], spidey["elite_price"]) == (200.0, 300.0)
    assert encore["classic_price"] == encore["elite_price"]
    assert calculate_seats_ticket_total(doomsday, ["J5", "F5", "A1"]) == 200.0 + 350.0 + 350.0

    _, _, client = env
    home = client.get("/")
    assert home.status_code == 200
    assert b"film-price-tag" not in home.data
    assert b"All rights reserved." in home.data

    _sign_in(client)
    seats_page = client.get(f"/select-seats/0?date={_tomorrow_iso()}")
    assert seats_page.status_code == 200
    assert b"Classic Tier" in seats_page.data
    assert b"Elite Tier" in seats_page.data
    assert b"Rs. 450" in seats_page.data
    assert b"Rs. 650" in seats_page.data
    assert b"rowEl.querySelectorAll('.seat-block')" in seats_page.data


def test_booking_requires_login_and_redirects_back_after_signin(env):
    from werkzeug.security import generate_password_hash

    _, db, client = env
    tomorrow = _tomorrow_iso()

    # Unauthenticated visitor is redirected to /login?next=... on /select-seats
    r_seats = client.get(f"/select-seats/0?date={tomorrow}", follow_redirects=False)
    assert r_seats.status_code == 302
    assert "/login" in r_seats.headers["Location"]
    assert "next=" in r_seats.headers["Location"]

    # Unauthenticated POST /api/lock-seats returns 401 auth_required
    csrf = _extract_csrf(client.get("/").data)
    r_lock = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["F5"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_lock.status_code == 401
    assert r_lock.get_json()["auth_required"] is True

    # Unauthenticated /food-and-snacks and /confirm-booking redirect to /login
    assert "/login" in client.get("/food-and-snacks", follow_redirects=False).headers["Location"]
    assert "/login" in client.post("/confirm-booking", data={"csrf_token": csrf}, follow_redirects=False).headers["Location"]

    # Signing in with next redirects straight back to the chosen screening
    db.tables["users"].append({
        "id": "u-book",
        "name": "Meeth",
        "email": "book@example.com",
        "password_hash": generate_password_hash("password123"),
    })
    login_res = client.post(
        "/login",
        data={
            "csrf_token": csrf,
            "email": "book@example.com",
            "password": "password123",
            "next": f"/select-seats/0?date={tomorrow}",
        },
        follow_redirects=False,
    )
    assert login_res.status_code == 302
    assert login_res.headers["Location"].endswith(f"/select-seats/0?date={tomorrow}")


def test_cookie_consent_banner_renders_on_home(env):
    _, _, client = env
    home = client.get("/")
    assert home.status_code == 200
    assert b'id="cookie-banner"' in home.data
    assert b"Accept Cookies" in home.data
    assert b"Essential Only" in home.data
    assert b"tjp_cookie_consent" in home.data


def test_checkout_validates_name_and_email_server_side(env):
    _, db, client = env
    _sign_in(client, user_id="u-val", name="", email="")
    tomorrow = _tomorrow_iso()
    csrf = _extract_csrf(client.get("/").data)

    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "show_date": tomorrow, "seats": ["F5"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200

    bad_email = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "name": "Meeth", "email": "not-an-email"},
        follow_redirects=False,
    )
    assert bad_email.status_code == 302
    assert "/food-and-snacks" in bad_email.headers["Location"]
    assert db.tables["bookings"] == []

    bad_name = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "name": "A", "email": "meeth@example.com"},
        follow_redirects=False,
    )
    assert bad_name.status_code == 302
    assert "/food-and-snacks" in bad_name.headers["Location"]
    assert db.tables["bookings"] == []


def test_admin_form_unlock_rotates_csrf_token(env):
    _, _, client = env
    old_csrf = _extract_csrf(client.get("/bookings").data)
    authed = client.post(
        "/bookings",
        data={"csrf_token": old_csrf, "action": "authenticate", "admin_pass": "ledger-pass"},
        follow_redirects=True,
    )
    new_csrf = _extract_csrf(authed.data)
    assert new_csrf != old_csrf



