"""Opens the real page in a headless browser with sample answers in place of GitHub and Supabase.

    python tests/browser_test.py [--shots FOLDER]      RR_SITE points it at a copy (used by mutants.py)

Nothing reaches the internet: every outside address is answered here or refused.
"""
import functools, io, json, os, sys, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
PUBLIC = Path(os.environ.get("RR_SITE") or HERE.parent) / "public"
REPO, SUPA = "sample-owner/sample-repo", "https://sample-project.supabase.co"
SIZES = {"phone-360": (360, 740), "phone-412": (412, 860), "sideways-800": (800, 360), "sideways-915": (915, 412), "laptop-1440": (1440, 900)}
failures = []


def check(cond, what):
    if not cond:
        failures.append(what)
        print("FAILED:", what)


def until(page, expression, seconds=5):
    # Not page.wait_for_function: that needs eval, which the page's own security policy refuses.
    end = time.monotonic() + seconds
    while not page.evaluate(expression):
        if time.monotonic() > end:
            raise TimeoutError("never true: " + expression)
        page.wait_for_timeout(50)


def sample(name):
    return json.loads((HERE / "samples" / f"release-{name}.json").read_text(encoding="utf-8"))


class Quiet(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".woff": "font/woff", ".webp": "image/webp"}

    def log_message(self, *args):
        pass


class Page:
    """One fresh visit. release: 'normal' | 'hostile' | 'none' | 'limited' | 'offline' | None (no repo set)."""

    def __init__(self, browser, base, release=None, backend=False, size=(412, 860), rpc=None, **context):
        self.calls, self.errors, self.outside = [], [], []
        self.release, self.rpc = release, rpc or {}
        self.ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, **context)
        self.page = self.ctx.new_page()
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and self.errors.append(m.text))
        self.ctx.route("**/*", self.route)
        cfg = {"repo": REPO if release else "", "supabaseUrl": SUPA if backend else "",
               "supabaseKey": "sb_publishable_sample" if backend else ""}
        self.ctx.route("**/config.js", lambda r: r.fulfill(content_type="text/javascript", body="window.RR_CONFIG = %s;" % json.dumps(cfg)))
        self.base = base
        self.load()

    def load(self):
        self.page.goto(self.base, wait_until="load")
        until(self.page, "document.getElementById('dl-checking').hidden")

    def route(self, route):
        req, url = route.request, route.request.url
        if url.startswith("http://127.0.0.1"):
            return route.continue_()
        cors = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}
        if url == f"https://api.github.com/repos/{REPO}/releases/latest" and self.release:
            if self.release == "offline":
                return route.abort("internetdisconnected")
            if self.release in ("normal", "hostile"):
                return route.fulfill(json=sample(self.release), headers=cors)
            s = sample("no-release" if self.release == "none" else "rate-limited")
            return route.fulfill(status=s["status"], json=s["body"], headers=cors)
        if url.startswith(SUPA + "/rest/v1/rpc/"):
            fn = url.rsplit("/", 1)[1]
            self.calls.append((fn, json.loads(req.post_data or "{}"), req.headers))
            status, body = self.rpc.get(fn, (404, {"message": "no such function"}))
            return route.fulfill(status=status, json=body, headers=cors)
        self.outside.append(url)
        return route.abort()

    def visible(self, selector):
        return self.page.locator(selector).is_visible()

    def text(self, selector):
        return self.page.locator(selector).inner_text()

    def close(self, name):
        check(not self.errors, f"{name}: script or security-policy errors: {self.errors[:3]}")
        check(not self.outside, f"{name}: asked outside addresses: {self.outside[:3]}")
        self.ctx.close()


def releases(b, base):
    p = Page(b, base, release="normal")
    check(p.visible("#dl-button"), "normal release: no download button")
    check(p.page.get_attribute("#dl-button", "href") == sample("normal")["assets"][0]["browser_download_url"], "normal release: wrong link")
    for sel, want in (("#dl-version", "9.8.7"), ("#dl-date", "03/02/2027"), ("#dl-size", "117 MB"), ("#dl-count", "1,234")):
        check(p.text(sel) == want, f"normal release: {sel} is not {want}")
    check("1" * 64 in p.page.text_content("#dl-sha"), "normal release: fingerprint missing")
    check(p.visible("#notes") and "A sample change" in p.text("#notes"), "normal release: notes missing")
    check(not p.visible("#dl-soon"), "normal release: says coming soon too")
    check(p.visible("#videos") and p.page.locator("#videos-list a").count() == 2, "normal release: the videos are not listed")
    check(p.page.get_attribute("#trailer-video", "src") == "video/promo-9.8.7.mp4", "normal release: the promo is not this version's")
    check(not p.visible("#trailer"), "normal release: an empty film box shows when that promo is missing")
    p.close("normal release")

    for kind in (None, "none", "limited", "offline"):
        p = Page(b, base, release=kind)
        name = f"release {kind or 'not set'}"
        check(p.visible("#dl-soon .soon") and "first version coming soon" in p.text("#dl-soon").lower(), f"{name}: does not say coming soon")
        check(not p.visible("#dl-button"), f"{name}: shows a download button")
        check(p.visible("#dl-error") == (kind in ("limited", "offline")), f"{name}: the could-not-check line is wrong")
        check(not p.visible("#notes"), f"{name}: shows notes")
        p.close(name)

    p = Page(b, base, release="hostile")
    p.page.wait_for_timeout(300)
    check(p.page.evaluate("window.pwned === undefined"), "hostile notes: script ran")
    check(p.page.locator("#notes img, #notes script, #notes a, #dl-ready img").count() == 0, "hostile notes: became real elements")
    check("<img src=x" in p.text("#notes"), "hostile notes: not shown as plain text")
    check(p.page.get_attribute("#dl-button", "href").startswith(f"https://github.com/{REPO}/releases/download/"), "hostile assets: button points elsewhere")
    p.close("hostile notes")


