"""Automated verification tests for TJP Cinema (using an in-memory fake Supabase)."""

import os
import re
from datetime import datetime, timedelta, timezone

os.environ["TJP_SKIP_AUTO_CREATE"] = "1"

import pytest

from app import create_app
from data import VALID_SEATS
from services.ai_service import sanitize_ai_reply
from services.email_service import send_daily_revenue_report
from services.security import parse_and_verify_ticket_input, sign_ticket_id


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

    def in_(self, col, vals):
        self.filters.append(("in", col, set(vals)))
        return self

    def order(self, col, desc=False):
        self.order_key = col
        self.order_desc = desc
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
            if op == "in" and rv not in val:
                return False
        return True

    def execute(self):
        rows = self.db.tables.setdefault(self.table_name, [])
        if self.action == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self.order_key:
                matched.sort(key=lambda r: str(r.get(self.order_key, "")), reverse=self.order_desc)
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
                rows.append(record)
            return _FakeResult(items)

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
        if self.name != "lock_seats_atomic":
            raise RuntimeError(f"Unknown RPC {self.name}")
        now = datetime.now(timezone.utc)
        movie_id = self.params["p_movie_id"]
        show_date = self.params["p_show_date"]
        show_time = self.params["p_show_time"]
        session_id = self.params["p_session_id"]
        seats = self.params["p_seats"]
        ttl = self.params["p_ttl_minutes"]

        # Drop expired locks
        self.db.tables["seat_locks"] = [
            l for l in self.db.tables["seat_locks"]
            if l["expires_at"] > now.isoformat()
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

        expires_at = (now + timedelta(minutes=ttl)).isoformat()
        self.db.tables["seat_locks"] = [
            l for l in self.db.tables["seat_locks"]
            if not (
                l["movie_id"] == movie_id and l["show_date"] == show_date
                and l["show_time"] == show_time and l["session_id"] == session_id
            )
        ]
        for s in seats:
            self.db.tables["seat_locks"].append({
                "movie_id": movie_id,
                "movie_title": self.params["p_movie_title"],
                "show_date": show_date,
                "show_time": show_time,
                "seat_code": s,
                "session_id": session_id,
                "expires_at": expires_at,
            })
        return _FakeResult({"status": "ok", "seats": seats, "expires_at": expires_at})


class FakeSupabase:
    def __init__(self):
        self.tables = {"bookings": [], "booking_seats": [], "seat_locks": []}
        self.fail_booking_seats_insert = False
        self._seat_id = 0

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
        },
        supabase_client=db,
        gemini_client=None,
    )
    return app, db, app.test_client()


def _extract_csrf(html_bytes):
    m = re.search(rb'name="csrf-token" content="([^"]+)"', html_bytes)
    assert m, "CSRF meta tag not found in page"
    return m.group(1).decode("utf-8")


def test_seat_map_includes_row_i_and_total_442():
    assert len(VALID_SEATS) == 442
    assert "I1" in VALID_SEATS
    assert "I15" in VALID_SEATS
    assert "I31" in VALID_SEATS
    assert "I32" not in VALID_SEATS


def test_healthz_and_all_pages_render(env):
    app, db, client = env
    assert client.get("/healthz").get_json() == {"status": "ok"}

    home = client.get("/")
    assert home.status_code == 200
    assert b"Odyssey (IMAX)" in home.data

    seats = client.get("/select-seats?movie_id=0&time=10:00%20AM")
    assert seats.status_code == 200
    assert b"data-seat=\"I10\"" in seats.data

    admin = client.get("/bookings")
    assert admin.status_code == 200
    assert b"Ledger Locked" in admin.data


def test_csrf_protection_enforced(env):
    _, _, client = env
    resp = client.post("/api/lock-seats", json={"show_id": 0, "seats": ["I10"]})
    assert resp.status_code == 403


