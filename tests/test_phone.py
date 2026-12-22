"""The board under a finger (0.34.2): fields that don't make iOS zoom, tap targets of 44px, the installed app's Back and what a
raw file does there, and three crooked rows. Measured in Chromium with Playwright for Python; it says so and skips otherwise.
Back's look comes from vaultkit 0.44.3 (machiya.css), so that check fails on an older vendored copy."""
import os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
work = tempfile.mkdtemp(prefix="konbini-phone-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
subprocess.run([os.path.join(ROOT, "tools", "demo-vault"), work + "/vault"], check=True, capture_output=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, KANBAN_REPO=work + "/vault", KANBAN_REPO_SUBDIR="personal", KANBAN_DB=work + "/k.db",
           KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1", KANBAN_TAILNET_PORT=str(port), TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
for k in [k for k in env if k.startswith(("KANBAN_NIWA", "KANBAN_KURA", "KANBAN_NOGON", "KANBAN_HISTER", "MACHIYA_"))]:
    del env[k]
server = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "app.py")], env=env, start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
BASE = "http://127.0.0.1:%d" % port
get = lambda path: urllib.request.urlopen(BASE + path, timeout=10).read().decode()
PAGES = ("/", "/p/lantern", "/p/lantern/kit", "/posts", "/roundup", "/timeline", "/settings",
         "/share?title=Hello&url=https%3A%2F%2Fexample.com")
# every field that is drawn, except the ones a finger doesn't type in
SMALL = """() => [...document.querySelectorAll("input, select, textarea")]
  .filter((el) => el.getBoundingClientRect().height && !/^(hidden|checkbox|radio|submit|button)$/.test(el.type))
  .filter((el) => parseFloat(getComputedStyle(el).fontSize) < 16)
  .map((el) => (el.name || el.type) + " " + getComputedStyle(el).fontSize)"""
OPEN = "() => document.querySelectorAll('main details, dialog[open] details').forEach((d) => { d.open = true; })"
# how far a tap reaches from a control's middle: [width, height] of the area where it is what gets the tap
REACH = """(el) => {
  el.scrollIntoView({ block: "center" });
  const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
  const mine = (px, py) => { const hit = document.elementFromPoint(px, py); return !!hit && (hit === el || el.contains(hit)); };
  const run = (dx, dy) => { let n = 0; while (n < 80 && mine(x + dx * (n + 1), y + dy * (n + 1))) n++; return n; };
  return [run(-1, 0) + run(1, 0) + 1, run(0, -1) + run(0, 1) + 1];
}"""
BOX = "(el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height, right: r.right }; }"
INSTALLED = """Object.defineProperty(Navigator.prototype, "standalone", { get: () => true, configurable: true });"""
SHARE = """window.shared = [];
  Object.defineProperty(navigator, "canShare", { value: () => true, configurable: true });
  Object.defineProperty(navigator, "share", { value: async (d) => { window.shared.push([d.files[0].name, d.files[0].type, await d.files[0].text()]); }, configurable: true });"""
NO_SHARE = """Object.defineProperty(navigator, "canShare", { value: undefined, configurable: true });"""


def until(page, js, seconds=15):
    """Wait for a condition. Playwright's wait_for_function polls with eval, which the board's Content-Security-Policy refuses."""
    end = time.monotonic() + seconds
    while not page.evaluate(js):
        assert time.monotonic() < end, "never true: " + js
        page.wait_for_timeout(50)