def backend(b, base):
    p = Page(b, base)
    check(p.visible("#fb-closed") and not p.visible("#fb-form"), "no backend: feedback should say it opens with the first release")
    check(p.visible("#vote-closed") and "opens with the first release" in p.text("#vote-closed"), "no backend: voting message")
    check(p.page.locator("#ideas li").count() == 0 and not p.calls, "no backend: still calls or lists")
    p.close("no backend")

    ideas = [{"id": "pub-cup", "title": "<img src=x onerror=window.pwned=1>", "detail": "d", "status": "open", "done_note": None, "votes": 2},
             {"id": "old", "title": "Wider roads", "detail": None, "status": "done", "done_note": "In the next one.", "votes": 9}]
    p = Page(b, base, backend=True, rpc={"list_ideas": (200, ideas), "vote": (200, 3), "send_feedback": (200, "ok"), "visit": (200, 1042)})
    pg = p.page
    pg.wait_for_selector("#ideas li")
    check(pg.locator("#ideas li").count() == 1, "ideas: only open ones get a vote button")
    check(pg.locator("#ideas img").count() == 0 and pg.evaluate("window.pwned === undefined"), "ideas: title became markup")
    check("Wider roads" in p.page.text_content("#done") and not p.visible("#done-none"), "you asked, we did: missing")
    pg.click("#ideas button")
    until(pg, "document.querySelector('#ideas button').textContent === 'Voted'")
    pg.click("#ideas button", force=True)
    pg.wait_for_timeout(400)
    votes = [c for c in p.calls if c[0] == "vote"]
    check(len(votes) == 1, f"voting: {len(votes)} votes sent for two presses")
    check(p.text("#ideas .count") == "3", "voting: count not updated")
    visits = [c for c in p.calls if c[0] == "visit"]
    check([c[1] for c in visits] == [{"p_new": True}], f"visitors: first visit not counted once: {visits}")
    check(p.visible("#visits") and p.text("#visits-count") == "1,042", "visitors: the count is not shown")
    check(votes and votes[0][2].get("content-profile") == "rr", "voting: not sent to the rr schema")
    check(votes and len(votes[0][1].get("p_voter", "")) == 36, "voting: no voter number")
    p.load()
    pg.wait_for_selector("#ideas li")
    check(p.text("#ideas button").lower() == "voted", "voting: forgotten after reload")
    check([c[1]["p_new"] for c in p.calls if c[0] == "visit"] == [True, False], "visitors: the same browser counted twice in a day")

    pg.click("#fb-send")
    check(not [c for c in p.calls if c[0] == "send_feedback"], "feedback: empty message was sent")
    pg.fill("#fb-message", "It froze on the finish line")
    pg.fill("#fb-version", "2.7.0")
    pg.evaluate("document.getElementById('fb-website').value = 'filled by a robot'")
    pg.click("#fb-send")
    until(pg, "document.getElementById('fb-status').textContent.startsWith('Sent')")
    sent = [c for c in p.calls if c[0] == "send_feedback"]
    check(sent and sent[0][1] == {"p_kind": "broke", "p_message": "It froze on the finish line", "p_name": "", "p_phone": "",
                                  "p_version": "2.7.0", "p_website": "filled by a robot"}, f"feedback: wrong body {sent[:1]}")
    check(pg.locator("#fb-website").bounding_box()["x"] < 0, "feedback: the honeypot field is on screen")
    check(pg.get_attribute("#fb-website", "tabindex") == "-1", "feedback: keyboard can reach the honeypot")
    check(pg.locator("input[type=email]").count() == 0, "feedback: asks for an email")
    p.rpc["send_feedback"] = (400, {"message": "rr_rate_limited"})
    pg.fill("#fb-message", "again and again")
    pg.click("#fb-send")
    until(pg, "document.getElementById('fb-status').textContent.startsWith('Too many')")
    check(pg.input_value("#fb-message") == "again and again", "feedback: a refused message was thrown away")
    p.close("backend")

    p = Page(b, base, release="normal", backend=True, rpc={"list_ideas": (500, {})})
    check(p.page.input_value("#fb-version") == "9.8.7", "feedback: game version not filled in")
    until(p.page, "document.getElementById('vote-closed').textContent.includes('could not')")
    p.close("backend failing")