def test_lock_seats_validation_returns_400_and_row_i_succeeds(env):
    _, db, client = env
    csrf = _extract_csrf(client.get("/").data)

    # Empty seat list returns 400 (previously returned HTTP 450!)
    bad = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "seats": []},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code == 400

    # Boolean show_id rejected
    bad_show = client.post(
        "/api/lock-seats",
        json={"show_id": True, "seats": ["I10"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_show.status_code == 400

    # Row I seats are now accepted and normalized
    ok = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "seats": [" i10 ", "I11", "i10"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    payload = ok.get_json()
    assert payload["success"] is True
    assert payload["seats"] == ["I10", "I11"]
    assert len(db.tables["seat_locks"]) == 2


def test_seat_lock_conflict_returns_409(env):
    app, db, client1 = env
    client2 = app.test_client()

    csrf1 = _extract_csrf(client1.get("/").data)
    csrf2 = _extract_csrf(client2.get("/").data)

    r1 = client1.post("/api/lock-seats", json={"show_id": 0, "seats": ["A1", "A2"]}, headers={"X-CSRF-Token": csrf1})
    assert r1.status_code == 200

    r2 = client2.post("/api/lock-seats", json={"show_id": 0, "seats": ["A2", "A3"]}, headers={"X-CSRF-Token": csrf2})
    assert r2.status_code == 409
    assert "A2" in r2.get_json()["message"]


def test_full_checkout_preserves_hold_and_shows_snacks_and_signed_qr(env):
    app, db, client = env
    csrf = _extract_csrf(client.get("/select-seats/0").data)

    lock = client.post(
        "/api/lock-seats",
        json={"show_id": 0, "seats": ["I5", "I6"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert lock.status_code == 200

    # Tampered form seats on POST /food-and-snacks are ignored in favor of locked seats
    food_page = client.post(
        "/food-and-snacks",
        data={"csrf_token": csrf, "show_id": "0", "seats": "A1"},
        follow_redirects=False,
    )
    assert food_page.status_code == 200
    assert b"I5, I6" in food_page.data
    assert b"A1" not in food_page.data.split(b"Locked Seats:")[1].split(b"</p>")[0]

    # Confirm booking with server-side food pricing (ignore client food_total tampering)
    confirm = client.post(
        "/confirm-booking",
        data={
            "csrf_token": csrf,
            "name": "Meeth",
            "email": "meeth@example.com",
            "qty_butter_popcorn": "2",
            "food_total": "1",
        },
        follow_redirects=True,
    )
    assert confirm.status_code == 200
    assert len(db.tables["bookings"]) == 1
    booking = db.tables["bookings"][0]
    assert booking["ticket_total"] == 1300.0
    assert booking["food_total"] == 420.0
    assert booking["total_price"] == 1720.0
    assert booking["seats"] == "I5,I6"
    assert db.tables["seat_locks"] == []
    assert b"Classic Butter Popcorn" in confirm.data

    # QR payload on confirmation page uses HMAC signature
    signed_token = sign_ticket_id(booking["ticket_id"], app.config["SECRET_KEY"])
    assert signed_token.encode("utf-8").replace(b".", b"%2E") in confirm.data or signed_token.encode("utf-8") in confirm.data


def test_checkout_rolls_back_orphan_booking_on_seat_conflict(env):
    _, db, client = env
    csrf = _extract_csrf(client.get("/").data)

    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "seats": ["B1"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200

    db.fail_booking_seats_insert = True
    resp = client.post(
        "/confirm-booking",
        data={"csrf_token": csrf, "name": "Test", "email": "test@example.com"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"already booked" in resp.data
    assert db.tables["bookings"] == []


def test_expired_lock_blocks_food_and_checkout(env):
    _, db, client = env
    csrf = _extract_csrf(client.get("/").data)

    assert client.post(
        "/api/lock-seats",
        json={"show_id": 0, "seats": ["C1"]},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 200

    # Expire DB lock manually
    db.tables["seat_locks"][0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()

    resp = client.post("/food-and-snacks", data={"csrf_token": csrf, "show_id": "0"}, follow_redirects=False)
    assert resp.status_code == 302


def test_gate_scanner_handles_valid_already_used_tampered_and_not_found(env):
    app, db, client = env
    ticket_id = "TJP-1234ABCD"
    db.tables["bookings"].append({
        "ticket_id": ticket_id,
        "name": "Meeth",
        "email": "m@example.com",
        "movie_id": 0,
        "movie": "Odyssey (IMAX)",
        "show_date": "2026-12-22",
        "show_time": "10:00 AM",
        "seats": "I10",
        "total_price": 650.0,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

    # Unauthenticated scan redirects
    assert client.get("/scan", follow_redirects=False).status_code == 302

    csrf = _extract_csrf(client.get("/bookings").data)
    unlock = client.post(
        "/bookings",
        data={"csrf_token": csrf, "action": "authenticate", "admin_pass": "ledger-pass"},
        follow_redirects=True,
    )
    assert b"Total Bookings" in unlock.data

    # 1. Valid signed QR token
    signed = sign_ticket_id(ticket_id, app.config["SECRET_KEY"])
    scan1 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": signed})
    assert b"Pass Verified" in scan1.data
    assert b"QR Signature Verified" in scan1.data

    # 2. Second scan MUST show ALREADY_USED warning, NOT green admitted card!
    scan2 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": ticket_id})
    assert b"Already Checked In" in scan2.data
    assert b"Pass Verified" not in scan2.data

    # 3. Tampered signature rejected
    tampered = f"{ticket_id}.0000000000000000"
    scan3 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": tampered})
    assert b"Invalid / Tampered QR Signature" in scan3.data

    # 4. Unknown ticket
    scan4 = client.post("/scan", data={"csrf_token": csrf, "ticket_id": "TJP-FFFFFFFF"})
    assert b"Pass Not Found" in scan4.data


def test_qr_token_verification_helper():
    secret = "abc-secret"
    tid = "TJP-DEADBEEF"
    token = sign_ticket_id(tid, secret)
    assert parse_and_verify_ticket_input(token, secret) == (tid, "SIGNED_VALID")
    assert parse_and_verify_ticket_input(token, "wrong-secret") == (tid, "SIGNED_INVALID")
    assert parse_and_verify_ticket_input(tid, secret) == (tid, "MANUAL")
    assert parse_and_verify_ticket_input("not-a-ticket", secret) == (None, "INVALID_FORMAT")


def test_daily_report_uses_ist_to_utc_bounds(env):
    app, db, _ = env
    ist = app.config["IST_ZONE"]
    now_ist = datetime.now(ist)
    start_ist = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 15, 0, tzinfo=ist)
    yesterday_ist = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=ist) - timedelta(minutes=10)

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


def test_ai_reply_sanitization_blocks_xss_and_allows_booking_token():
    raw = 'Try <script>alert(1)</script><img src=x onerror=alert(2)> [BOOK:0:07:30 PM]\nEnjoy!'
    out = sanitize_ai_reply(raw)
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<img" not in out
    assert '<a href="/select-seats?movie_id=0&amp;time=07%3A30%20PM" class="concierge-link">Book 07:30 PM &rarr;</a>' in out
    assert "<br>" in out
