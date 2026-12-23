-- AI Training Plan Tracker
-- Supabase / Postgres schema matching the local SQLite MVP.
-- Apply in the Supabase SQL editor or with the Supabase CLI.
-- Tables live in public, so RLS is enabled and policies are scoped to auth.uid().

create extension if not exists pgcrypto;

create table if not exists public.plans (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  name text not null,
  sport text not null,
  goal text not null,
  description text not null default '',
  start_date date not null,
  weeks integer not null check (weeks > 0),
  status text not null default 'planned' check (status in ('planned', 'active', 'completed', 'archived')),
  created_at timestamptz not null default now()
);

create table if not exists public.workouts (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  plan_id bigint not null references public.plans (id) on delete cascade,
  scheduled_date date not null,
  week_number integer not null check (week_number > 0),
  title text not null,
  workout_type text not null check (workout_type in ('run', 'trail', 'hike', 'strength', 'mobility', 'rest')),
  intensity text not null check (intensity in ('rest', 'recovery', 'easy', 'moderate', 'hard', 'peak')),
  duration_min integer not null default 0 check (duration_min >= 0),
  distance_km numeric(6, 2),
  elevation_m integer,
  description text not null default '',
  status text not null default 'scheduled' check (status in ('scheduled', 'completed', 'missed', 'skipped')),
  original_title text,
  original_intensity text,
  original_duration_min integer,
  original_distance_km numeric(6, 2),
  adapted boolean not null default false,
  adaptation_reason text,
  created_at timestamptz not null default now()
);

create table if not exists public.workout_logs (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  workout_id bigint not null unique references public.workouts (id) on delete cascade,
  completed_at timestamptz not null default now(),
  actual_duration_min integer check (actual_duration_min is null or actual_duration_min >= 0),
  actual_distance_km numeric(6, 2),
  actual_elevation_m integer,
  rpe integer check (rpe is null or (rpe >= 1 and rpe <= 10)),
  notes text not null default ''
);

create table if not exists public.checkins (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  checkin_date date not null,
  sleep_hours numeric(4, 2) not null check (sleep_hours >= 0 and sleep_hours <= 16),
  sleep_quality integer not null check (sleep_quality between 1 and 5),
  soreness integer not null check (soreness between 0 and 10),
  fatigue integer not null check (fatigue between 0 and 10),
  energy integer not null check (energy between 0 and 10),
  mood integer not null check (mood between 1 and 10),
  notes text not null default '',
  readiness_score integer not null check (readiness_score between 0 and 100),
  created_at timestamptz not null default now(),
  unique (user_id, checkin_date)
);

create table if not exists public.adaptations (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  workout_id bigint references public.workouts (id) on delete set null,
  created_at timestamptz not null default now(),
  trigger text not null,
  summary text not null
);

create table if not exists public.coach_messages (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  source text not null check (source in ('user', 'rules', 'llm')),
  created_at timestamptz not null default now()
);

create table if not exists public.settings (
  user_id uuid not null references auth.users (id) on delete cascade,
  key text not null,
  value text not null,
  primary key (user_id, key)
);

create index if not exists plans_user_id_idx on public.plans (user_id);
create index if not exists workouts_user_id_idx on public.workouts (user_id);
create index if not exists workouts_plan_id_idx on public.workouts (plan_id);
create index if not exists workouts_scheduled_date_idx on public.workouts (scheduled_date);
create index if not exists workouts_status_idx on public.workouts (status);
create index if not exists workout_logs_user_id_idx on public.workout_logs (user_id);
create index if not exists workout_logs_workout_id_idx on public.workout_logs (workout_id);
create index if not exists checkins_user_id_idx on public.checkins (user_id);
create index if not exists checkins_checkin_date_idx on public.checkins (checkin_date);
create index if not exists adaptations_user_id_idx on public.adaptations (user_id);
create index if not exists adaptations_workout_id_idx on public.adaptations (workout_id);
create index if not exists coach_messages_user_id_idx on public.coach_messages (user_id);

alter table public.plans enable row level security;
alter table public.workouts enable row level security;
alter table public.workout_logs enable row level security;
alter table public.checkins enable row level security;
alter table public.adaptations enable row level security;
alter table public.coach_messages enable row level security;
alter table public.settings enable row level security;

create policy plans_owner_select on public.plans
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy plans_owner_insert on public.plans
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy plans_owner_update on public.plans
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy plans_owner_delete on public.plans
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy workouts_owner_select on public.workouts
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy workouts_owner_insert on public.workouts
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy workouts_owner_update on public.workouts
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy workouts_owner_delete on public.workouts
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy workout_logs_owner_select on public.workout_logs
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy workout_logs_owner_insert on public.workout_logs
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy workout_logs_owner_update on public.workout_logs
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy workout_logs_owner_delete on public.workout_logs
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy checkins_owner_select on public.checkins
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy checkins_owner_insert on public.checkins
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy checkins_owner_update on public.checkins
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy checkins_owner_delete on public.checkins
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy adaptations_owner_select on public.adaptations
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy adaptations_owner_insert on public.adaptations
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy adaptations_owner_update on public.adaptations
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy adaptations_owner_delete on public.adaptations
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy coach_messages_owner_select on public.coach_messages
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy coach_messages_owner_insert on public.coach_messages
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy coach_messages_owner_update on public.coach_messages
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy coach_messages_owner_delete on public.coach_messages
  for delete to authenticated
  using ((select auth.uid()) = user_id);

create policy settings_owner_select on public.settings
  for select to authenticated
  using ((select auth.uid()) = user_id);
create policy settings_owner_insert on public.settings
  for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy settings_owner_update on public.settings
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy settings_owner_delete on public.settings
  for delete to authenticated
  using ((select auth.uid()) = user_id);

grant usage on schema public to authenticated;
grant select, insert, update, delete on public.plans to authenticated;
grant select, insert, update, delete on public.workouts to authenticated;
grant select, insert, update, delete on public.workout_logs to authenticated;
grant select, insert, update, delete on public.checkins to authenticated;
grant select, insert, update, delete on public.adaptations to authenticated;
grant select, insert, update, delete on public.coach_messages to authenticated;
grant select, insert, update, delete on public.settings to authenticated;
grant usage, select on all sequences in schema public to authenticated;