def layouts(b, base, shots):
    for name, size in SIZES.items():
        for release in ("normal", None):
            p = Page(b, base, release=release, size=size)
            pg = p.page
            wide = pg.evaluate("document.documentElement.scrollWidth")
            check(wide <= size[0], f"{name}: scrolls sideways ({wide} px)")
            target = pg.locator("#dl-button" if release else "#dl-soon .soon").bounding_box()
            limit = size[1] if size[1] > 500 else size[1] * 2
            check(target["y"] + target["height"] <= limit, f"{name}: download is too far down ({round(target['y'] + target['height'])} px)")
            small = pg.eval_on_selector_all("button, .slab, summary, .kinds span, textarea, input:not([type=radio])",
                "els => els.filter(e => e.offsetParent && e.id !== 'fb-website').filter(e => e.getBoundingClientRect().height < 44).map(e => e.id || e.tagName)")
            check(not small, f"{name}: controls under 44 px: {small}")
            made = pg.locator("#made").bounding_box()
            check(made and pg.locator("#made").is_visible() and made["y"] < size[1] * (1 if size[1] > 500 else 2),
                  f"{name}: the made-with-AI statement is not near the top")
            if shots:
                tag = f"{name}-{'released' if release else 'coming-soon'}"
                pg.screenshot(path=str(shots / f"{tag}-first-screen.png"))
                pg.evaluate("document.querySelectorAll('img').forEach(i => i.loading = 'eager')")
                until(pg, "[...document.images].every(i => i.complete && i.naturalWidth)")
                pg.screenshot(path=str(shots / f"{tag}-whole-page.png"), full_page=True)
            pg.evaluate("document.querySelectorAll('img').forEach(i => i.loading = 'eager')")
            until(pg, "[...document.images].every(i => i.complete)")
            check(pg.evaluate("[...document.images].every(i => i.naturalWidth > 0)"), f"{name}: a picture did not load")
            check(pg.evaluate("document.fonts.check(\"900 40px 'RR Stencil'\")"), f"{name}: stencil font not loaded")
            p.close(name)


def keyboard_and_motion(b, base):
    ideas = [{"id": "pub-cup", "title": "Pub Cup", "detail": "d", "status": "open", "done_note": None, "votes": 0}]
    p = Page(b, base, release="normal", backend=True, rpc={"list_ideas": (200, ideas), "vote": (200, 1), "send_feedback": (200, "ok")})
    pg = p.page
    pg.wait_for_selector("#ideas li")
    seen, ringless = [], []
    for _ in range(30):
        pg.keyboard.press("Tab")
        info = pg.evaluate("""() => { const e = document.activeElement; if (e === document.body) return null;
            const ring = e.type === 'radio' ? e.nextElementSibling : e; const s = getComputedStyle(ring);
            return [e.id || e.textContent.trim().slice(0, 30) || e.value, s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2]; }""")
        if info is None or info[0] in seen:
            break
        seen.append(info[0])
        if not info[1]:
            ringless.append(info[0])
    check(seen[:2] == ["Skip to the download", "dl-button"], f"keyboard: first stops are {seen[:2]}")
    for must in ("fb-message", "fb-name", "fb-phone", "fb-version", "fb-send", "Vote"):
        check(must in seen, f"keyboard: cannot reach {must}")
    check(not ringless, f"keyboard: no visible focus ring on {ringless}")
    check("fb-website" not in seen, "keyboard: reaches the honeypot")
    pg.focus("input[value=broke]")
    pg.keyboard.press("ArrowRight")
    check(pg.is_checked("input[value=idea]"), "keyboard: arrows do not change the kind of feedback")
    pg.fill("#fb-message", "sent by keyboard")
    pg.focus("#fb-send")
    pg.keyboard.press("Enter")
    pg.focus("#ideas button")
    pg.keyboard.press("Enter")
    until(pg, "document.getElementById('fb-status').textContent.startsWith('Sent') && document.querySelector('#ideas button').textContent === 'Voted'")
    check(pg.evaluate("document.activeElement.textContent === 'Voted'"), "keyboard: focus lost after voting")
    check(pg.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "smooth", "motion: smooth scrolling expected by default")
    p.close("keyboard")

    p = Page(b, base, release="normal", reduced_motion="reduce")
    check(p.page.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto", "reduced motion: still scrolls smoothly")
    check(p.page.evaluate("getComputedStyle(document.getElementById('dl-button')).transitionDuration") == "0s", "reduced motion: still animates")
    p.close("reduced motion")


def main():
    shots = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(PUBLIC)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/index.html"
    try:
        with sync_playwright() as pw:
            for channel in ("chrome", "msedge", None):
                try:
                    browser = pw.chromium.launch(headless=True, channel=channel)
                    break
                except Exception:
                    if channel is None:
                        raise
            for part in (releases, backend, keyboard_and_motion, functools.partial(layouts, shots=shots)):
                try:
                    part(browser, base)
                except Exception as e:
                    check(False, f"{getattr(part, '__name__', 'layouts')} stopped: {str(e).splitlines()[0]}")
            browser.close()
    finally:
        server.shutdown()
    print(f"{len(failures)} failures" if failures else "all browser checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
