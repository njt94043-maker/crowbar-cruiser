-- Visitor count for the landing page. Only daily totals are kept. A browser counts once a day (it remembers that
-- itself), and one address can add at most 20 a day, so the number cannot be run up from one place.
begin;
create table rr.visits (
  day date primary key,
  n   bigint not null default 0
);
create table rr.visit_ip (              -- today's scrambled addresses only, for the cap; older rows are deleted
  ip_hash text not null,
  day     date not null,
  n       int  not null default 1,
  primary key (ip_hash, day)
);
alter table rr.visits   enable row level security;
alter table rr.visit_ip enable row level security;
revoke all on rr.visits, rr.visit_ip from public, anon, authenticated;

create function rr.visit(p_new boolean default false) returns bigint
language plpgsql volatile security definer set search_path = '' as $$
declare v_n int;
begin
  if p_new then
    delete from rr.visit_ip where day < current_date;
    insert into rr.visit_ip as v (ip_hash, day) values (rr.ip_hash(), current_date)
      on conflict (ip_hash, day) do update set n = v.n + 1 returning v.n into v_n;
    if v_n <= 20 then
      insert into rr.visits as t (day, n) values (current_date, 1) on conflict (day) do update set n = t.n + 1;
    end if;
  end if;
  return (select coalesce(sum(n), 0)::bigint from rr.visits);
end $$;
revoke all on function rr.visit(boolean) from public, anon, authenticated;
grant execute on function rr.visit(boolean) to anon, authenticated;
commit;
