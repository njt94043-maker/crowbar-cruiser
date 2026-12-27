"""Runs rules.sql against a throwaway PostgreSQL cluster made in a temporary folder and removed after.

    python run_rules_test.py             the rules as written must pass
    python run_rules_test.py --mutants   each deliberately broken copy of the rules must FAIL

Needs PostgreSQL's own programs. Set PG_BIN if they are not on PATH or in Program Files.
"""
import glob, os, shutil, socket, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIGRATION = HERE.parent / "migrations" / "0001_rr.sql"
ROLLBACK = HERE.parent / "rollback" / "rollback_rr.sql"

# What Supabase already has before a migration runs, including its generous default grants.
SUPABASE_LIKE = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
end $$;
grant usage on schema public to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on sequences to anon, authenticated;
alter default privileges in schema public grant all on functions to anon, authenticated;
create table public.other_app (id int);
"""

# name: (text in the migration, replacement). Each one breaks a rule the test must catch.
MUTANTS = {
    "a table grant slipped in": ("insert into rr.ideas (id, title, detail, sort) values",
        "grant select on rr.feedback to anon;\ninsert into rr.ideas (id, title, detail, sort) values"),
    "row level security off on feedback": ("alter table rr.feedback enable row level security;", ""),
    "anyone may read feedback": ("-- No policies on purpose",
        "create policy p on rr.feedback for select using (true);\n-- broken"),
    "functions left open to everyone": ("revoke all on all functions in schema rr from public, anon, authenticated;", ""),
    "something made outside rr": ("create table rr.ideas (", "create table public.stray (id int);\ncreate table rr.ideas ("),
    "no honeypot": ("if coalesce(p_website, '') <> '' then return 'ok'; end if;", ""),
    "no per-address feedback limit": (">= 5\n     or", ">= 5000\n     or"),
    "no daily feedback cap": (">= 200 then", ">= 200000 then"),
    "no per-address vote limit": ("ip_hash = v_ip) >= 5", "ip_hash = v_ip) >= 5000"),
    "no hourly vote cap": (">= 300 then", ">= 300000 then"),
    "trusts the forged header": ("nullif(h.j ->> 'cf-connecting-ip', ''),", "nullif(split_part(h.j ->> 'x-forwarded-for', ',', 1), ''),"),
    "hidden ideas listed": ("where i.status <> 'hidden'", ""),
}


def pg(name):
    exe = name + (".exe" if os.name == "nt" else "")
    if os.environ.get("PG_BIN"):
        return str(Path(os.environ["PG_BIN"]) / exe)
    found = shutil.which(name)
    if not found and os.environ.get("ProgramFiles"):
        hits = glob.glob(os.path.join(os.environ["ProgramFiles"], "PostgreSQL", "*", "bin", exe))
        found = max(hits, key=lambda p: int(Path(p).parents[1].name)) if hits else None
    if not found:
        sys.exit("NOT RUN: PostgreSQL programs not found (set PG_BIN).")
    return found


def main():
    mutants = "--mutants" in sys.argv
    work = Path(tempfile.mkdtemp(prefix="rr-pg-"))
    data, log = work / "data", work / "log"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = [pg("psql"), "-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-X", "-q", "-v", "ON_ERROR_STOP=1"]

    def psql(db, *args):
        return subprocess.run(base + ["-d", db, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")

    def run(number, sql):
        db = f"rr{number}"
        psql("postgres", "-c", f"create database {db}").check_returncode()
        (work / "setup.sql").write_text(SUPABASE_LIKE, encoding="utf-8")
        (work / "migration.sql").write_text(sql, encoding="utf-8")
        for f in (work / "setup.sql", work / "migration.sql"):
            r = psql(db, "-f", str(f))
            if r.returncode:
                sys.exit(f"the SQL itself does not load:\n{r.stderr}")
        return psql(db, "-o", os.devnull, "-f", str(HERE / "rules.sql"))

    started = False
    try:
        subprocess.run([pg("initdb"), "-D", str(data), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-locale"], check=True, **quiet)
        subprocess.run([pg("pg_ctl"), "-D", str(data), "-l", str(log), "-o", f"-p {port} -c listen_addresses=127.0.0.1", "-w", "start"], check=True, **quiet)
        started = True
        sql = MIGRATION.read_text(encoding="utf-8")
        if not mutants:
            r = run(0, sql)
            print("\n".join(l.split("NOTICE:  ")[-1] for l in r.stderr.splitlines()))
            print(f"{r.stderr.count('NOTICE:  ok:')} checks passed" if r.returncode == 0 else "RULES TEST FAILED")
            if r.returncode:
                return r.returncode
            # The rollback must take out rr and leave the rest of the project alone.
            psql("rr0", "-f", str(ROLLBACK)).check_returncode()
            left = psql("rr0", "-t", "-A", "-c",
                        "select to_regnamespace('rr') is null and to_regclass('public.other_app') is not null")
            good = left.stdout.strip() == "t"
            print("ok: the rollback removed rr and nothing else" if good else "FAILED: rollback")
            return 0 if good else 1
        survived = 0
        for n, (name, (old, new)) in enumerate(MUTANTS.items(), 1):
            assert sql.count(old) == 1, f"mutant '{name}' no longer matches the migration"
            r = run(n, sql.replace(old, new))
            caught = r.returncode != 0 and "FAILED:" in r.stderr
            survived += not caught
            why = next((l.split("FAILED: ")[1] for l in r.stderr.splitlines() if "FAILED: " in l), r.stderr.strip()[-300:])
            print(f"{'caught  ' if caught else 'SURVIVED'} {name}: {why}")
        print(f"{len(MUTANTS) - survived} of {len(MUTANTS)} broken copies caught")
        return 1 if survived else 0
    except OSError as e:          # for example an application control policy refusing initdb
        print(f"NOT RUN: PostgreSQL would not start: {e}")
        return 2
    finally:
        if started:
            subprocess.run([pg("pg_ctl"), "-D", str(data), "-m", "immediate", "-w", "stop"], **quiet)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
