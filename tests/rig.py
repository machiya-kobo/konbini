"""What the browser tests of waiting and refused changes share: a board of invented cards on a free port, checks that wait,
and a page in each of Chromium and WebKit (whichever of them Playwright for Python has; none of them: the test skips)."""
import atexit, json, os, shutil, socket, subprocess, sys, tempfile, textwrap, time, urllib.error, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SERVER = textwrap.dedent('''
    import sys, threading
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    threading.Thread(target=app.writer.worker, daemon=True).start()
    app.serve(int(sys.argv[2]), "tailnet")
''')
NOTE = "---\ntitle: %s\ncreated: 2026-09-01\ntags:\n  - type/project\n  - area/projects\nstatus: ready\nnext: old step\n---\n# %s\n"
SIZES = {"desktop": dict(viewport={"width": 1440, "height": 900}),
         "phone": dict(viewport={"width": 393, "height": 852}, has_touch=True, is_mobile=True)}
failed = []


class Board:
    def __init__(self, titles):
        self.work = tempfile.mkdtemp(prefix="konbini-rig-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
        os.makedirs(self.work + "/vault/Projects")
        for title in titles:
            open(self.work + "/vault/Projects/%s.md" % title, "w").write(NOTE % (title, title))
        subprocess.run(["git", "-C", self.work + "/vault", "init", "-q"], check=True)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KANBAN_", "MACHIYA_"))}
        env.update(KANBAN_REPO=self.work + "/vault", KANBAN_DB=self.work + "/k.db", KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1",
                   TZ="UTC", KANBAN_TAILNET_PORT=str(port), KANBAN_EXPORT_IDLE="1", PYTHONDONTWRITEBYTECODE="1")
        open(self.work + "/server.py", "w").write(SERVER)
        self.proc = subprocess.Popen([sys.executable, self.work + "/server.py", os.path.join(ROOT, "app"), str(port)], env=env,
                                     stdout=subprocess.DEVNULL, stderr=open(self.work + "/server.log", "w"))
        atexit.register(self.stop)
        self.url = "http://127.0.0.1:%d" % port
        for _ in range(400):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise SystemExit("the board did not start")

    def stop(self):
        self.proc.kill()
        self.proc.wait()
        shutil.rmtree(self.work, ignore_errors=True)

    def api(self, path, body=None, method="PATCH"):
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(),
                                     method="GET" if body is None else method,
                                     headers={"Content-Type": "application/json", "Origin": self.url})
        return json.load(urllib.request.urlopen(req, timeout=10))

    def card(self, slug):
        try:
            return self.api("/api/cards/" + slug)
        except urllib.error.HTTPError:
            return {}

    def events(self, slug):
        out = self.api("/api/cards/%s/events" % slug)
        return out if isinstance(out, list) else out["events"]


def check(what, test, seconds=15):
    """Waits for the condition (a busy machine); the rest of the run goes on when it fails."""
    end, got = time.monotonic() + seconds, None
    while time.monotonic() < end:
        try:
            got = test()
            if got:
                return True
        except Exception as exc:
            got = str(exc).splitlines()[0]
        time.sleep(0.1)
    failed.append(what)
    print("FAIL", what, "" if got in (None, False) else got)
    return False


class Tab:
    """One page. press() is a tap on a phone and a click on a desktop."""
    def __init__(self, browser, size, base, **kw):
        self.ctx = browser.new_context(**SIZES[size], **kw)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(8000)
        self.phone, self.base = size == "phone", base
        self.errors = []
        # (WebKit reports machiya.js measuring the page as a "ResizeObserver loop": a notice, nothing fails)
        self.page.on("pageerror", lambda e: "ResizeObserver loop" in str(e) or self.errors.append(str(e)))
        # no live updates: what the page shows stays as old as the test wants it
        self.page.add_init_script("window.EventSource = undefined")

    def go(self, path):
        for attempt in range(4):
            try:
                self.page.goto(self.base + path)
                return
            except Exception:                       # the board's own reload after a send cut it short
                if attempt == 3:
                    raise
                self.page.wait_for_timeout(300)

    def press(self, sel):
        el = self.page.locator(sel).first
        el.tap() if self.phone else el.click()

    def offline(self, on):
        self.ctx.set_offline(on)
        if not on:
            self.page.evaluate("window.dispatchEvent(new Event('online'))")

    def ops(self):
        return self.page.evaluate("KonbiniOutbox.all()")

    def badge(self):
        el = self.page.locator(".outboxbadge")
        return el.inner_text(timeout=300) if el.count() else ""


def run(name, parts):
    """parts: functions (browser, size, label), each run in both engines at both sizes."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(name + ": skipped (no Playwright for Python)")
        raise SystemExit(0)
    ran = []
    with sync_playwright() as p:
        for engine in os.environ.get("KONBINI_TEST_BROWSERS", "chromium webkit").split():
            try:
                browser = getattr(p, engine).launch()
            except Exception as exc:
                print("%s: %s skipped (%s)" % (name, engine, str(exc).splitlines()[0][:100]))
                continue
            ran.append(engine)
            for size in SIZES:
                for part in parts:
                    label = "%s %s %s:" % (engine, size, part.__name__)
                    try:
                        part(browser, size, label)
                    except Exception as exc:
                        failed.append(label)
                        print("FAIL", label, "stopped:", " ".join(str(exc).split())[:240])
            browser.close()
    assert not failed, "%d checks failed" % len(failed)
    print("%s: %s" % (name, "all passed in " + " and ".join(ran) if ran else "skipped"))
