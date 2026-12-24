<div align="center">

<!-- EDITORIAL LUXURY HEADER -->
<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:0a090b,50:181512,100:261f16&height=210&section=header&text=TJP%20CINEMA&fontSize=58&fontColor=d4a853&fontAlignY=38&desc=Private%20Screening%20%26%20Multiplex%20Reservation%20Platform&descAlignY=62&descSize=17&descColor=f4f1ea&animation=fadeIn" alt="TJP Cinema Header" />

<!-- TYPING SUBTITLE -->
<a href="https://tjp-multiplex-utsw.onrender.com">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=18&duration=3000&pause=900&color=D4A853&center=true&vCenter=true&multiline=false&width=760&lines=ATOMIC+POSTGRES+SEAT+HOLDS+%E2%80%A2+ZERO+DOUBLE-BOOKINGS;LUMI%C3%88RE+AI+CONCIERGE+%E2%80%A2+GEMINI+3.5+%2F+3.8+FLASH;HMAC-SIGNED+QR+PASSES+%E2%80%A2+RLS-LOCKED+SUPABASE;442+SCULPTED+SEATS+%E2%80%A2+PRE-BOOKING+%26+CANCELLATIONS" alt="TJP Cinema Highlights" />
</a>

<br/>

<!-- STATUS & STACK BADGES -->
[![Live Demo](https://img.shields.io/badge/LIVE_APP-ONLINE-d4a853?style=for-the-badge&logo=render&logoColor=0a090b&labelColor=0a090b)](https://tjp-multiplex-utsw.onrender.com)
[![Python 3.12](https://img.shields.io/badge/PYTHON-3.12-f4f1ea?style=for-the-badge&logo=python&logoColor=d4a853&labelColor=141214)](https://www.python.org/)
[![Flask 3.1](https://img.shields.io/badge/FLASK-3.1.3-f4f1ea?style=for-the-badge&logo=flask&logoColor=d4a853&labelColor=141214)](https://flask.palletsprojects.com/)
[![Supabase](https://img.shields.io/badge/SUPABASE-POSTGRES_%2B_RLS-3ecf8e?style=for-the-badge&logo=supabase&logoColor=white&labelColor=141214)](https://supabase.com/)
[![Gemini AI](https://img.shields.io/badge/LUMI%C3%88RE-GEMINI_3.5_%2F_3.8-8e75b2?style=for-the-badge&logo=googlegemini&logoColor=white&labelColor=141214)](https://ai.google.dev/)
[![Tests](https://img.shields.io/badge/PYTEST-27_PASSED-a3e635?style=for-the-badge&logo=pytest&logoColor=0a090b&labelColor=141214)](.github/workflows/ci.yml)

<br/>

### Live Screening Portal: [`https://tjp-multiplex-utsw.onrender.com`](https://tjp-multiplex-utsw.onrender.com)
<sub>**Demo booking mode** — all checkout totals are clearly labelled as demo amounts; no real payments are charged.</sub>

</div>

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Key Capabilities](#key-capabilities)
- [Lumière AI Concierge & Stealth Admin Unlock](#lumière-ai-concierge--stealth-admin-unlock)
- [Security & Integrity Model](#security--integrity-model)
- [Database Schema & Atomic RPCs](#database-schema--atomic-rpcs)
- [Routes & API Reference](#routes--api-reference)
- [Performance Benchmarks (Locust)](#performance-benchmarks-locust)
- [Project Structure](#project-structure)
- [Configuration](#configuration)
- [Local Setup & CI](#local-setup--ci)

---

## Overview

**TJP Cinema** is a full-stack boutique multiplex reservation platform engineered with **Flask**, **Supabase Postgres**, **Google Gemini**, and **Brevo**, styled with an editorial obsidian-and-champagne-brass cinema aesthetic (*Instrument Serif*, *Plus Jakarta Sans*, and *JetBrains Mono*).

It takes guests from screening discovery and **7-day pre-booking** through an interactive **442-seat auditorium** with atomic **7-minute seat holds**, **Pure-Veg concessions**, **optional customer accounts with self-service cancellations**, and **HMAC-signed boarding-pass QR tickets** — backed by a stealth, chat-unlocked **Box Office Console** and **atomic Gate Scanner**.

---

## Architecture

```mermaid
flowchart LR
    subgraph CLIENT ["Guest & Staff Clients"]
        G["Guest Browser"]
        S["Staff Scanner / Admin"]
    end

    subgraph APP ["Render Edge · Gunicorn (2W × 4T)"]
        F["Flask App Factory\n(CSRF · Limiter · Logging)"]
        BP["Blueprints\ncustomer · auth · api · admin"]
    end

    subgraph DATA ["Supabase Postgres (RLS Enabled)"]
        DB[("movies · showtimes · users\nbookings · booking_seats · seat_locks")]
        RPC["Atomic PL/pgSQL RPCs\nlock_seats_atomic\nconfirm_booking_atomic\ncancel_booking_atomic"]
    end

    subgraph EXT ["External Services"]
        AI["Google Gemini\n(3.5 / 3.8 Flash)"]
        EM["Brevo Email API\n(Async Thread Dispatch)"]
    end

    G & S -->|HTTPS| F --> BP
    BP -->|service_role only| RPC --> DB
    BP -->|Paginated queries| DB
    BP -->|Sanitized chat| AI
    BP -->|Background thread| EM

    style CLIENT fill:#0a090b,stroke:#d4a853,stroke-width:1.5px,color:#f4f1ea
    style APP fill:#141214,stroke:#d4a853,stroke-width:1.5px,color:#f4f1ea
    style DATA fill:#0a090b,stroke:#3ecf8e,stroke-width:1.5px,color:#f4f1ea
    style EXT fill:#141214,stroke:#8e75b2,stroke-width:1.5px,color:#f4f1ea
```

---

## Key Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Editorial Cinema UI &amp; Pre-Booking</h3>
      <ul>
        <li>Obsidian, velvet, ivory &amp; champagne-brass design system with film-grain ambience and spotlight hero.</li>
        <li><strong>7-day date rail</strong> (<code>?date=YYYY-MM-DD</code>) for real pre-booking with IST timezone validation.</li>
        <li>Past/started showtimes are automatically <strong>hidden</strong> on the home screen, showing a clickable <strong>Book tomorrow →</strong> link when today's screenings end.</li>
        <li>Non-overlapping screen schedules (≥195 min gaps) and trailer modal previews.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Interactive 442-Seat Auditorium</h3>
      <ul>
        <li>Sculpted armchair layout across <strong>Elite</strong> and <strong>Classic</strong> tiers with highlighted <strong>Prime Center</strong> sightlines (Rows L–I) and fixed Row <code>I</code> inventory.</li>
        <li>One-click <strong>Best 1 / 2 / 4</strong> smart seat picker, live hover tooltips, and floating checkout dock.</li>
        <li>True mobile centering using layout width (<code>offsetWidth</code> vs <code>clientWidth</code>).</li>
        <li>Single-show session hold: locking a new screening automatically releases your previous hold.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Accounts, Concessions &amp; Cancellations</h3>
      <ul>
        <li>Optional guest accounts (<code>/register</code>, <code>/login</code>, <code>/my-bookings</code>) — guests can also book without signing in.</li>
        <li>Pure-Veg concession ordering (<code>/food-and-snacks</code>) with idempotent confirmation tokens so double-clicking <em>Confirm</em> never duplicates or errors.</li>
        <li>Self-service and admin cancellations (<code>cancel_booking_atomic</code>) respecting <code>CANCEL_CUTOFF_MINUTES</code> (default <code>60</code> min) that atomically delete <code>booking_seats</code> to release seats back to the hall.</li>
        <li>Async Brevo email dispatch for booking passes, cancellations, and IST daily briefings.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Box Office Ledger &amp; Gate Scanner</h3>
      <ul>
        <li><code>Admin</code> &amp; <code>Gate Scanner</code> links are <strong>hidden from the public navbar</strong> until unlocked for the session.</li>
        <li>Live Supabase ledger with pagination past the 1,000-row API cap — cancelled bookings are excluded from active KPIs and revenue reports.</li>
        <li>Read-only <strong>Registered Accounts</strong> directory (name, email, join date, active/total bookings — never exposes <code>password_hash</code>).</li>
        <li>Atomic gate check-in validates <strong>HMAC QR signature</strong>, <strong>screening date/time grace window</strong> (<code>CHECKIN_GRACE_HOURS=3</code>), <strong>cancelled status</strong>, and blocks simultaneous dual-scanner admissions.</li>
      </ul>
    </td>
  </tr>
</table>

---

## Lumière AI Concierge & Stealth Admin Unlock

**Lumière** is the built-in cinema concierge backed by Google Gemini, with built-in resilience and strict server-side safety:

- **Modern Gemini Model Discovery:** Prioritizes `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-3.7-flash`, and `gemini-3.5-flash`, filtering out deprecated `1.x` / `2.0` / `2.5` prefixes and non-chat models (`image`, `tts`, `audio`, `embed`, `veo`, etc.). Working models are promoted to the front of the candidate list to eliminate repeated fallback warnings.
- **Live Schedule Context:** Only upcoming showtimes and live remaining seat counts are passed to Gemini; films with no remaining shows today are reported cleanly as `No remaining shows today`.
- **XSS-Safe Rendering:** AI replies are HTML-escaped server-side (`sanitize_ai_reply`) and parsed through an allowlist `DOMParser` in [`concierge.js`](static/js/concierge.js) — zero `innerHTML` injection.
- **Whole-Word Fallback:** Deterministic fallback when Gemini is unavailable matches whole words only (`\b(hi|hello|hey|greetings)\b`), so `"which movie is this?"` never triggers a greeting.
- **Stealth Admin Unlock & Lock:**
  - Asking Lumière naturally for admin access (e.g., `"admin"`, `"please open admin"`, `"can I access the admin panel?"`, `"box office"`) is intercepted **server-side before calling Gemini**.
  - Renders an inline **masked password input** (`<input type="password">`) that posts directly to `POST /api/admin-unlock` — the passcode is **never sent to Gemini** and never saved in chat history.
  - Asking `"lock admin"`, `"please lock admin panel"`, or `"exit admin"` locks the session, rotates the CSRF token, hides the navbar links, and returns to `/`.

---

## Security & Integrity Model

| Layer | Protection |
| :--- | :--- |
| **Database Access** | **Row Level Security (RLS)** enabled across all tables; anonymous/authenticated direct access blocked; RPCs executable by `service_role` only. |
| **Race Conditions** | Postgres RPCs (`lock_seats_atomic`, `confirm_booking_atomic`, `cancel_booking_atomic`) + atomic conditional check-in (`.is_("checked_in_at", "null").is_("cancelled_at", "null")`). |
| **Ticket Privacy** | `/ticket/<id>` requires session ownership, logged-in account ownership, admin session, or a valid **HMAC-SHA256** `?sig=` parameter (`403` otherwise). |
| **CSRF & Cookies** | Per-session CSRF tokens verified on all state-changing routes (including JSON `X-CSRF-Token`), rotated on login/unlock/lock, `HttpOnly`, `SameSite=Lax`, `Secure` in production. |
| **Rate Limiting** | `Flask-Limiter` guards admin unlock/login (`5/min`), customer auth (`10/min`), seat locking (`15/min`), and AI concierge (`15/min`). |
| **Secrets & Auth** | Fail-fast `Config.validate()` rejects missing/default secrets; constant-time password comparison; `password_hash` excluded from all admin queries and templates. |
| **Reporting Accuracy** | `fetch_all_rows()` paginates beyond Supabase's 1,000-row cap; daily revenue reports compute exact **IST → UTC** day bounds and exclude cancelled bookings. |

---

## Database Schema & Atomic RPCs

Apply [`supabase_schema.sql`](supabase_schema.sql) in the **Supabase SQL Editor** to provision everything with RLS enabled:

| Table | Purpose |
| :--- | :--- |
| `public.movies` | Active film catalog, screen assignment, pricing, poster & trailer URLs |
| `public.showtimes` | Active showtime slots linked to `movies` |
| `public.users` | Optional registered customer accounts (`id`, `name`, `email`, `password_hash`, `created_at`) |
| `public.bookings` | Booking ledger (`ticket_id`, `user_id`, `status`, `cancelled_at`, `checked_in_at`, totals) |
| `public.booking_seats` | Normalized reserved seats enforcing uniqueness per screening (deleted on cancel to release seats) |
| `public.seat_locks` | Time-bound `7`-minute holds enforcing single-show locks per visitor session |

**PL/pgSQL RPCs** (`service_role` only):
- `lock_seats_atomic(...)` — clears visitor's previous show holds and atomically reserves requested seats or returns conflicts (`HTTP 409`).
- `confirm_booking_atomic(...)` — creates booking, inserts `booking_seats`, attaches optional `user_id`, and releases locks in one transaction.
- `cancel_booking_atomic(...)` — checks ownership/status/check-in state, marks booking `cancelled`, and deletes `booking_seats`.

---

## Routes & API Reference

| Method | Route | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Spotlight hero, 7-day date rail, upcoming showtimes (hides started shows) |
| `GET` | `/select-seats` | Interactive 442-seat auditorium with live holds & smart seat picker |
| `POST` | `/api/lock-seats` | Rate-limited atomic 7-min seat hold (releases prior show hold) |
| `GET/POST` | `/food-and-snacks` | Optional Pure-Veg concession pairing with live hold timer |
| `POST` | `/confirm-booking` | Idempotent transactional checkout + async email pass dispatch |
| `GET` | `/ticket/<ticket_id>` | Perforated boarding pass & HMAC-signed QR code (ownership-checked) |
| `GET/POST` | `/register`, `/login` | Optional customer account creation & sign-in |
| `POST` | `/logout` | Sign out customer session |
| `GET` | `/my-bookings` | Customer booking history & cancellation eligibility |
| `POST` | `/bookings/<ticket_id>/cancel` | Atomic booking cancellation & seat release (customer or admin) |
| `POST` | `/api/ai-concierge` | Lumière AI concierge + server-side admin lock/unlock interception |
| `POST` | `/api/admin-unlock` | CSRF-protected, rate-limited admin unlock from Lumière masked prompt |
| `GET/POST` | `/bookings` | Admin ledger, Registered Accounts directory, daily briefing, lock (redirects to `/`), reset |
| `GET/POST` | `/scan` | Admin-only Gate Scanner with QR signature, date window & atomic check-in |
| `GET` | `/healthz` | Lightweight health probe (`{"status": "ok"}`) |

---

## Performance Benchmarks (Locust)

Stress-tested on Render with **Locust** (`HttpUser` swarm simulation) across concurrent seat-lock races, AI queries, and end-to-end checkouts after upgrading to `gunicorn -w 2 --threads 4 --timeout 90 app:app`:

| Endpoint | Operation | Legacy (`1 Sync Worker`) | Tuned (`2W × 4T Pool`) | Improvement |
| :--- | :--- | :---: | :---: | :---: |
| `GET /` | Home & Catalog | `29,000 ms` | **`280 ms`** | **99.0% faster** |
| `GET /select-seats` | Live Seat Map Sync | `18,000 ms` | **`1,100 ms`** | **93.8% faster** |
| `POST /api/lock-seats` | Atomic Seat Hold | `18,000 ms` | **`1,900 ms`** | **89.4% faster** |
| `POST /confirm-booking` | Booking Commit | `Timeout` | **`2,000 ms`** | **100% success** |
| `POST /api/ai-concierge` | Lumière Query | `31,000 ms` | **`1,800 ms`** | **94.2% faster** |

<details>
<summary><b>Raw Locust Swarm Telemetry (317 Requests · 48/48 Tickets · 0 Duplicate Seats)</b></summary>

```text
Type     Name                  # Reqs   # Fails   Median (ms)   95%ile (ms)   Avg (ms)   RPS
------------------------------------------------------------------------------------------------
GET      /                         89         0           280           890     327.86   1.0
POST     /api/ai-concierge         29         0          1800          2700    1938.20   0.1
POST     /api/lock-seats           64        15*         1900          4300    2129.23   0.8
POST     /confirm-booking          48         0          2000          3300    2088.40   0.7
GET      /select-seats             87         0          1100          2100    1304.50   0.7
------------------------------------------------------------------------------------------------
         Aggregated               317        15          1400          2900    1373.48   3.3

* 409 Conflict responses on /api/lock-seats confirm active race-condition interception when
  multiple bots targeted identical seats simultaneously.
```
</details>

---

## Project Structure

```text
app.py                      # Flask app factory & Gunicorn entrypoint (`app:app`)
config.py                   # Environment config, cookie security, fail-fast validation
data.py                     # Movie catalog fallback, Pure-Veg menu, 442-seat map & time helpers
extensions.py               # Flask-Limiter setup
routes/
  customer.py               # Home, seat selection, food, checkout, ticket pass
  auth.py                   # Register, login, logout, my-bookings, cancellations
  api.py                    # /healthz, /api/lock-seats, /api/ai-concierge, /api/admin-unlock
  admin.py                  # /bookings ledger + Registered Accounts, /scan gate scanner
services/
  security.py               # CSRF tokens, constant-time compare, HMAC QR pass signing
  supabase_service.py       # Paginated queries, atomic RPC wrappers, user helpers
  ai_service.py             # Gemini 3.5/3.8 discovery, sanitization, fallback matching
  email_service.py          # Async Brevo HTML passes, cancellation emails, IST daily reports
static/
  css/app.css               # Obsidian & champagne-brass cinema design system
  js/concierge.js           # Safe DOMParser renderer & inline masked admin unlock prompt
  posters/                  # Fallback vector poster assets
templates/                  # Unified Jinja2 templates extending base.html
tests/test_app.py           # 27 automated end-to-end & security tests
supabase_schema.sql         # Tables, RLS policies, indexes, & atomic PL/pgSQL RPCs
.github/workflows/ci.yml    # GitHub Actions CI (Python/JS syntax checks + pytest)
.env.example                # Environment variable template
Procfile                    # Production Gunicorn launch command
```

---

## Configuration

Copy `.env.example` to `.env` for local runs (set `FLASK_ENV=development` so cookies work over `http://localhost`):

| Variable | Required | Default | Description |
| :--- | :---: | :---: | :--- |
| `SECRET_KEY` | Yes | — | Flask session & HMAC QR signing key (must not use legacy default) |
| `SUPABASE_URL` | Yes | — | Supabase project URL |
| `SUPABASE_KEY` | Yes | — | Supabase **`service_role`** key (keep server-side only) |
| `BOOKINGS_PASSWORD` | Yes | — | Admin Ledger / Lumière unlock passcode |
| `ADMIN_RESET_PASSWORD` | Yes | — | Secondary passcode for full ledger reset |
| `GEMINI_API_KEY` | No | `""` | Google Gemini API key for Lumière concierge |
| `BREVO_API_KEY` | No | `""` | Brevo transactional email API key |
| `BREVO_SENDER_EMAIL` | No | `""` | Verified Brevo sender email address |
| `ADMIN_REPORT_EMAIL` | No | sender | Recipient for daily IST revenue briefings |
| `HOLD_MINUTES` | No | `7` | Seat-lock hold duration |
| `PREBOOK_DAYS` | No | `7` | Number of days offered in the pre-booking rail |
| `CHECKIN_GRACE_HOURS` | No | `3` | Gate check-in grace window after show start |
| `CANCEL_CUTOFF_MINUTES` | No | `60` | Customer self-cancellation cutoff before showtime |
| `ASYNC_EMAIL` | No | `true` | Send Brevo emails in background threads |
| `RATELIMIT_STORAGE_URI` | No | `memory://` | Limiter backend (use `redis://...` across multiple workers) |
| `RATELIMIT_LOGIN` | No | `5 per minute` | Limit for `/bookings` auth and `/api/admin-unlock` |
| `RATELIMIT_AUTH` | No | `10 per minute` | Limit for `/register` and `/login` |
| `RATELIMIT_LOCK_SEATS` | No | `15 per minute` | Limit for `/api/lock-seats` |
| `RATELIMIT_AI` | No | `15 per minute` | Limit for `/api/ai-concierge` |

---

## Local Setup & CI

```bash
# 1. Clone and create virtual environment
git clone https://github.com/MEETH007/TJP--MULTIPLEX.git
cd TJP--MULTIPLEX
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 2. Install pinned dependencies
pip install -r requirements.txt -r requirements-dev.txt

# 3. Configure environment & database
cp .env.example .env        # fill in required secrets
# Then run supabase_schema.sql in the Supabase SQL Editor

# 4. Run development server (http://localhost:5000)
python app.py

# 5. Run production WSGI server (matches Procfile)
gunicorn -w 2 --threads 4 --timeout 90 app:app
```

### Verification Suite (Mirrors GitHub Actions CI)

```bash
python -m py_compile app.py config.py data.py extensions.py routes/*.py services/*.py
node --check static/js/concierge.js
TJP_SKIP_AUTO_CREATE=1 python -m pytest -v
```

---

<div align="center">

<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:261f16,50:181512,100:0a090b&height=110&section=footer" alt="Footer Wave" />

**Engineered by [MEETH007](https://github.com/MEETH007) — TJP Cinema**

</div>
