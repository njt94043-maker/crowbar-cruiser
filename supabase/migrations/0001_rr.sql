-- Crowbar Cruiser landing page. Everything lives in its own schema, rr, so it can share a Supabase
-- project. Nothing outside rr is created, changed or granted.
-- Visitors (anon, and anyone signed in to the shared project) get no table access at all.
-- They can do three things, each through one function: send feedback, vote, read ideas with counts.
-- One setting is needed afterwards: add rr to the project's exposed schemas (see site/README.md).
begin;

create schema rr;                 -- stops here if something called rr already exists
revoke all on schema rr from public;
grant usage on schema rr to anon, authenticated;

create table rr.ideas (
  id         text primary key check (id ~ '^[a-z0-9-]{1,40}$'),
  title      text not null check (char_length(title) between 1 and 80),
  detail     text check (char_length(detail) <= 200),
  status     text not null default 'open' check (status in ('open', 'done', 'hidden')),
  done_note  text check (char_length(done_note) <= 200),   -- shown under "You asked, we did"
  sort       int  not null default 0
);

create table rr.votes (
  idea_id    text not null references rr.ideas (id),
  voter      uuid not null,           -- a random number kept by the visitor's browser
  ip_hash    text,                    -- scrambled address, for the limits only; cleared after 30 days
  created_at timestamptz not null default now(),
  primary key (idea_id, voter)
);

create table rr.feedback (
  id         bigint generated always as identity primary key,
  kind       text not null check (kind in ('broke', 'idea', 'saying')),
  message    text not null check (char_length(message) between 3 and 1500),
  name       text check (char_length(name) <= 40),
  phone      text check (char_length(phone) <= 60),
  version    text check (char_length(version) <= 20),
  ip_hash    text,
  created_at timestamptz not null default now()
);

create table rr.secret (
  one  boolean primary key default true check (one),
  salt uuid not null default gen_random_uuid()
);
insert into rr.secret default values;

alter table rr.ideas    enable row level security;
alter table rr.votes    enable row level security;
alter table rr.feedback enable row level security;
alter table rr.secret   enable row level security;
-- No policies on purpose: with none, row level security refuses every visitor.
revoke all on all tables in schema rr from public, anon, authenticated;
revoke all on all sequences in schema rr from public, anon, authenticated;

-- The caller's address, scrambled. cf-connecting-ip is set by the gateway in front of Supabase;
-- failing that, the last x-forwarded-for entry is the one the nearest proxy added.
create function rr.ip_hash() returns text
language sql stable security definer set search_path = '' as $$
  select encode(sha256(convert_to(s.salt::text || coalesce(
           nullif(h.j ->> 'cf-connecting-ip', ''),
           nullif(trim(reverse(split_part(reverse(h.j ->> 'x-forwarded-for'), ',', 1))), ''),
           'unknown'), 'UTF8')), 'hex')
  from rr.secret s,
       (select coalesce(nullif(current_setting('request.headers', true), ''), '{}')::json as j) h
$$;

create function rr.send_feedback(
  p_kind text, p_message text, p_name text default null, p_phone text default null,
  p_version text default null, p_website text default null)
returns text
language plpgsql volatile security definer set search_path = '' as $$
declare
  v_ip text := rr.ip_hash();
  v_message text := trim(coalesce(p_message, ''));
begin
  -- Honeypot: people never see this field. Say yes and keep nothing.
  if coalesce(p_website, '') <> '' then return 'ok'; end if;
  if p_kind is null or p_kind not in ('broke', 'idea', 'saying') then raise exception 'rr_bad_kind'; end if;
  if char_length(v_message) not between 3 and 1500 then raise exception 'rr_bad_length'; end if;

  perform pg_advisory_xact_lock(hashtext('rr_feedback'));
  if (select count(*) from rr.feedback where ip_hash = v_ip and created_at > now() - interval '1 hour') >= 5
     or (select count(*) from rr.feedback where created_at > now() - interval '1 day') >= 200 then
    raise exception 'rr_rate_limited';
  end if;

  update rr.feedback set ip_hash = null where ip_hash is not null and created_at < now() - interval '30 days';
  insert into rr.feedback (kind, message, name, phone, version, ip_hash)
  values (p_kind, v_message, nullif(left(trim(p_name), 40), ''), nullif(left(trim(p_phone), 60), ''),
          nullif(left(trim(p_version), 20), ''), v_ip);
  return 'ok';
end $$;

create function rr.vote(p_idea text, p_voter uuid) returns bigint
language plpgsql volatile security definer set search_path = '' as $$
declare v_ip text := rr.ip_hash();
begin
  if p_voter is null then raise exception 'rr_bad_voter'; end if;
  if not exists (select 1 from rr.ideas where id = p_idea and status = 'open') then
    raise exception 'rr_no_such_idea';
  end if;

  perform pg_advisory_xact_lock(hashtext('rr_votes'));
  if not exists (select 1 from rr.votes where idea_id = p_idea and voter = p_voter) then
    -- A browser can invent new voter numbers, so also cap per address and overall.
    if (select count(*) from rr.votes where idea_id = p_idea and ip_hash = v_ip) >= 5
       or (select count(*) from rr.votes where ip_hash = v_ip and created_at > now() - interval '1 hour') >= 30
       or (select count(*) from rr.votes where created_at > now() - interval '1 hour') >= 300 then
      raise exception 'rr_rate_limited';
    end if;
    update rr.votes set ip_hash = null where ip_hash is not null and created_at < now() - interval '30 days';
    insert into rr.votes (idea_id, voter, ip_hash) values (p_idea, p_voter, v_ip);
  end if;
  return (select count(*) from rr.votes where idea_id = p_idea);
end $$;

create function rr.list_ideas()
returns table (id text, title text, detail text, status text, done_note text, votes bigint)
language sql stable security definer set search_path = '' as $$
  select i.id, i.title, i.detail, i.status, i.done_note,
         (select count(*) from rr.votes v where v.idea_id = i.id)
  from rr.ideas i
  where i.status <> 'hidden'
  order by i.sort, i.id
$$;

-- Postgres lets everyone run a new function unless told otherwise.
revoke all on all functions in schema rr from public, anon, authenticated;
grant execute on function rr.send_feedback(text, text, text, text, text, text) to anon, authenticated;
grant execute on function rr.vote(text, uuid) to anon, authenticated;
grant execute on function rr.list_ideas() to anon, authenticated;

insert into rr.ideas (id, title, detail, sort) values
  ('ghost-races', 'Ghost races', 'Race your own best run, or a mate''s sent in a message.', 1),
  ('pub-cup',     'Pub Cup', 'Two to eight people, one phone, three short heats.', 2),
  ('wifi-racing', 'Race each other over Wi-Fi', 'Two phones, one road.', 3),
  ('more-roads',  'Another road', 'A sixth place to ride.', 4),
  ('secrets',     'More secrets to find', 'Hidden turn-offs, looks and oddities.', 5);

commit;
