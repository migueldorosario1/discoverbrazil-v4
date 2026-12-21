-- ============================================================================
-- Discover Brazil 2.0 — Community, Travel Forum & Bar Meetups Schema
-- Target: Supabase (PostgreSQL 15+ with PostGIS & Row Level Security)
-- Moderation Architecture: 2-layer moderation (pre-moderation pending -> approved)
-- ============================================================================

create extension if not exists pgcrypto;
create extension if not exists postgis;

-- 1. Traveler Profiles (public-safe display info only; never expose email/phone)
create table if not exists public.traveler_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null check (char_length(display_name) between 2 and 40),
  preferred_lang text not null default 'en' check (preferred_lang in ('pt', 'en')),
  home_city text default '',
  bio text default '' check (char_length(bio) <= 240),
  is_verified_local boolean not null default false,
  is_moderator boolean not null default false,
  created_at timestamptz not null default now()
);

alter table public.traveler_profiles enable row level security;

create policy "Public read traveler profiles"
  on public.traveler_profiles for select
  using (true);

create policy "Users manage own profile"
  on public.traveler_profiles for all
  using (auth.uid() = id)
  with check (auth.uid() = id);

-- 2. Forum Threads & Bar Meetups (by city room)
create table if not exists public.forum_threads (
  id uuid primary key default gen_random_uuid(),
  author_id uuid references public.traveler_profiles(id) on delete set null,
  author_alias text not null check (char_length(author_alias) between 2 and 40),
  city_slug text not null check (
    city_slug in (
      'geral', 'rio-de-janeiro', 'salvador', 'sao-paulo', 'recife-olinda',
      'belo-horizonte', 'belem', 'porto-alegre', 'curitiba', 'florianopolis', 'manaus'
    )
  ),
  category text not null check (category in ('meetup_bar', 'itinerary', 'local_tip', 'safety_ask')),
  lang text not null default 'pt' check (lang in ('pt', 'en')),
  title text not null check (char_length(title) between 6 and 140),
  body text not null check (char_length(body) between 15 and 2000),
  bar_id text default null,
  bar_name text default null,
  meetup_date timestamptz default null,
  location geography(Point, 4326) default null,
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected', 'flagged')),
  moderation_note text default null,
  replies_count integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_forum_threads_city_status_date
  on public.forum_threads (city_slug, status, created_at desc);

create index if not exists idx_forum_threads_category_status
  on public.forum_threads (category, status, created_at desc);

create index if not exists idx_forum_threads_geo
  on public.forum_threads using gist (location);

alter table public.forum_threads enable row level security;

create policy "Public read approved threads"
  on public.forum_threads for select
  using (status = 'approved');

create policy "Anyone can submit pending thread for moderation"
  on public.forum_threads for insert
  with check (status = 'pending');

create policy "Moderators manage all threads"
  on public.forum_threads for update
  using (
    exists (
      select 1 from public.traveler_profiles tp
      where tp.id = auth.uid() and tp.is_moderator = true
    )
  );

-- 3. Thread Replies
create table if not exists public.forum_replies (
  id uuid primary key default gen_random_uuid(),
  thread_id uuid not null references public.forum_threads(id) on delete cascade,
  author_id uuid references public.traveler_profiles(id) on delete set null,
  author_alias text not null check (char_length(author_alias) between 2 and 40),
  lang text not null default 'pt' check (lang in ('pt', 'en')),
  body text not null check (char_length(body) between 4 and 1200),
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected', 'flagged')),
  created_at timestamptz not null default now()
);

create index if not exists idx_forum_replies_thread_status
  on public.forum_replies (thread_id, status, created_at asc);

alter table public.forum_replies enable row level security;

create policy "Public read approved replies"
  on public.forum_replies for select
  using (status = 'approved');

create policy "Anyone can submit pending reply"
  on public.forum_replies for insert
  with check (status = 'pending');

-- 4. Community Moderation Reports (abuse, scam, off-topic)
create table if not exists public.moderation_reports (
  id uuid primary key default gen_random_uuid(),
  target_type text not null check (target_type in ('thread', 'reply')),
  target_id uuid not null,
  reason text not null check (char_length(reason) between 4 and 300),
  created_at timestamptz not null default now()
);

alter table public.moderation_reports enable row level security;

create policy "Anyone can report abusive content"
  on public.moderation_reports for insert
  with check (true);

create policy "Only moderators read reports"
  on public.moderation_reports for select
  using (
    exists (
      select 1 from public.traveler_profiles tp
      where tp.id = auth.uid() and tp.is_moderator = true
    )
  );
