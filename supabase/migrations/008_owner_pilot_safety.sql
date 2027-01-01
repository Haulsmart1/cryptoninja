-- Owner-only pilot safety tables. Default kill switch is stopped.
-- Do not apply this to production from this candidate.

create table if not exists public.engine_kill_switch (
  id text primary key default 'house',
  stopped boolean not null default true,
  reason text not null default 'Default stopped.',
  updated_at timestamptz not null default now()
);

insert into public.engine_kill_switch (id, stopped, reason)
values ('house', true, 'Default stopped.')
on conflict (id) do nothing;

create table if not exists public.order_intents (
  intent_id text primary key,
  client_order_id text not null unique,
  product_id text not null,
  side text not null,
  status text not null,
  payload jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.engine_audit_log (
  id uuid primary key default gen_random_uuid(),
  action text not null,
  metadata jsonb not null default '{}',
  created_at timestamptz not null default now()
);

create table if not exists public.engine_daily_risk (
  day date primary key,
  loss_gbp numeric not null default 0,
  updated_at timestamptz not null default now()
);

alter table public.engine_kill_switch enable row level security;
alter table public.order_intents enable row level security;
alter table public.engine_audit_log enable row level security;
alter table public.engine_daily_risk enable row level security;
