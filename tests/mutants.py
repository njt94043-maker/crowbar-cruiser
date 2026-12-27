"""Breaks a copy of the site on purpose, one way at a time, and checks that the tests notice.

    python tests/mutants.py
"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
UNIT = ["node", "--test", "tests/unit.test.js"]
BROWSER = [sys.executable, "tests/browser_test.py"]

# (name, which test, file, text, replacement). A file of None means: add the text to a new file.
MUTANTS = [
    ("release notes put in as HTML", BROWSER, "public/app.js", "$('notes-list').appendChild(el('li', line.replace(/^([-*]|#+)\\s*/, ''), /^#/.test(line) ? 'sub' : ''));", "$('notes-list').innerHTML += '<li>' + line + '</li>';"),
    ("any download address accepted", UNIT, "public/releases.js", "a.browser_download_url.toLowerCase().indexOf(prefix) === 0;", "true;"),
    ("no release treated as a release", BROWSER, "public/app.js", "var ok = result.state === 'ok';", "var ok = result.state !== 'error';"),
    ("button shown with nothing to download", BROWSER, "public/app.js", "$('dl-ready').hidden = !ok;", "$('dl-ready').hidden = false;"),
    ("rate limit forgets the last release", UNIT, "public/releases.js", "return saved && saved.json ? answer(saved.json) : { state: 'error' };", "return { state: 'error' };"),
    ("offline says nothing", BROWSER, "public/app.js", "if (result.state === 'error') {", "if (false) {"),
    ("asks GitHub every time", UNIT, "public/releases.js", "var FRESH_MS = 10 * 60 * 1000;", "var FRESH_MS = 0;"),
    ("secret key accepted", UNIT, "public/backend.js", ".role === 'anon'; }", ".role !== 'x'; }"),
    ("wrong schema header", UNIT, "public/backend.js", "'Content-Profile': 'rr' };", "'Content-Profile': 'public' };"),
    ("second vote sent", BROWSER, "public/app.js", "if (button.getAttribute('aria-disabled')) return;", ""),
    ("form hidden even when configured", BROWSER, "public/app.js", "form.hidden = false;", ""),
    ("honeypot not sent", BROWSER, "public/app.js", "p_website: $('fb-website').value", "p_website: ''"),
    ("page too wide", BROWSER, "public/style.css", ".wrap { max-width: 1100px;", ".wrap { min-width: 460px; max-width: 1100px;"),
    ("download pushed down", BROWSER, "public/style.css", ".lead > .big { margin: 0; }", ".lead > .big { margin: 0 0 900px; }"),
    ("no focus ring", BROWSER, "public/style.css", ":focus-visible { outline: 3px solid var(--hazard); outline-offset: 3px; }", ":focus-visible { outline: none; }"),
    ("motion not reduced", BROWSER, "public/style.css", "* { transition: none !important; }", ""),
    ("faint text", UNIT, "public/style.css", "--worn: #A5A7AD;", "--worn: #55575d;"),
    ("outside font", UNIT, "public/style.css", "/* Road Paint,", "@import url(https://fonts.example.com/x.css);\n/* Road Paint,"),
    ("statement removed", UNIT, "public/index.html", "A hobby experiment, made with AI for fun:", "A game:"),
    ("statement hidden", BROWSER, "public/index.html", '<p class="made" id="made">', '<p class="made" id="made" hidden>'),
    ("lettering not credited", UNIT, "public/index.html", "(Big Shoulders fonts, SIL Open Font Licence)", "(some fonts)"),
    ("sample not credited", UNIT, "public/index.html", "by floraphonic", "by someone"),
    ("a studio claimed", UNIT, "public/index.html", "No adverts, no accounts,", "Hand-made by our studio. No adverts,"),
    ("something outside rr", UNIT, "supabase/migrations/0001_rr.sql", "create table rr.secret (", "create table public.secret ("),
    ("rollback misses a table", UNIT, "supabase/rollback/rollback_rr.sql", "if exists rr.votes;", "if exists rr.nothing;"),
    ("guitarist not credited", UNIT, "public/index.html", "Not made with AI: Adam Thomas's guitar on the song", "Not made with AI: a guitar on the song"),
    ("videos from anywhere", UNIT, "public/releases.js", "videos: ours.filter(", "videos: json.assets.filter("),
    ("promo of another version shown", BROWSER, "public/app.js", "film.src = 'video/promo-' + r.version + '.mp4';", "film.src = 'video/promo.mp4';"),
    ("every visit counted as new", BROWSER, "public/app.js", "if (fresh) store.setItem('rr-visit', today);", ""),
    ("downloads not shown", BROWSER, "public/app.js", "$('dl-count').textContent = r.downloads.toLocaleString('en-GB');", ""),
    ("videos not listed", BROWSER, "public/app.js", "$('videos').hidden = !r.videos.length;", ""),
    ("site too big", UNIT, None, "public/big.bin", 6 * 1024 * 1024),
]


def main():
    survived = 0
    for name, command, file, old, new in MUTANTS:
        with tempfile.TemporaryDirectory(prefix="rr-mutant-") as tmp:
            copy = Path(tmp) / "site"
            shutil.copytree(SITE, copy)
            if file is None:
                (copy / old).write_bytes(b"0" * new)
            else:
                text = (copy / file).read_text(encoding="utf-8")
                assert text.count(old) == 1, f"mutant '{name}' no longer matches {file}"
                (copy / file).write_text(text.replace(old, new), encoding="utf-8")
            r = subprocess.run(command, cwd=SITE, env={**os.environ, "RR_SITE": str(copy)},
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        caught = r.returncode != 0
        survived += not caught
        lines = [l.strip() for l in r.stdout.splitlines() if l.startswith("FAILED:") or l.startswith("✖")]
        print(f"{'caught  ' if caught else 'SURVIVED'} {name}: {lines[0][:110] if lines else ''}", flush=True)
    print(f"{len(MUTANTS) - survived} of {len(MUTANTS)} breaks caught")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
