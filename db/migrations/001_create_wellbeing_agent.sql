create table if not exists public."wellbeing-agent" (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  session_id uuid not null,
  run_id uuid,
  request_id text,
  event_type text not null,
  step_name text,
  status text,
  payload jsonb not null default '{}'::jsonb
);

comment on table public."wellbeing-agent" is 'Single-table event log for the wellbeing agent (sessions, messages, runs, and step traces).';

create index if not exists wellbeing_agent_session_id_idx on public."wellbeing-agent" (session_id);
create index if not exists wellbeing_agent_run_id_idx on public."wellbeing-agent" (run_id);
create index if not exists wellbeing_agent_event_type_idx on public."wellbeing-agent" (event_type);
create index if not exists wellbeing_agent_created_at_idx on public."wellbeing-agent" (created_at);

alter table public."wellbeing-agent" enable row level security;

revoke all on table public."wellbeing-agent" from anon;
revoke all on table public."wellbeing-agent" from authenticated;

grant select, insert, update, delete on table public."wellbeing-agent" to service_role;

drop policy if exists "Service role only" on public."wellbeing-agent";
create policy "Service role only" on public."wellbeing-agent"
  for all
  to service_role
  using (true)
  with check (true);

