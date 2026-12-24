"""A card's text is never shortened by saving it (0.34.3). A card shows the start of a long next step: opening the field
(a tap on the line, or Edit next in the card's menu) starts from the whole text, and closing it unchanged saves nothing.
The board keeps 500 characters of a next step: a longer one is refused, never cut, and one that is already longer in the
note stays whole when another field is saved. The browser half needs Playwright for Python; it says so and skips otherwise."""
import json, os, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
from store import Store  # noqa: E402
from writer import Writer, WriteError  # noqa: E402

LONG = ("Cut the second set from the thicker sheet: the first bent at the corner after two days. Then measure again, compare "
        "with the table in the note, and only drill once both agree. Alder has the drawing, and the last word.")
assert 180 < len(LONG) < 500 and "  " not in LONG

# -- the writer ----------------------------------------------------------------------------------------------------
d = tempfile.mkdtemp(prefix="konbini-next-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
os.makedirs(d + "/Projects")
over = {"next": "word " * 130 + "end", "summary": "word " * 150 + "end", "waiting": "word " * 80 + "end"}     # 653, 753 and 403
note = ("---\ntitle: Over\ntags:\n  - type/project\n  - area/projects\nstatus: ready\n%s---\n# Over\n"
        % "".join("%s: %s\n" % kv for kv in over.items()))
open(d + "/Projects/Over.md", "w").write(note)
subprocess.run(["git", "-C", d, "init", "-q"], check=True)
st = Store(d + "/db/k.db", d)
st.rebuild()
w = Writer(st)
read = lambda: open(d + "/Projects/Over.md").read()

# the card form sends every field: what nobody changed stays as the note has it, whatever its length
w.update("over", {"title": "Over", "next": over["next"], "summary": over["summary"], "blocked_by": over["waiting"], "priority": "high"},
         "me", "test")
for key, value in over.items():
    assert "%s: %s\n" % (key, value) in read(), "%s was shortened by a save that didn't change it" % key
assert set(st.events(card="over", limit=1)[0]["changes"]) == {"priority"}
# a new text over the limit is refused with the numbers, and nothing is written
before = read()
for key, limit in (("next", 500), ("summary", 500), ("blocked_by", 300), ("title", 120)):
    for n, ok in ((limit, True), (limit + 1, False)):
        try:
            w.update("over", {key: "x" * n}, "me", "test")
            assert ok, "%s: %d characters were accepted" % (key, n)
            assert "x" * n in read()
            open(d + "/Projects/Over.md", "w").write(before)
            w.reindex("Projects/Over.md", "over")
        except WriteError as e:
            assert not ok and e.status == 422 and str(limit) in str(e) and str(n) in str(e), (key, n, e)
            assert read() == before, key
shutil.rmtree(d)

# -- the browser ---------------------------------------------------------------------------------------------------
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("next text tests: the browser half skipped (no Playwright for Python)")
    raise SystemExit(0)
work = tempfile.mkdtemp(prefix="konbini-next-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
subprocess.run([os.path.join(ROOT, "tools", "demo-vault"), work + "/vault"], check=True, capture_output=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, KANBAN_REPO=work + "/vault", KANBAN_REPO_SUBDIR="personal", KANBAN_DB=work + "/k.db",
           KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1", KANBAN_TAILNET_PORT=str(port), TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
for k in [k for k in env if k.startswith(("KANBAN_NIWA", "KANBAN_KURA", "KANBAN_NOGON", "KANBAN_HISTER", "MACHIYA_"))]:
    del env[k]
server = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "app.py")], env=env, start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
BASE = "http://127.0.0.1:%d" % port


def api(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 method="GET" if body is None else "PATCH",
                                 headers={"Content-Type": "application/json", "Origin": BASE})
    return json.load(urllib.request.urlopen(req, timeout=10))


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/healthz", timeout=10).read()
            break
        except OSError:
            time.sleep(0.5)
    api("/api/cards/lantern", {"next": LONG})
    now = lambda: api("/api/cards/lantern")["next"]
    assert now() == LONG
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as exc:
            print("next text tests: the browser half skipped (%s)" % str(exc).splitlines()[0][:120])
            raise SystemExit(0)
        for w_, h in ((1440, 900), (393, 852)):
            ctx = br.new_context(viewport={"width": w_, "height": h}, has_touch=w_ < 760, is_mobile=w_ < 760, service_workers="block")
            page = ctx.new_page()
            page.set_default_timeout(8000)
            sent = []
            page.on("request", lambda r: sent.append(r.method) if r.method != "GET" and "/api/cards/" in r.url else None)
            field = page.locator("input.inline-next")

            def tap(card):
                card.locator(".next").click()

            def menu(card):
                card.locator(".more").click()
                page.locator("dialog.sheet[open] [data-act=next]").click()

            for path in ("/", "/now", "/search?q=lantern"):
                for way in (tap, menu):
                    where = (w_, path, way.__name__)
                    page.goto(BASE + path)
                    card = page.locator('.card[data-slug="lantern"]').first
                    if w_ < 760 and path == "/":                  # the phone shows one column at a time
                        page.locator('.coltabs [data-col="%s"]' % card.get_attribute("data-board")).click()
                    shown = card.locator(".next").inner_text()
                    assert shown.endswith("...") and len(shown) < 160, (where, "the card shows the start", shown)
                    way(card)
                    assert field.input_value() == LONG, (where, "the field holds", field.input_value())
                    field.blur()                                 # tapped away, nothing typed
                    card.locator(".next").wait_for()
                    way(card)
                    page.keyboard.press("Enter")
                    card.locator(".next").wait_for()
                    page.wait_for_timeout(150)
                    assert sent == [] and now() == LONG, (where, "saved without a change", sent, now())
            # a real change is saved whole, and the next edit starts from it
            tap(card)
            field.fill(LONG + " Then paint it.")
            page.keyboard.press("Enter")
            card.locator(".next").wait_for()
            assert now() == LONG + " Then paint it."
            tap(card)
            assert field.input_value() == LONG + " Then paint it."
            page.keyboard.press("Escape")
            assert field.count() == 0 and now() == LONG + " Then paint it."
            assert sent == ["PATCH"], sent
            tap(card)
            assert field.get_attribute("maxlength") is None, "a field with a limit cuts a paste without a word (0.34.4)"
            page.keyboard.press("Escape")
            # the card's own page: its field holds the whole text, and saving the form keeps it
            page.goto(BASE + "/p/lantern")
            own = page.locator("form [name=next]").first
            assert own.input_value() == LONG + " Then paint it." and own.get_attribute("maxlength") is None
            api("/api/cards/lantern", {"next": LONG})
            ctx.close()
        br.close()
    print("next text tests: all passed")
finally:
    os.killpg(server.pid, signal.SIGTERM)
    server.wait()
    shutil.rmtree(work, ignore_errors=True)
