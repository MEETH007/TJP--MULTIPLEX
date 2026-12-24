<div align="center">

<!-- ANIMATED CINEMA MARQUEE HEADER -->
<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:09080a,35:1e160d,65:3a2914,100:09080a&height=240&section=header&text=TJP%20CINEMA%20OS&fontSize=58&fontColor=d4a853&animation=twinkling&fontAlignY=37&desc=%E2%9C%A6%20NEXT-GEN%20LUXURY%20MULTIPLEX%20%26%20AUTONOMOUS%20RESERVATION%20ENGINE%20%E2%9C%A6&descAlignY=60&descSize=15&descColor=f4f1ea" alt="TJP Cinema OS" />

<!-- ANIMATED TYPING TERMINAL SUBTITLE -->
<a href="https://tjp-multiplex-utsw.onrender.com">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=700&size=19&duration=2600&pause=750&color=D4A853&center=true&vCenter=true&multiline=false&width=790&lines=%3E+SYSTEM_ONLINE+%3A%3A+442-SEAT+ATOMIC+POSTGRES+LOCKING;%3E+LUMI%C3%88RE_AI+%3A%3A+GEMINI+3.5+%2F+3.8+FLASH+%2B+STEALTH+ADMIN;%3E+ZERO_TRUST_DB+%3A%3A+RLS-LOCKED+SUPABASE+%2B+HMAC+QR+PASSES;%3E+SWARM_VERIFIED+%3A%3A+99%25+LATENCY+DROP+UNDER+LOCUST+LOAD;%3E+FULL_LIFECYCLE+%3A%3A+PRE-BOOKING+%E2%80%A2+ACCOUNTS+%E2%80%A2+CANCELLATIONS" alt="Typing SVG" />
</a>

<br/>

