-- What a visitor can and cannot do. Every check raises an error if the rule does not hold.
-- Run by run_rules_test.py against a throwaway database, never a real project.
create schema t;
create function t.ok(cond boolean, what text) returns void language plpgsql as $$
begin if cond is not true then raise exception 'FAILED: %', what; end if; raise notice 'ok: %', what; end $$;
-- True only if the statement is refused with the expected error.
create function t.refused(stmt text, expect text default 'permission denied') returns boolean language plpgsql as $$
begin
  execute stmt;
  return false;
exception when others then
  if sqlerrm ilike '%' || expect || '%' then return true; end if;
  raise notice 'refused with another error: %', sqlerrm;
  return false;
end $$;
create function t.from_ip(ip text, forged text default null) returns void language sql as $$
  select set_config('request.headers', json_build_object('cf-connecting-ip', ip, 'x-forwarded-for', coalesce(forged, ip))::text, false)
$$;
grant usage on schema t to anon, authenticated;
grant execute on all functions in schema t to anon, authenticated;

select t.ok(count(*) = 4 and bool_and(relrowsecurity), 'row level security is on for all four tables')
from pg_class where relkind = 'r' and relnamespace = 'rr'::regnamespace;

-- public.other_app stands for whatever else lives in the shared project.
select t.ok((select count(*) from pg_class where relnamespace = 'public'::regnamespace) = 1
  and not exists (select 1 from pg_proc where pronamespace = 'public'::regnamespace),
  'nothing was added to the public schema');

-- Every kind of privilege at once: reading, adding, editing and removing are all grants in this list.
select t.ok(not exists (
  select 1 from pg_class c, aclexplode(c.relacl) a
  where c.relnamespace = 'rr'::regnamespace
    and (a.grantee = 0 or a.grantee in ('anon'::regrole, 'authenticated'::regrole))),
  'visitors hold no privilege of any kind on any table or sequence in rr');

insert into rr.feedback (kind, message) values ('saying', 'planted by the owner');
insert into rr.ideas (id, title, status) values ('finished', 'Done thing', 'done'), ('secret', 'Not shown', 'hidden');

set role anon;
select t.from_ip('203.0.113.1');
select t.ok(t.refused('select * from rr.feedback'), 'visitor cannot read feedback');
select t.ok(t.refused('select * from rr.votes'), 'visitor cannot read votes or address hashes');
select t.ok(t.refused('select * from rr.secret'), 'visitor cannot read the salt');
select t.ok(t.refused('select * from rr.ideas'), 'visitor cannot read the ideas table directly');
select t.ok(t.refused($q$update rr.ideas set title = 'hacked'$q$), 'visitor cannot edit an idea');
select t.ok(t.refused($q$insert into rr.ideas (id, title) values ('mine', 'mine')$q$), 'visitor cannot add an idea');
select t.ok(t.refused($q$insert into rr.votes (idea_id, voter) values ('pub-cup', gen_random_uuid())$q$), 'visitor cannot write votes directly');
select t.ok(t.refused($q$insert into rr.feedback (kind, message) values ('idea', 'round the side')$q$), 'visitor cannot write feedback directly');
select t.ok(t.refused($q$update rr.feedback set message = 'changed'$q$), 'visitor cannot edit feedback');
select t.ok(t.refused('select rr.ip_hash()'), 'visitor cannot call the address scrambler');

