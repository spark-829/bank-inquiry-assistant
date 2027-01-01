-- Bank Inquiry Assistant: tables for the first version (M1 to M3).
-- Everything lives in its own schema, which is not exposed on the Supabase API.
-- Safe to run more than once.

create schema if not exists inquiry;
revoke all on schema inquiry from public;

-- Made-up bank customers and their transactions.
create table if not exists inquiry.customers (
  id          integer primary key,
  full_name   text not null,
  email       text not null unique
);

create table if not exists inquiry.transactions (
  ref         text primary key check (ref ~ '^TXN-[A-Z0-9]{8}$'),
  customer_id integer not null references inquiry.customers (id),
  type        text not null check (type in ('transfer', 'bill_payment', 'card_payment', 'cash_in', 'withdrawal')),
  amount      numeric(12, 2) not null check (amount > 0),
  fee         numeric(12, 2) not null default 0 check (fee >= 0),
  currency    text not null default 'PHP',
  status      text not null check (status in ('completed', 'pending', 'failed', 'reversed')),
  created_at  timestamptz not null
);
create index if not exists transactions_customer_idx on inquiry.transactions (customer_id);

-- One row per customer message. Only the text with secrets hidden is stored.
create table if not exists inquiry.messages (
  id                uuid primary key default gen_random_uuid(),
  dedupe_key        text not null,
  channel           text not null,
  sender_name       text not null,
  sender_email      text not null,
  body_redacted     text not null,
  hidden            jsonb not null default '{}',
  status            text not null default 'received'
                    check (status in ('received', 'triaged', 'waiting', 'approved', 'rejected', 'saved')),
  sort_expires_at   timestamptz,
  ask_expires_at    timestamptz,
  times_asked       integer not null default 0,
  save_failures     integer not null default 0,
  next_save_at      timestamptz,
  created_at        timestamptz not null default now()
);
create index if not exists messages_dedupe_idx on inquiry.messages (dedupe_key, created_at);
create index if not exists messages_open_idx on inquiry.messages (status) where status not in ('rejected', 'saved');

-- What the AI pulled out, after it passed the schema check.
create table if not exists inquiry.extractions (
  message_id       uuid primary key references inquiry.messages (id),
  needs_review     boolean not null,
  topic            text not null,
  urgency          text not null check (urgency in ('urgent', 'soon', 'normal')),
  full_name        text,
  email            text,
  transaction_ref  text,
  amount           numeric(14, 2),
  currency         text,
  transaction_date date,
  summary          text not null,
  missing_info     text[] not null default '{}',
  model            text,
  created_at       timestamptz not null default now()
);

-- A person's decision. The app can add a row but never change or delete one.
create table if not exists inquiry.approvals (
  message_id uuid primary key references inquiry.messages (id),
  decision   text not null check (decision in ('approved', 'rejected')),
  decided_by text not null,
  decided_at timestamptz not null default now(),
  unique (message_id, decision)
);

-- HubSpot ids. The foreign key means a row can only exist for an approved message.
create table if not exists inquiry.crm_links (
  message_id         uuid primary key,
  decision           text not null default 'approved' check (decision = 'approved'),
  hubspot_contact_id text not null check (hubspot_contact_id <> ''),
  hubspot_ticket_id  text not null check (hubspot_ticket_id <> ''),
  saved_at           timestamptz not null default now(),
  foreign key (message_id, decision) references inquiry.approvals (message_id, decision)
);

-- Every step of every message: status, time, tokens, cost and error.
-- Each row holds a fingerprint (hash) of itself plus the row before it, so a changed or removed row shows up.
create table if not exists inquiry.step_log (
  id          bigint primary key,
  message_id  uuid references inquiry.messages (id),
  step        text not null,
  status      text not null check (status in ('ok', 'failed')),
  duration_ms integer,
  tokens_in   integer,
  tokens_out  integer,
  cost_usd    numeric(10, 6),
  error       text,
  created_at  timestamptz not null default now(),
  prev_hash   text not null,
  hash        text not null
);
create index if not exists step_log_message_idx on inquiry.step_log (message_id);

create or replace function inquiry.step_hash(r inquiry.step_log) returns text
language sql stable set search_path = '' as $$
  select encode(sha256(convert_to(jsonb_build_array(
    r.id, r.message_id, r.step, r.status, r.duration_ms, r.tokens_in, r.tokens_out, r.cost_usd, r.error,
    extract(epoch from r.created_at), r.prev_hash)::text, 'UTF8')), 'hex')
$$;

create or replace function inquiry.chain_step() returns trigger
language plpgsql set search_path = '' as $$
declare last inquiry.step_log;
begin
  perform pg_advisory_xact_lock(hashtextextended('inquiry.step_log', 0));  -- one row at a time, so no gaps
  select * into last from inquiry.step_log order by id desc limit 1;
  new.id := coalesce(last.id, 0) + 1;
  new.created_at := clock_timestamp();
  new.prev_hash := coalesce(last.hash, 'start');
  new.hash := inquiry.step_hash(new);
  return new;
end $$;
create or replace trigger chain_step before insert on inquiry.step_log
  for each row execute function inquiry.chain_step();

-- Returns the rows where the chain is broken. No rows means nothing was changed or removed in between.
create or replace function inquiry.audit_breaks() returns table (id bigint, problem text)
language sql stable set search_path = '' as $$
  select x.id, case when x.hash <> x.real_hash then 'the row was changed'
                    else 'the row before it was removed or changed' end
  from (select s.id, s.hash, s.prev_hash, inquiry.step_hash(s) as real_hash,
               lag(s.hash, 1, 'start') over w as before_hash, lag(s.id, 1, 0::bigint) over w as before_id
        from inquiry.step_log s window w as (order by s.id)) x
  where x.hash <> x.real_hash or x.prev_hash <> x.before_hash or x.id <> x.before_id + 1
$$;

-- The last log row seen by each daily check. If that row is later gone or different, the log was cut or rewritten.
create table if not exists inquiry.audit_marks (
  id         bigint generated always as identity primary key,
  step_id    bigint not null,
  hash       text not null,
  created_at timestamptz not null default now()
);

-- The Python service signs in as this role. It can't log in until a password is set by hand.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'inquiry_app') then
    create role inquiry_app nologin;
  end if;
end $$;

grant usage on schema inquiry to inquiry_app;
grant select, insert on all tables in schema inquiry to inquiry_app;
grant execute on function inquiry.audit_breaks() to inquiry_app;
grant update (status, sort_expires_at, ask_expires_at, times_asked, save_failures, next_save_at) on inquiry.messages to inquiry_app;

do $$
declare t text;
begin
  foreach t in array array['customers', 'transactions', 'messages', 'extractions', 'approvals', 'crm_links', 'step_log', 'audit_marks']
  loop
    execute format('alter table inquiry.%I enable row level security', t);
    if not exists (select 1 from pg_policies where schemaname = 'inquiry' and tablename = t and policyname = 'service_only') then
      execute format('create policy service_only on inquiry.%I to inquiry_app using (true) with check (true)', t);
    end if;
  end loop;
end $$;