try:
    for _ in range(60):
        try:
            get("/healthz")
            break
        except OSError:
            time.sleep(0.5)

    # -- the pages' HTML: a raw file says what it is called when it is kept -------------------------------------------
    names = lambda path: dict(re.findall(r'<a [^>]*href="([^"]+)"[^>]* data-file="([^"]+)"', get(path)))
    assert names("/p/lantern") == {"/p/lantern/kit.md": "lantern-kit.md", "/api/cards/lantern": "lantern.json"}, names("/p/lantern")
    assert names("/p/lantern/kit") == {"/p/lantern/kit.md": "lantern-kit.md", "/api/cards/lantern/kit": "lantern-kit.json"}
    assert list(names("/roundup?period=week&date=2026-02-25").values()) == ["roundup-week-2026-02-23.md"]
    intro = re.search(r'<p class="none">Finished projects.*?</p>', get("/posts")).group(0)
    assert "<b>" not in intro, "a <b> in .none is an empty list's heading, on a line of its own: " + intro

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("phone tests: the browser half skipped (no Playwright for Python)")
        raise SystemExit(0)
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as exc:
            print("phone tests: the browser half skipped (%s)" % str(exc).splitlines()[0][:120])
            raise SystemExit(0)

        def phone(w=393, h=852, *scripts):
            ctx = br.new_context(viewport={"width": w, "height": h}, has_touch=True, is_mobile=True, service_workers="block")
            for script in scripts:
                ctx.add_init_script(script)
            page = ctx.new_page()
            page.set_default_timeout(8000)
            return page

        for w, h in ((393, 852), (375, 667), (852, 393)):              # the last is a phone on its side: over 760px, still a finger
            page = phone(w, h)
            for path in PAGES:
                page.goto(BASE + path)
                page.evaluate(OPEN)
                assert page.evaluate(SMALL) == [], (w, path, page.evaluate(SMALL))
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (w, path, "wider than the screen")
            page.goto(BASE + "/")
            until(page, "document.body.classList.contains('js')")
            page.evaluate("document.querySelector('.tabbar button, .newbtn') && [...document.querySelectorAll('.tabbar button, .newbtn')]"
                          ".find((b) => b.offsetWidth).click()")
            page.wait_for_selector("dialog.newdlg[open]")
            page.evaluate(OPEN)
            assert page.evaluate(SMALL) == [], (w, "New Card", page.evaluate(SMALL))
            page.keyboard.press("Escape")
            # a card's menu, clear of the title's link; the sheet's X
            more = page.locator(".card:visible .more:visible").first
            reach = more.evaluate(REACH)
            assert min(reach) >= 40 and max(reach) >= 43, (w, "a card's menu", reach)
            title = page.locator(".card:visible a.title:visible").first
            gap = more.evaluate(BOX)["right"] + 5 - 44 - title.evaluate(BOX)["right"]
            assert gap >= 0, (w, "the menu's area lies on the title", gap)
            more.click()
            page.wait_for_selector("dialog.sheet[open]")
            reach = page.locator("dialog.sheet[open] .close").evaluate(REACH)
            assert min(reach) >= 43, (w, "the sheet's X", reach)
            page.keyboard.press("Escape")
            # Archive and Won't do: one line, one height
            page.goto(BASE + "/p/lantern")
            a, b = (page.locator(sel).evaluate(BOX) for sel in (".closeout form:not(.wontdo form) button", ".closeout summary"))
            assert abs(a["y"] - b["y"]) < 1 and abs(a["h"] - b["h"]) < 1, (w, a, b)
            # a period's Previous and Next stay side by side
            page.goto(BASE + "/roundup")
            prev, nxt = (page.locator(".monthnav a", has_text=t).evaluate(BOX) for t in ("Previous", "Next"))
            assert prev["y"] == nxt["y"], (w, "Previous and Next", prev, nxt)
            page.context.close()

        # -- the installed app: Back is a quiet arrow, and a raw file is shared or saved, never opened in place of the app -
        page = phone(393, 852, INSTALLED, SHARE)
        page.goto(BASE + "/")
        page.goto(BASE + "/p/lantern")
        look = page.locator(".topbar button.back").evaluate("(el) => { const c = getComputedStyle(el); return [c.backgroundColor, c.width, c.fontSize]; }")
        assert look == ["rgba(0, 0, 0, 0)", "36px", "26px"], look
        page.click('a[data-file="lantern.json"]')
        until(page, "window.shared.length === 1")
        name, kind, text = page.evaluate("window.shared[0]")
        assert (name, kind) == ("lantern.json", "application/json") and text == get("/api/cards/lantern"), (name, kind, text[:80])
        assert page.url == BASE + "/p/lantern"
        page.goto(BASE + "/")
        page.click('footer a[href="/api/cards"]')                       # the footer is vaultkit's: board.js names this one
        until(page, "window.shared.length === 1")
        assert page.evaluate("window.shared[0][0]") == "cards.json"
        page.context.close()
        page = phone(393, 852, INSTALLED, NO_SHARE)
        page.goto(BASE + "/roundup")
        with page.expect_download() as got:
            page.click("text=Markdown")
        assert re.fullmatch(r"roundup-week-\d{4}-\d\d-\d\d\.md", got.value.suggested_filename), got.value.suggested_filename
        assert "/roundup" in page.url and ".md" not in page.url
        page.route("**/roundup.md*", lambda route: route.fulfill(status=502, body="bad gateway"))
        page.click("text=Markdown")                                      # an error is said, not saved as the file
        page.wait_for_selector(".toast:has-text(\"Couldn't get the file\")")
        page.context.close()
        # -- a browser tab has its own way back: the file opens as it always did
        page = phone(393, 852, SHARE)
        page.goto(BASE + "/p/lantern")
        page.click('a[data-file="lantern.json"]')
        page.wait_for_url(BASE + "/api/cards/lantern")
        br.close()
    print("phone tests: all passed")
finally:
    os.killpg(server.pid, 15)
    server.wait()
    shutil.rmtree(work, ignore_errors=True)
