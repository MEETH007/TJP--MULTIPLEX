-- TJP Multiplex OS — Supabase Postgres Schema, RLS, & Atomic RPCs
-- Safe & idempotent: run this in Supabase SQL Editor on a fresh or existing project.

-- 1. Optional movie & showtime catalog tables (app falls back to data.py if empty)
create table if not exists public.movies (
    id integer primary key,
    title text not null,
    screen text not null,
    price numeric(10, 2) not null,
    duration_minutes integer not null default 180,
    poster_url text,
    trailer_url text,
    is_active boolean not null default true,
    created_at timestamptz not null default now()
);

create table if not exists public.showtimes (
    id bigserial primary key,
    movie_id integer not null references public.movies (id) on delete cascade,
    show_time text not null,
    is_active boolean not null default true,
    constraint uq_showtimes_movie_time unique (movie_id, show_time)
);

-- 2. Customer accounts table
create table if not exists public.users (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    email text unique not null,
    password_hash text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_users_email
    on public.users (email);

-- 3. Confirmed bookings ledger
create table if not exists public.bookings (
    ticket_id text primary key,
    name text not null,
    email text,
    movie_id integer not null,
    movie text not null,
    show_date date not null,
    show_time text not null,
    seats text not null,
    ticket_total numeric(10, 2) not null default 0,
    food_total numeric(10, 2) not null default 0,
    total_price numeric(10, 2) not null default 0,
    created_at timestamptz not null default now(),
    checked_in_at timestamptz,
    user_id uuid references public.users (id) on delete set null,
    cancelled_at timestamptz,
    status text not null default 'confirmed'
);

-- Additive columns for existing databases created before accounts/cancellations
alter table public.bookings
    add column if not exists user_id uuid references public.users (id) on delete set null;
alter table public.bookings
    add column if not exists cancelled_at timestamptz;
alter table public.bookings
    add column if not exists status text not null default 'confirmed';

do $$
begin
    if not exists (
        select 1 from pg_constraint
        where conname = 'chk_bookings_status'
          and conrelid = 'public.bookings'::regclass
    ) then
        alter table public.bookings
            add constraint chk_bookings_status check (status in ('confirmed', 'cancelled'));
    end if;
end $$;

create index if not exists idx_bookings_created_at
    on public.bookings (created_at desc);

create index if not exists idx_bookings_user_id
    on public.bookings (user_id, created_at desc);

-- 4. Permanent per-seat bookings (unique constraint prevents double bookings)
create table if not exists public.booking_seats (
    id bigserial primary key,
    ticket_id text not null references public.bookings (ticket_id) on delete cascade,
    movie_id integer not null,
    show_date date not null,
    show_time text not null,
    seat_code text not null,
    created_at timestamptz not null default now(),
    constraint uq_booking_seats_show_seat unique (movie_id, show_date, show_time, seat_code)
);

create index if not exists idx_booking_seats_lookup
    on public.booking_seats (movie_id, show_date, show_time);

-- 5. Temporary time-bound seat locks
create table if not exists public.seat_locks (
    id bigserial primary key,
    movie_id integer not null,
    movie_title text,
    show_date date not null,
    show_time text not null,
    seat_code text not null,
    session_id text not null,
    expires_at timestamptz not null,
    created_at timestamptz not null default now(),
    constraint uq_seat_locks_show_seat unique (movie_id, show_date, show_time, seat_code)
);

-- Compatibility patches for older seat_locks schemas
alter table public.seat_locks
    add column if not exists movie_title text;

do $$
begin
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public'
          and table_name = 'seat_locks'
          and column_name = 'movie'
          and is_nullable = 'NO'
    ) then
        alter table public.seat_locks alter column movie drop not null;
    end if;
end $$;

create index if not exists idx_seat_locks_expiry
    on public.seat_locks (movie_id, show_date, show_time, expires_at);

create index if not exists idx_seat_locks_session
    on public.seat_locks (session_id);