-- Feedback: only adding, with limits.
select t.ok(rr.send_feedback('broke', 'It stopped on lap two', 'Sam', 'Pixel', '2.7.0') = 'ok', 'visitor can add feedback');
-- From its own address, so that a honeypot which stored it shows up in the count at the end.
select t.from_ip('203.0.113.50');
select t.ok(rr.send_feedback('saying', 'buy cheap pills', p_website => 'http://spam') = 'ok', 'honeypot answers ok');
select t.from_ip('203.0.113.1');
select t.ok(t.refused($q$select rr.send_feedback('rant', 'hello there')$q$, 'rr_bad_kind'), 'unknown kind refused');
select t.ok(t.refused($q$select rr.send_feedback('idea', '  a ')$q$, 'rr_bad_length'), 'too short refused');
select t.ok(t.refused($q$select rr.send_feedback('idea', repeat('x', 1501))$q$, 'rr_bad_length'), 'too long refused');
select rr.send_feedback('idea', 'number ' || n) from generate_series(2, 5) n;
select t.ok(t.refused($q$select rr.send_feedback('idea', 'one too many')$q$, 'rr_rate_limited'), 'sixth message in an hour from one address refused');
select t.from_ip('203.0.113.1', '198.51.100.77');
select t.ok(t.refused($q$select rr.send_feedback('idea', 'forged header')$q$, 'rr_rate_limited'), 'a forged forwarding header does not reset the limit');
select t.from_ip('203.0.113.2');
select t.ok(rr.send_feedback('idea', 'someone else') = 'ok', 'another address can still send');

-- Voting: once per browser, capped per address.
select t.from_ip('203.0.113.3');
select t.ok(rr.vote('pub-cup', '00000000-0000-0000-0000-000000000001') = 1, 'first vote counts');
select t.ok(rr.vote('pub-cup', '00000000-0000-0000-0000-000000000001') = 1, 'voting twice does not count twice');
select rr.vote('pub-cup', ('00000000-0000-0000-0000-00000000000' || n)::uuid) from generate_series(2, 5) n;
select t.ok(t.refused($q$select rr.vote('pub-cup', gen_random_uuid())$q$, 'rr_rate_limited'), 'new voter numbers from one address cannot stuff an idea');
select t.ok(t.refused($q$select rr.vote('finished', gen_random_uuid())$q$, 'rr_no_such_idea'), 'cannot vote on a finished idea');
select t.ok(t.refused($q$select rr.vote('secret', gen_random_uuid())$q$, 'rr_no_such_idea'), 'cannot vote on a hidden idea');
select t.ok(t.refused($q$select rr.vote('nope', gen_random_uuid())$q$, 'rr_no_such_idea'), 'cannot vote on an idea that is not there');
select t.ok(t.refused($q$select rr.vote('pub-cup', null)$q$, 'rr_bad_voter'), 'a vote needs a voter number');

select t.ok((select votes from rr.list_ideas() where id = 'pub-cup') = 5, 'counts are public');
select t.ok(not exists (select 1 from rr.list_ideas() where id = 'secret'), 'hidden ideas stay hidden');

-- Someone signed in to a shared project gets no more than a visitor.
set role authenticated;
select t.ok(t.refused('select * from rr.feedback'), 'signed-in user cannot read feedback');
select t.ok(t.refused($q$update rr.ideas set title = 'hacked'$q$), 'signed-in user cannot edit an idea');
reset role;

select t.ok((select count(*) from rr.feedback) = 7, 'stored: 1 planted + 6 real; honeypot and refused ones kept nothing');
select t.ok((select title from rr.ideas where id = 'pub-cup') = 'Pub Cup', 'idea unchanged');
select t.ok(not exists (select 1 from rr.feedback where ip_hash like '%203.0.113%'), 'no plain addresses stored');

-- Second lock: even if a table grant slipped back in, row level security still shows nothing.
begin;
grant select on rr.feedback, rr.ideas to anon;
set local role anon;
select t.ok((select count(*) from rr.feedback) = 0 and (select count(*) from rr.ideas) = 0,
            'row level security alone still hides every row');
rollback;

-- Overall caps hold however many addresses are used.
insert into rr.feedback (kind, message) select 'idea', 'flood' from generate_series(1, 200);
insert into rr.votes (idea_id, voter) select 'ghost-races', gen_random_uuid() from generate_series(1, 300);
set role anon;
select t.from_ip('203.0.113.9');
select t.ok(t.refused($q$select rr.send_feedback('idea', 'over the daily cap')$q$, 'rr_rate_limited'), 'daily cap on feedback');
select t.ok(t.refused($q$select rr.vote('secrets', gen_random_uuid())$q$, 'rr_rate_limited'), 'hourly cap on votes');
reset role;
