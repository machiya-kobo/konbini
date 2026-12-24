"""A save that is refused keeps what was typed (0.34.4): the board's inline Next field, the card menu's comment, reason and
next step, the card's form, New Card, a change that waited on the device, and every form without JavaScript. The text stays
where it was typed, with the reason next to it, and saves once it is put right. In Chromium with Playwright for Python, at
desktop and phone size; it says so and skips otherwise."""
import json, os, shutil, socket, subprocess, sys, tempfile, textwrap, time, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SERVER = textwrap.dedent('''
    import sys, threading
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    update = app.writer.update
    def broken(slug, fields, *a, **k):
        if fields.get("next") == "break the board":
            raise RuntimeError("a fault in the board")
        return update(slug, fields, *a, **k)
    app.writer.update = broken
    threading.Thread(target=app.writer.worker, daemon=True).start()
    app.serve(int(sys.argv[2]), "tailnet")
''')
NOTE = "---\ntitle: %s\ncreated: 2026-09-01\ntags:\n  - type/project\n  - area/projects\nstatus: ready\n%s---\n# %s\n"
LONG = "Sand the frame, then oil it. " * 18                                   # 522 characters: the board keeps 500
WHY = "next is too long: %d characters, the board keeps 500" % len(LONG.strip())

work = tempfile.mkdtemp(prefix="konbini-keeptext-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
os.makedirs(work + "/vault/Projects")
for name in ("Kite", "Lamp", "Boat", "Drum", "Tent"):
    open(work + "/vault/Projects/%s.md" % name, "w").write(NOTE % (name, "" if name == "Lamp" else "next: old step\n", name))
subprocess.run(["git", "-C", work + "/vault", "init", "-q"], check=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith(("KANBAN_", "MACHIYA_"))}
env.update(KANBAN_REPO=work + "/vault", KANBAN_DB=work + "/k.db", KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1", TZ="UTC",
           KANBAN_TAILNET_PORT=str(port), KANBAN_EXPORT_IDLE="1", PYTHONDONTWRITEBYTECODE="1")
open(work + "/server.py", "w").write(SERVER)
server = subprocess.Popen([sys.executable, work + "/server.py", os.path.join(ROOT, "app"), str(port)], env=env,
                          stdout=subprocess.DEVNULL, stderr=open(work + "/server.log", "w"))
BASE = "http://127.0.0.1:%d" % port


def api(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 method="GET" if body is None else "PATCH", headers={"Content-Type": "application/json", "Origin": BASE})
    return json.load(urllib.request.urlopen(req, timeout=10))


card = lambda slug: api("/api/cards/" + slug)
def comments(slug):
    out = api("/api/cards/%s/events" % slug)
    return [e.get("body") for e in (out if isinstance(out, list) else out["events"]) if e["type"] == "comment"]


failed = []
def check(what, test):
    """A check that waits up to 15 s for its condition (a busy machine); the rest of the run goes on when it fails."""
    end, got = time.monotonic() + 15, None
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


def part(name, fn, *args):
    try:
        fn(*args)
    except Exception as exc:
        failed.append(name)
        print("FAIL", name, "stopped:", str(exc).splitlines()[0][:160])


try:
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.05)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("kept text tests: skipped (no Playwright for Python)")
        raise SystemExit(0)
    with sync_playwright() as p:
        try:
            br = getattr(p, os.environ.get("KONBINI_TEST_BROWSER", "chromium")).launch()
        except Exception as exc:
            print("kept text tests: skipped (%s)" % str(exc).splitlines()[0][:120])
            raise SystemExit(0)
        SIZES = {"desktop": dict(viewport={"width": 1440, "height": 900}),
                 "phone": dict(viewport={"width": 393, "height": 852}, has_touch=True, is_mobile=True)}

        def new_page(size, **kw):
            kw.setdefault("service_workers", "block")
            page = br.new_context(**SIZES[size], **kw).new_page()
            page.set_default_timeout(15000)
            page.on("dialog", lambda d: d.accept(page.answer) if d.type == "prompt" else d.accept())     # the old menu's prompt()
            page.answer = ""
            return page

        def go(page, url):
            """A navigation, again if the board's own reload after a save cut it short."""
            for attempt in range(4):
                try:
                    page.goto(url)
                    return
                except Exception as exc:
                    if attempt == 3 or not ("interrupted" in str(exc) or "ERR_ABORTED" in str(exc)):
                        raise
                    page.wait_for_timeout(300)

        def inline(size):
            """The Next field on the board."""
            api("/api/cards/kite", {"next": "old step"})
            page = new_page(size)
            go(page, BASE + "/")
            one, field, msg = page.locator('.card[data-slug="kite"]'), page.locator("input.inline-next"), page.locator(".card .formmsg")
            for text, why in ((LONG.strip(), WHY), ("break the board", "")):
                one.locator(".next").click()
                field.fill(text)
                page.keyboard.press("Enter")
                check(size + " the field stays open: " + (why or "a fault"), lambda: field.input_value(timeout=300) == text)
                check(size + " with the reason next to it: " + (why or "a fault"), lambda: "Not saved" in msg.inner_text(timeout=300) and why in msg.inner_text(timeout=300))
                if field.count():
                    field.blur()                                       # tapping away afterwards doesn't lose it either
                    page.wait_for_timeout(300)
                    check(size + " and after tapping away", lambda: field.input_value(timeout=300) == text)
                    if why:                                            # somebody else's change must not reload the page under it
                        api("/api/cards/drum", {"next": "a step %s" % size})
                        page.wait_for_timeout(2500)
                        check(size + " and when the board changes", lambda: field.input_value(timeout=300) == text)
                    field.focus()
                    page.keyboard.press("Escape")
                    check(size + " Escape gives it up", lambda: field.count() == 0 and one.locator(".next").inner_text() == "next: old step" and not msg.count())
            one.locator(".next").click()
            field.fill(LONG.strip())
            page.keyboard.press("Enter")
            page.wait_for_timeout(300)
            field.fill("a shorter step")
            page.keyboard.press("Enter")
            check(size + " put right, it saves", lambda: card("kite")["next"] == "a shorter step" and field.count() == 0 and msg.count() == 0)
            # a paste is not cut to a maxlength without a word
            one.locator(".next").click()
            check(size + " no maxlength", lambda: field.get_attribute("maxlength") is None)
            page.context.close()

        def lost_connection(size):
            """Offline, in a browser that can't keep the change (no IndexedDB): it stays in the field."""
            page = new_page(size)
            page.add_init_script("Object.defineProperty(window, 'indexedDB', { get: () => undefined })")
            go(page, BASE + "/")
            page.route("**/api/cards/**", lambda r: r.abort())
            page.locator('.card[data-slug="boat"] .next').click()
            field = page.locator("input.inline-next")
            field.fill("typed in a tunnel")
            page.keyboard.press("Enter")
            check(size + " offline, the field stays", lambda: field.input_value(timeout=300) == "typed in a tunnel"
                  and "offline" in page.locator(".card .formmsg").inner_text(timeout=300))
            page.context.close()

        def menu(size):
            """The card menu's comment, reason and (for a card without one) next step."""
            page = new_page(size)
            go(page, BASE + "/")
            sheet = page.locator("dialog.sheet[open]")
            for slug, act, long, fine, why, saved in (
                    ("lamp", "note", "k" * 2005, "a remark", "comment is too long: 2005 characters, the board keeps 2000", lambda: comments("lamp") == ["a remark"]),
                    ("lamp", "next", LONG.strip(), "buy a bulb", WHY, lambda: card("lamp")["next"] == "buy a bulb"),
                    ("tent" if size == "phone" else "drum", "wontdo", "r" * 303, "no room", "reason is too long: 303 characters, the board keeps 300",
                     lambda: card("tent" if size == "phone" else "drum")["board"] == "archived")):
                if size == "phone" and slug == "lamp":
                    if act == "note":
                        saved = lambda: comments("lamp") == ["a remark", "a remark"]
                    else:                                              # the desktop half gave it a next step by now
                        continue
                page.answer = long
                page.locator('.card[data-slug="%s"] .more' % slug).click()
                sheet.locator("[data-act=%s]" % act).click()
                box = sheet.locator("form [name=text]")
                if box.count():
                    box.fill(long)
                    sheet.locator("form button[type=submit]").click()
                check("%s menu %s: the text stays" % (size, act), lambda: box.input_value(timeout=300) == long)
                check("%s menu %s: with the reason" % (size, act), lambda: why in sheet.locator(".formmsg").inner_text(timeout=300))
                if not box.count():
                    go(page, BASE + "/")
                    continue
                page.mouse.click(5, 5)                                 # a tap beside the sheet doesn't throw it away
                check("%s menu %s: a tap beside it" % (size, act), lambda: box.input_value(timeout=300) == long)
                box.fill(fine)
                sheet.locator("form button[type=submit]").click()
                check("%s menu %s: put right, it saves" % (size, act), saved)
                check("%s menu %s: and closes" % (size, act), lambda: page.locator("dialog.sheet[open]").count() == 0)
                go(page, BASE + "/")
            page.context.close()

        def forms(size):
            """The card's form and New Card, with JavaScript."""
            page = new_page(size)
            api("/api/cards/boat", {"next": "old step", "summary": ""})
            go(page, BASE + "/p/boat")
            form = page.locator("main form.editform")
            form.locator("[name=next]").fill("my step")
            form.locator("[name=comment]").fill("c" * 2100)
            form.locator("button[type=submit]").click()
            msg = page.locator("main .formmsg")
            check(size + " form: the numbers", lambda: "comment is too long: 2100 characters, the board keeps 2000" in msg.inner_text(timeout=300))
            def below():
                a, b = form.bounding_box(), msg.bounding_box()
                return 0 <= b["y"] - a["y"] - a["height"] < 30
            check(size + " form: the reason right under it", below)
            check(size + " form: nothing saved, nothing lost", lambda: card("boat")["next"] == "old step"
                  and form.locator("[name=comment]").input_value(timeout=300) == "c" * 2100)
            # changed meanwhile: yours stays, and saving again takes it (and only it)
            api("/api/cards/boat", {"next": "their step", "summary": "their summary"})
            form.locator("[name=comment]").fill("why " + size)
            form.locator("button[type=submit]").click()
            check(size + " form: a conflict", lambda: "their step" in msg.inner_text(timeout=300) and form.locator("[name=next]").input_value() == "my step")
            form.locator("button[type=submit]").click()
            check(size + " form: saved the second time", lambda: card("boat")["next"] == "my step" and card("boat")["summary"] == "their summary"
                  and "why " + size in comments("boat"))
            go(page, BASE + "/")
            page.locator("[data-newcard]:visible").first.click()
            dlg = page.locator("dialog.newdlg")
            dlg.locator("[name=title]").fill("t" * 130)
            dlg.locator("summary").click()
            dlg.locator("[name=description]").fill("Two lines\nof it")
            dlg.locator("button[type=submit]").click()
            check(size + " new card: the numbers, and the text", lambda: "title is too long: 130 characters, the board keeps 120" in dlg.locator(".formmsg").inner_text(timeout=300)
                  and dlg.locator("[name=description]").input_value() == "Two lines\nof it")
            check(size + " new card: still open, so that it can be read", lambda: dlg.is_visible() and dlg.locator(".formmsg").is_visible()
                  and dlg.locator("[name=description]").is_visible())
            title = "A kept card " + size
            dlg.locator("[name=title]").fill(title)
            dlg.locator("button[type=submit]").click()
            check(size + " new card: put right, it saves", lambda: page.evaluate("location.pathname") == "/p/a-kept-card-" + size and card("a-kept-card-" + size)["title"] == title)
            page.context.close()

        def no_script(size):
            """Without JavaScript the browser shows the board's answer: the form again, as it was typed."""
            page = new_page(size, java_script_enabled=False)
            go(page, BASE + "/p/tent" if size == "desktop" else BASE + "/p/boat")
            slug = page.url.split("/")[-1]
            main = page.locator("main form.editform")
            main.locator("[name=next]").fill("n" * 510)
            main.locator("[name=description]").fill("What it is\nand why")
            main.locator("[name=comment]").fill("said without a script")
            main.locator("button[type=submit]").click()
            check(size + " no script: the reason", lambda: "next is too long: 510 characters" in page.locator("main.msg p").first.inner_text(timeout=300))
            check(size + " no script: the text", lambda: main.locator("[name=next]").input_value(timeout=300) == "n" * 510
                  and main.locator("[name=description]").input_value() == "What it is\nand why" and main.locator("[name=comment]").input_value() == "said without a script")
            main.locator("[name=next]").fill("short " + size)
            main.locator("button[type=submit]").click()
            check(size + " no script: put right, it saves", lambda: card(slug)["next"] == "short " + size and "said without a script" in comments(slug)
                  and card(slug)["description"] == "What it is\nand why")
            page.context.close()

        def waited(size):
            """A change that waited on the device and was then refused: its text can be read, put right and sent."""
            page = new_page(size, service_workers="allow")
            go(page, BASE + "/p/kite")
            page.context.set_offline(True)
            form = page.locator("main form.editform")
            form.locator("[name=summary]").fill("s" * 520)
            form.locator("[name=comment]").fill("written on a train")
            form.locator("button[type=submit]").click()
            check(size + " waits", lambda: "1 waiting" in page.locator(".outboxbadge").inner_text(timeout=300))
            page.context.set_offline(False)
            page.evaluate("window.dispatchEvent(new Event('online'))")
            check(size + " refused", lambda: "1 to check" in page.locator(".outboxbadge").inner_text(timeout=300))
            page.wait_for_timeout(2000)                                # the page's own reload after a send
            page.locator(".outboxbadge").click()
            box = page.locator("dialog.outbox [name=summary]")
            check(size + " the refused text is there", lambda: box.input_value(timeout=300) == "s" * 520
                  and page.locator("dialog.outbox [name=comment]").input_value(timeout=300) == "written on a train")
            box.fill("a summary from " + size)
            page.locator("dialog.outbox [data-again]").click()
            check(size + " put right, it is sent", lambda: card("kite")["summary"] == "a summary from " + size and "written on a train" in comments("kite"))
            page.context.close()

        def after_a_send(size):
            """The page reads itself again shortly after a send: not under a card somebody has begun to write by then."""
            page = new_page(size, service_workers="allow")
            page.add_init_script("window.EventSource = undefined")     # no live update: that reload looks before it goes
            go(page, BASE + "/")
            page.wait_for_timeout(500)
            page.context.set_offline(True)
            page.locator('.card[data-slug="boat"] .next').click()
            page.locator("input.inline-next").fill("sent later, " + size)
            page.keyboard.press("Enter")
            check(size + " it waits", lambda: "1 waiting" in page.locator(".outboxbadge").inner_text(timeout=300))
            page.context.set_offline(False)
            page.evaluate("window.dispatchEvent(new Event('online'))")
            page.locator(".toast:has-text('Sent 1 change')").wait_for()
            page.locator("[data-newcard]:visible").first.click()
            title = page.locator("dialog.newdlg [name=title]")
            title.fill("begun at once")
            page.wait_for_timeout(3500)
            check(size + " a card begun right after a send", lambda: title.input_value(timeout=300) == "begun at once" and card("boat")["next"] == "sent later, " + size)
            page.context.close()

        for size in SIZES:
            for fn in (inline, lost_connection, menu, forms, no_script, waited, after_a_send):
                part("%s %s" % (size, fn.__name__), fn, size)
        br.close()
    assert not failed, "%d checks failed" % len(failed)
    print("kept text tests: all passed")
finally:
    server.kill()
    server.wait()
    shutil.rmtree(work, ignore_errors=True)