-- ---------------------------------------------------------------------------
-- 6. Row Level Security (CRITICAL)
-- Deny all direct access from anon/authenticated client keys.
-- The Flask backend connects with the server-only SUPABASE service_role key.
-- ---------------------------------------------------------------------------
alter table public.movies enable row level security;
alter table public.showtimes enable row level security;
alter table public.users enable row level security;
alter table public.bookings enable row level security;
alter table public.booking_seats enable row level security;
alter table public.seat_locks enable row level security;

revoke all on table public.movies from anon, authenticated;
revoke all on table public.showtimes from anon, authenticated;
revoke all on table public.users from anon, authenticated;
revoke all on table public.bookings from anon, authenticated;
revoke all on table public.booking_seats from anon, authenticated;
revoke all on table public.seat_locks from anon, authenticated;

-- Also lock down legacy public.seats table if present
do $$
begin
    if exists (
        select 1 from information_schema.tables
        where table_schema = 'public' and table_name = 'seats'
    ) then
        execute 'alter table public.seats enable row level security';
        execute 'revoke all on table public.seats from anon, authenticated';
    end if;
end $$;

-- ---------------------------------------------------------------------------
-- 7. Atomic seat-locking RPC called by POST /api/lock-seats
--    Releases any previous locks held by this session across ALL shows.
-- ---------------------------------------------------------------------------
create or replace function public.lock_seats_atomic(
    p_movie_id integer,
    p_movie_title text,
    p_show_date date,
    p_show_time text,
    p_session_id text,
    p_seats text[],
    p_ttl_minutes integer default 7
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_conflicts text[];
    v_existing_expiry timestamptz;
    v_expires_at timestamptz := now() + make_interval(mins => p_ttl_minutes);
    v_seat text;
begin
    perform pg_advisory_xact_lock(
        hashtext(p_movie_id::text || '|' || p_show_date::text || '|' || p_show_time)
    );

    delete from public.seat_locks
    where movie_id = p_movie_id
      and show_date = p_show_date
      and show_time = p_show_time
      and expires_at <= now();

    select array_agg(bs.seat_code order by bs.seat_code)
    into v_conflicts
    from public.booking_seats bs
    where bs.movie_id = p_movie_id
      and bs.show_date = p_show_date
      and bs.show_time = p_show_time
      and bs.seat_code = any(p_seats);

    if v_conflicts is not null and array_length(v_conflicts, 1) > 0 then
        return jsonb_build_object('status', 'conflict', 'seats', v_conflicts);
    end if;

    select array_agg(sl.seat_code order by sl.seat_code)
    into v_conflicts
    from public.seat_locks sl
    where sl.movie_id = p_movie_id
      and sl.show_date = p_show_date
      and sl.show_time = p_show_time
      and sl.expires_at > now()
      and sl.session_id <> p_session_id
      and sl.seat_code = any(p_seats);

    if v_conflicts is not null and array_length(v_conflicts, 1) > 0 then
        return jsonb_build_object('status', 'conflict', 'seats', v_conflicts);
    end if;

    -- Preserve active unexpired hold timer so re-locking cannot extend a hold indefinitely
    select min(sl.expires_at)
    into v_existing_expiry
    from public.seat_locks sl
    where sl.session_id = p_session_id
      and sl.expires_at > now();

    if v_existing_expiry is not null then
        v_expires_at := least(v_expires_at, v_existing_expiry);
    end if;

    delete from public.seat_locks
    where session_id = p_session_id;

    foreach v_seat in array p_seats loop
        insert into public.seat_locks (
            movie_id, movie_title, show_date, show_time, seat_code, session_id, expires_at
        ) values (
            p_movie_id, p_movie_title, p_show_date, p_show_time, v_seat, p_session_id, v_expires_at
        )
        on conflict (movie_id, show_date, show_time, seat_code)
        do update set
            session_id = excluded.session_id,
            expires_at = excluded.expires_at;
    end loop;

    return jsonb_build_object('status', 'ok', 'seats', p_seats, 'expires_at', v_expires_at);
end;
$$;

-- ---------------------------------------------------------------------------
-- 8. Atomic checkout RPC (links optional p_user_id)
-- ---------------------------------------------------------------------------
drop function if exists public.confirm_booking_atomic(
    text, text, text, integer, text, date, text, text, text[], numeric, numeric, numeric
);

create or replace function public.confirm_booking_atomic(
    p_ticket_id text,
    p_name text,
    p_email text,
    p_movie_id integer,
    p_movie text,
    p_show_date date,
    p_show_time text,
    p_session_id text,
    p_seats text[],
    p_ticket_total numeric,
    p_food_total numeric,
    p_total_price numeric,
    p_user_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_held_count integer;
    v_seat text;
begin
    perform pg_advisory_xact_lock(
        hashtext(p_movie_id::text || '|' || p_show_date::text || '|' || p_show_time)
    );

    select count(distinct seat_code)
    into v_held_count
    from public.seat_locks
    where movie_id = p_movie_id
      and show_date = p_show_date
      and show_time = p_show_time
      and session_id = p_session_id
      and expires_at > now()
      and seat_code = any(p_seats);

    if v_held_count <> array_length(p_seats, 1) then
        return jsonb_build_object('status', 'lock_expired');
    end if;

    insert into public.bookings (
        ticket_id, name, email, movie_id, movie, show_date, show_time,
        seats, ticket_total, food_total, total_price, created_at, user_id, status
    ) values (
        p_ticket_id, p_name, p_email, p_movie_id, p_movie, p_show_date, p_show_time,
        array_to_string(p_seats, ','), p_ticket_total, p_food_total, p_total_price, now(), p_user_id, 'confirmed'
    );

    foreach v_seat in array p_seats loop
        insert into public.booking_seats (
            ticket_id, movie_id, show_date, show_time, seat_code
        ) values (
            p_ticket_id, p_movie_id, p_show_date, p_show_time, v_seat
        );
    end loop;

    delete from public.seat_locks
    where movie_id = p_movie_id
      and show_date = p_show_date
      and show_time = p_show_time
      and session_id = p_session_id;

    return jsonb_build_object('status', 'ok', 'ticket_id', p_ticket_id);
exception
    when unique_violation then
        raise;
end;
$$;

-- ---------------------------------------------------------------------------
-- 9. Atomic cancellation RPC: marks booking cancelled & frees booking_seats
--    Pass p_user_id = null only for authorized admin cancellations.
-- ---------------------------------------------------------------------------
create or replace function public.cancel_booking_atomic(
    p_ticket_id text,
    p_user_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_booking public.bookings%rowtype;
begin
    select * into v_booking
    from public.bookings
    where ticket_id = p_ticket_id
    for update;

    if not found then
        return jsonb_build_object('status', 'not_found');
    end if;

    if p_user_id is not null and (v_booking.user_id is null or v_booking.user_id <> p_user_id) then
        return jsonb_build_object('status', 'forbidden');
    end if;

    if v_booking.cancelled_at is not null or v_booking.status = 'cancelled' then
        return jsonb_build_object('status', 'already_cancelled');
    end if;

    if v_booking.checked_in_at is not null then
        return jsonb_build_object('status', 'already_checked_in');
    end if;

    update public.bookings
    set cancelled_at = now(),
        status = 'cancelled'
    where ticket_id = p_ticket_id;

    delete from public.booking_seats
    where ticket_id = p_ticket_id;

    return jsonb_build_object(
        'status', 'ok',
        'ticket_id', p_ticket_id,
        'cancelled_at', now()
    );
end;
$$;

-- Restrict RPC execution strictly to the backend service_role
revoke execute on function public.lock_seats_atomic(integer, text, date, text, text, text[], integer)
    from public, anon, authenticated;
grant execute on function public.lock_seats_atomic(integer, text, date, text, text, text[], integer)
    to service_role;

revoke execute on function public.confirm_booking_atomic(text, text, text, integer, text, date, text, text, text[], numeric, numeric, numeric, uuid)
    from public, anon, authenticated;
grant execute on function public.confirm_booking_atomic(text, text, text, integer, text, date, text, text, text[], numeric, numeric, numeric, uuid)
    to service_role;

revoke execute on function public.cancel_booking_atomic(text, uuid)
    from public, anon, authenticated;
grant execute on function public.cancel_booking_atomic(text, uuid)
    to service_role;