<!-- GLOWING STATUS & STACK BADGES -->
[![SYSTEM STATUS](https://img.shields.io/badge/LIVE_SYSTEM-ONLINE-d4a853?style=for-the-badge&logo=render&logoColor=09080a&labelColor=0D1117)](https://tjp-multiplex-utsw.onrender.com)
[![PYTHON](https://img.shields.io/badge/PYTHON-3.12-f4f1ea?style=for-the-badge&logo=python&logoColor=d4a853&labelColor=0D1117)](https://www.python.org/)
[![FLASK](https://img.shields.io/badge/FLASK-3.1.3-f4f1ea?style=for-the-badge&logo=flask&logoColor=d4a853&labelColor=0D1117)](https://flask.palletsprojects.com/)
[![SUPABASE](https://img.shields.io/badge/SUPABASE-POSTGRES_%2B_RLS-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white&labelColor=0D1117)](https://supabase.com/)
[![GEMINI AI](https://img.shields.io/badge/LUMI%C3%88RE_AI-GEMINI_3.5_%2F_3.8-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white&labelColor=0D1117)](https://ai.google.dev/)
[![PYTEST](https://img.shields.io/badge/CI_PYTEST-27_%2F_27_PASSED-A3E635?style=for-the-badge&logo=pytest&logoColor=09080a&labelColor=0D1117)](.github/workflows/ci.yml)
[![LOCUST](https://img.shields.io/badge/LOCUST_SWARM-99%25_FASTER-FF6B35?style=for-the-badge&logo=opsgenie&logoColor=white&labelColor=0D1117)](#05--locust-swarm-telemetry--benchmarks)

<br/>

<!-- ANIMATED DIVIDER -->
<img src="https://user-images.githubusercontent.com/73097560/115834477-dbab4500-a447-11eb-908a-139a6edaec5c.gif" width="100%" alt="divider" />

### 🎬 `[ LIVE SCREENING PORTAL ]`
### 👉 **[`https://tjp-multiplex-utsw.onrender.com`](https://tjp-multiplex-utsw.onrender.com)** 👈
<sub><i>Demo Booking Mode — all checkout totals are clearly labelled; no real payments are charged.</i></sub>

<img src="https://user-images.githubusercontent.com/73097560/115834477-dbab4500-a447-11eb-908a-139a6edaec5c.gif" width="100%" alt="divider" />

</div>

---

## 🧠 `01 // SYSTEM ARCHITECTURE BLUEPRINT`

```mermaid
flowchart LR
    subgraph CLIENT ["🌐 GUEST & STAFF CLIENTS"]
        U["👤 Guest Browser\n(7-Day Pre-Booking)"]
        A["🛡️ Staff / Gate Scanner\n(Stealth Chat Unlock)"]
    end

    subgraph EDGE ["⚡ RENDER CLOUD ENGINE (Gunicorn 2W × 4T)"]
        F["🐍 Flask App Factory\nCSRF · Limiter · Logging"]
        BP["🧩 Modular Blueprints\ncustomer · auth · api · admin"]
    end

    subgraph DATA ["🟢 SUPABASE POSTGRES (RLS LOCKED)"]
        RPC["🔒 Atomic PL/pgSQL RPCs\nlock_seats_atomic\nconfirm_booking_atomic\ncancel_booking_atomic"]
        DB[("🗄️ 6 Protected Tables\nmovies · showtimes · users\nbookings · booking_seats · seat_locks")]
    end

    subgraph CLOUD ["✨ NEURAL & DISPATCH NODES"]
        G["🤖 Lumière AI\nGemini 3.5 / 3.8 Flash"]
        E["📧 Brevo API Engine\nAsync Passes & Briefings"]
    end

    U & A -->|HTTPS| F --> BP
    BP -->|service_role only| RPC --> DB
    BP -->|Paginated >1k rows| DB
    BP -->|Sanitized Query| G
    BP -->|Background Thread| E

    style CLIENT fill:#0a090b,stroke:#d4a853,stroke-width:2px,color:#f4f1ea
    style EDGE fill:#161311,stroke:#f59e0b,stroke-width:2px,color:#f4f1ea
    style DATA fill:#0a090b,stroke:#3ecf8e,stroke-width:2px,color:#f4f1ea
    style CLOUD fill:#141218,stroke:#8e75b2,stroke-width:2px,color:#f4f1ea
```

---

## ⚡ `02 // CORE CAPABILITY MATRIX`

<table>
  <tr>
    <td width="50%" valign="top">
      <h3 align="center">🎟️ Editorial Luxury Cinema UI</h3>
      <p align="center">
        Obsidian, velvet, ivory &amp; champagne-brass design system powered by <i>Instrument Serif</i>, <i>Plus Jakarta Sans</i> &amp; <i>JetBrains Mono</i>. Features a spotlight hero, <b>7-day pre-booking rail</b>, trailer modals, and auto-hidden past showtimes with a live <b>Book tomorrow →</b> jump.
      </p>
    </td>
    <td width="50%" valign="top">
      <h3 align="center">🪑 442-Seat Interactive Auditorium</h3>
      <p align="center">
        Sculpted armchairs across <b>Elite</b> &amp; <b>Classic</b> tiers with <b>Prime Center</b> sightlines (Rows L–I), fixed Row <code>I</code> inventory, one-click <b>Best 1 / 2 / 4</b> smart picker, hover tooltips, floating checkout dock, and true mobile centering.
      </p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3 align="center">🔒 Atomic Race-Condition Shield</h3>
      <p align="center">
        Three PL/pgSQL RPCs (<code>lock_seats_atomic</code>, <code>confirm_booking_atomic</code>, <code>cancel_booking_atomic</code>) guarantee zero double-bookings, single-show holds per session, idempotent double-click checkout, and <code>HTTP 409 Conflict</code> interception.
      </p>
    </td>
    <td width="50%" valign="top">
      <h3 align="center">👤 Accounts, Snacks &amp; Cancellations</h3>
      <p align="center">
        Optional customer accounts (<code>/register</code>, <code>/login</code>, <code>/my-bookings</code>), Pure-Veg concessions, and atomic self-service or admin cancellations (<code>60</code>-min cutoff) that delete <code>booking_seats</code> to immediately release seats back to the hall.
      </p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3 align="center">✨ Lumière AI &amp; Stealth Admin Unlock</h3>
      <p align="center">
        <b>Google Gemini 3.5 / 3.8</b> concierge with XSS-safe <code>DOMParser</code> rendering, live seat context (started shows omitted), and whole-word fallback. Say <code>"please open admin"</code> for an inline <b>masked password prompt</b> — never sent to Gemini. Say <code>"lock admin"</code> to exit.
      </p>
    </td>
    <td width="50%" valign="top">
      <h3 align="center">🛡️ Box Office Ledger &amp; Gate Scanner</h3>
      <p align="center">
        <code>Admin</code> &amp; <code>Gate Scanner</code> stay <b>hidden from the public navbar</b> until unlocked. Live paginated ledger (&gt;1,000 rows), read-only <b>Registered Accounts</b> view (never exposes <code>password_hash</code>), and atomic HMAC QR gate check-in with date/grace validation.
      </p>
    </td>
  </tr>
</table>

---

## ✨ `03 // STEALTH LUMIÈRE ADMIN & ATOMIC FLOW`

```mermaid
sequenceDiagram
    autonumber
    actor Staff
    participant UI as Lumière Chat UI
    participant API as Flask (/api/*)
    participant DB as Supabase (RLS)
    participant AI as Gemini 3.5 / 3.8

    Staff->>UI: "Can I access the admin panel?"
    UI->>API: POST /api/ai-concierge + X-CSRF-Token
    Note over API,AI: Intercepted server-side — Gemini is NEVER called
    API-->>UI: action: "prompt_admin_password"
    UI-->>Staff: Inline masked <input type="password">
    Staff->>UI: Enters passcode (hidden from chat history)
    UI->>API: POST /api/admin-unlock (Rate-Limited 5/min)
    API-->>UI: Constant-time OK · Rotate CSRF · session unlocked
    UI-->>Staff: Reveals Admin & Gate Scanner nav → redirects to /bookings
    Staff->>API: GET /bookings
    API->>DB: Paginated bookings + read-only users (no password_hash)
    DB-->>Staff: Live KPIs + Registered Accounts Directory
```

---

## 🛡️ `04 // ZERO-TRUST SECURITY MATRIX`

```diff
+ [ENABLED]  Supabase Row Level Security (RLS) on ALL 6 tables · RPCs restricted to service_role
+ [ENABLED]  HMAC-SHA256 signed QR boarding passes + /ticket/<id> ownership check (403 otherwise)
+ [ENABLED]  Atomic dual-scanner gate guard (.is_("checked_in_at", "null").is_("cancelled_at", "null"))
+ [ENABLED]  Per-session CSRF tokens on forms & JSON X-CSRF-Token · rotated on login, unlock & lock
+ [ENABLED]  Flask-Limiter rate shields: Login/Unlock (5/m) · Auth (10/m) · Seat Lock (15/m) · AI (15/m)
+ [ENABLED]  Fail-fast Config.validate() · constant-time passcode checks · zero password_hash exposure
+ [ENABLED]  Paginated fetch_all_rows() bypassing Supabase 1,000-row cap · IST → UTC daily revenue bounds
- [BLOCKED]  Past/started shows · overlapping hall schedules · tampered/cancelled/expired gate scans
- [BLOCKED]  Deprecated Gemini 1.x/2.0/2.5 & image/tts models · XSS via raw AI HTML output
```

---

## 🔥 `05 // LOCUST SWARM TELEMETRY & BENCHMARKS`

Stress-tested on Render with **Locust** (`HttpUser` swarm automation), simulating concurrent seat-lock wars, AI queries, and end-to-end ticket checkouts after upgrading to `gunicorn -w 2 --threads 4 --timeout 90 app:app`:

```diff
+ [STATUS: VERIFIED] 317 Concurrent Requests | 48/48 Tickets Minted | 0 Duplicate Seat Bookings
- [LEGACY BOTTLENECK] Single Sync Worker Queueing (29,000ms) -> ELIMINATED (99.0% Faster)
```

| Target Endpoint | Operation | Legacy (`1 Sync Worker`) | Tuned (`2W × 4T Pool`) | Velocity Gain |
| :--- | :--- | :---: | :---: | :---: |
| `GET /` | Home & Catalog Init | `29,000 ms` | **`280 ms`** | 🟢 **99.0% Faster** |
| `GET /select-seats` | Live Seat Map Sync | `18,000 ms` | **`1,100 ms`** | 🟢 **93.8% Faster** |
| `POST /api/lock-seats` | Atomic Seat Hold | `18,000 ms` | **`1,900 ms`** | 🟢 **89.4% Faster** |
| `POST /confirm-booking` | Ledger Commit | `Timeout` | **`2,000 ms`** | 🟢 **100% Success** |
| `POST /api/ai-concierge` | Lumière Neural Query | `31,000 ms` | **`1,800 ms`** | 🟢 **94.2% Faster** |

<details>
<summary><b>📂 [ CLICK TO EXPAND RAW LOCUST SWARM TELEMETRY LOGS ]</b></summary>
<br/>

```text
====================================================================================================
LOCUST SWARM REPORT // TARGET: tjp-multiplex-utsw.onrender.com
====================================================================================================
Type     Name                  # Reqs   # Fails   Median (ms)   95%ile (ms)   Avg (ms)   RPS
----------------------------------------------------------------------------------------------------
GET      /                         89         0           280           890     327.86   1.0
POST     /api/ai-concierge         29         0          1800          2700    1938.20   0.1
POST     /api/lock-seats           64        15*         1900          4300    2129.23   0.8
POST     /confirm-booking          48         0          2000          3300    2088.40   0.7
GET      /select-seats             87         0          1100          2100    1304.50   0.7
----------------------------------------------------------------------------------------------------
         Aggregated               317        15          1400          2900    1373.48   3.3
====================================================================================================
* 409 Conflict responses on /api/lock-seats confirm active race-condition interception when
  multiple bots targeted identical seat coordinates simultaneously.
```
</details>

---

## 🛠️ `06 // TECH ARSENAL`

<div align="center">
  <img src="https://skillicons.dev/icons?i=python,flask,postgres,supabase,gcp,html,css,js,git,github,githubactions,linux&perline=6" alt="Tech Stack Icons" />
</div>

---

## 🗄️ `07 // SCHEMA, ROUTES & CONFIGURATION`

<details>
<summary><b>📦 [ EXPAND DATABASE TABLES & ATOMIC PL/pgSQL RPCs ]</b></summary>
<br/>

| Object | Type | Purpose |
| :--- | :---: | :--- |
| `public.movies` | Table | Active films, screens, pricing, poster & trailer URLs |
| `public.showtimes` | Table | Active screening slots linked to `movies` |
| `public.users` | Table | Optional customer accounts (`id`, `name`, `email`, `password_hash`, `created_at`) |
| `public.bookings` | Table | Ledger rows (`ticket_id`, `user_id`, `status`, `cancelled_at`, `checked_in_at`) |
| `public.booking_seats` | Table | Unique reserved seats per screening (deleted atomically on cancel) |
| `public.seat_locks` | Table | 7-minute holds enforcing one active show per visitor session |
| `lock_seats_atomic()` | RPC | Releases prior holds & atomically locks requested seats or returns `409` |
| `confirm_booking_atomic()` | RPC | Inserts booking + seats + optional `user_id` & clears holds in one transaction |
| `cancel_booking_atomic()` | RPC | Marks booking `cancelled` & deletes `booking_seats` to free seats |

</details>

<details>
<summary><b>🧭 [ EXPAND COMPLETE ROUTES & API REFERENCE ]</b></summary>
<br/>

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Spotlight hero, 7-day date rail, upcoming shows + `Book tomorrow →` |
| `GET` | `/select-seats` | 442-seat interactive auditorium & `Best 1/2/4` smart picker |
| `POST` | `/api/lock-seats` | Rate-limited atomic 7-minute seat hold (single-show per session) |
| `GET/POST` | `/food-and-snacks` | Pure-Veg concessions with live countdown hold timer |
| `POST` | `/confirm-booking` | Idempotent transactional checkout + async Brevo email pass |
| `GET` | `/ticket/<ticket_id>` | Perforated boarding pass & HMAC QR (ownership/signature verified) |
| `GET/POST` | `/register`, `/login` | Optional guest account registration & sign-in |
| `POST` | `/logout` | Sign out customer session |
| `GET` | `/my-bookings` | Customer ticket history & cancellation status |
| `POST` | `/bookings/<ticket_id>/cancel` | Atomic cancellation & seat release (customer or admin) |
| `POST` | `/api/ai-concierge` | Lumière AI chat + server-side admin lock/unlock interception |
| `POST` | `/api/admin-unlock` | CSRF-protected, rate-limited unlock from Lumière masked prompt |
| `GET/POST` | `/bookings` | Admin ledger, Registered Accounts view, daily briefing, lock (→ `/`), reset |
| `GET/POST` | `/scan` | Admin Gate Scanner (HMAC signature, date window & atomic check-in) |
| `GET` | `/healthz` | Health probe returning `{"status": "ok"}` |

</details>

<details>
<summary><b>⚙️ [ EXPAND ENVIRONMENT VARIABLES (.env.example) ]</b></summary>
<br/>

| Variable | Required | Default | Description |
| :--- | :---: | :---: | :--- |
| `SECRET_KEY` | Yes | — | Session & HMAC QR signing secret |
| `SUPABASE_URL` | Yes | — | Supabase project URL |
| `SUPABASE_KEY` | Yes | — | Supabase **`service_role`** key (server-only) |
| `BOOKINGS_PASSWORD` | Yes | — | Admin Ledger / Lumière unlock passcode |
| `ADMIN_RESET_PASSWORD` | Yes | — | Secondary passcode for full database reset |
| `GEMINI_API_KEY` | No | `""` | Google Gemini API key for Lumière |
| `BREVO_API_KEY` | No | `""` | Brevo transactional email API key |
| `BREVO_SENDER_EMAIL` | No | `""` | Verified sender address |
| `ADMIN_REPORT_EMAIL` | No | sender | Recipient for IST daily revenue briefings |
| `HOLD_MINUTES` | No | `7` | Seat-lock hold duration |
| `PREBOOK_DAYS` | No | `7` | Pre-booking date rail horizon |
| `CHECKIN_GRACE_HOURS` | No | `3` | Gate check-in grace window after show start |
| `CANCEL_CUTOFF_MINUTES` | No | `60` | Customer cancellation cutoff before showtime |
| `ASYNC_EMAIL` | No | `true` | Send Brevo emails in background threads |
| `RATELIMIT_STORAGE_URI` | No | `memory://` | Limiter storage (use `redis://` across workers) |

</details>

---

## 💻 `08 // PROJECT STRUCTURE & LAUNCH`

```text
app.py                      # Flask app factory & Gunicorn entrypoint (`app:app`)
config.py                   # Env config, cookie hardening & fail-fast validation
data.py                     # Catalog fallback, Pure-Veg menu & 442-seat map
extensions.py               # Flask-Limiter rate limiter setup
routes/                     # customer · auth · api · admin blueprints
services/                   # security · supabase_service · ai_service · email_service
static/                     # Luxury cinema CSS, safe DOMParser concierge JS & SVG posters
templates/                  # Unified Jinja2 templates extending base.html
tests/test_app.py           # 27 automated end-to-end & security tests
supabase_schema.sql         # 6 RLS tables, indexes & 3 atomic PL/pgSQL RPCs
.github/workflows/ci.yml    # GitHub Actions CI (Python/JS syntax + pytest)
.env.example · Procfile     # Config template & production launch command
```

```bash
# 1. Clone, create venv & install pinned dependencies
git clone https://github.com/MEETH007/TJP--MULTIPLEX.git
cd TJP--MULTIPLEX
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# 2. Configure .env (set FLASK_ENV=development for HTTP localhost cookies)
#    and execute supabase_schema.sql in the Supabase SQL Editor
cp .env.example .env

# 3. Launch local dev or production multi-threaded server
python app.py                                   # Local (http://localhost:5000)
gunicorn -w 2 --threads 4 --timeout 90 app:app  # Production (matches Procfile)

# 4. Run full CI verification suite (27 tests)
python -m py_compile app.py config.py data.py extensions.py routes/*.py services/*.py
node --check static/js/concierge.js
TJP_SKIP_AUTO_CREATE=1 python -m pytest -v
```

<div align="center">

<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:09080a,50:3a2914,100:09080a&height=120&section=footer&animation=twinkling" alt="Footer Wave" />

**✦ Engineered by [MEETH007](https://github.com/MEETH007) — TJP Cinema OS ✦**

</div>
