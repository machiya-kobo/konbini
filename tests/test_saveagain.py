"""When somebody else moved the card, Archive and Won't Do on its page are refused once, with what changed, and the second
press works (0.34.5): they kept the column the page was drawn with and were refused for good. The same for every form on the
page after a change of your own that waits on the device, and without JavaScript. Real presses, in Chromium and WebKit."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig  # noqa: E402

CARDS = ("Archive", "Wontdo", "Both", "Closed", "Shut", "Menu", "Moved", "Edited", "Plain", "Reason")
board = rig.Board(["%s %s %s" % (c, e, s) for c in CARDS for e in ("chromium", "webkit") for s in rig.SIZES])
check, card = rig.check, board.card
ARCHIVE, CLOSE = "form.archiveform button", "details.wontdo form button"


def slug_of(what, label):
    engine, size = label.split()[:2]
    return "%s-%s-%s" % (what, engine, size)


def column(slug):
    return card(slug).get("board")


def reason(slug):
    return [e.get("reason") for e in board.events(slug) if e.get("outcome") == "wontdo"]


def told(tab, what):
    msg = tab.page.locator(".closeout .formmsg, .closeout + .formmsg")
    return msg.count() == 1 and msg.is_visible() and what in msg.inner_text(timeout=300)


def archive(br, size, label):
    slug, tab = slug_of("archive", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    board.api("/api/cards/" + slug, {"board": "wip"})
    tab.press(ARCHIVE)
    check(label + " told what changed", lambda: told(tab, "board changed since you opened this page (now: wip)"))
    check(label + " nothing done yet", lambda: column(slug) == "wip")
    check(label + " the column buttons know it too", lambda: tab.page.locator(".moves [value=wip]").is_disabled()
          and tab.page.locator(".moves [value=ready]").is_enabled(), 3)
    tab.press(ARCHIVE)
    check(label + " the second press works", lambda: column(slug) == "archived", 5)
    check(label + " no script errors: " + "; ".join(tab.errors), lambda: not tab.errors, 1)
    tab.ctx.close()


def wontdo(br, size, label):
    slug, tab = slug_of("wontdo", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    tab.press("details.wontdo summary")
    tab.page.fill("details.wontdo [name=reason]", "no room for it")
    for col in ("wip", "blocked"):                          # moved twice, and told each time
        board.api("/api/cards/" + slug, {"board": col})
        tab.press(CLOSE)
        check(label + " told: " + col, lambda: told(tab, "(now: %s)" % col), 5)
    check(label + " the reason stays", lambda: tab.page.input_value("details.wontdo [name=reason]") == "no room for it" and column(slug) == "blocked")
    tab.press(CLOSE)
    check(label + " then it closes, with the reason", lambda: column(slug) == "archived" and reason(slug) == ["no room for it"], 5)
    tab.ctx.close()


def both(br, size, label):
    """Told by one form, the other one works at once; and the card's own form after a move and an edit."""
    slug, tab = slug_of("both", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    board.api("/api/cards/" + slug, {"board": "wip", "next": "their step"})
    tab.page.fill("main .editform [name=next]", "my step")
    tab.press("main .editform button[type=submit]")
    msg = tab.page.locator("main .editform + .formmsg")
    check(label + " the card's form is told", lambda: "next changed" in msg.inner_text(timeout=300))
    tab.press(ARCHIVE)
    check(label + " then Archive is", lambda: told(tab, "(now: wip)"))
    tab.press("details.wontdo summary")
    tab.page.fill("details.wontdo [name=reason]", "done elsewhere")
    tab.press(CLOSE)
    check(label + " Won't Do works after that", lambda: reason(slug) == ["done elsewhere"], 5)
    tab.ctx.close()


def closed(br, size, label):
    """Somebody else archived it: Archive has nothing left to do, and a reason isn't sent round in circles."""
    slug, tab = slug_of("closed", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    board.api("/api/cards/" + slug, {"board": "archived"})
    tab.press(ARCHIVE)
    check(label + " Archive shows the archived card", lambda: tab.page.locator("p.closed").count() == 1, 5)
    slug = slug_of("shut", label)
    tab.go("/p/" + slug)
    board.api("/api/cards/" + slug, {"board": "archived"})
    tab.press("details.wontdo summary")
    tab.page.fill("details.wontdo [name=reason]", "too late")
    tab.press(CLOSE)
    check(label + " a reason: it says the card is closed", lambda: told(tab, "archived") and not told(tab, "save again"), 5)
    check(label + " and stays to be copied", lambda: tab.page.input_value("details.wontdo [name=reason]") == "too late")
    tab.ctx.close()


def menu(br, size, label):
    """The board's card menu sends no original: it works the first time."""
    slug, tab = slug_of("menu", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/")
    if size == "phone":
        tab.press('.coltabs [data-col="ready"]')
    board.api("/api/cards/" + slug, {"board": "blocked"})
    tab.press('.card[data-slug="%s"] .more' % slug)
    tab.press('dialog.sheet [data-act=archive]')
    check(label + " archived", lambda: column(slug) == "archived")
    tab.ctx.close()


def moved(br, size, label):
    """Offline, one after the other: Won't Do is based on your own move, so it isn't a conflict with yourself."""
    slug, tab = slug_of("moved", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    tab.offline(True)
    tab.press(".moves [value=wip]")
    check(label + " the move waits", lambda: tab.badge() == "1 waiting")
    tab.press("details.wontdo summary")
    tab.page.fill("details.wontdo [name=reason]", "not after all")
    tab.press(CLOSE)
    check(label + " so does the rest", lambda: tab.badge() == "2 waiting")
    tab.offline(False)
    check(label + " both arrive", lambda: column(slug) == "archived" and reason(slug) == ["not after all"], 8)
    tab.ctx.close()


def edited(br, size, label):
    """The page opened again while a change waits (the board is read but takes no change): the next one is based on it."""
    slug, tab = slug_of("edited", label), rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/p/" + slug)
    tab.page.route("**/p/*", lambda r: r.abort() if r.request.method == "POST" else r.continue_())
    tab.page.fill("main .editform [name=next]", "first")
    tab.press("main .editform button[type=submit]")
    check(label + " it waits", lambda: tab.badge() == "1 waiting")
    tab.go("/p/" + slug)
    check(label + " the form shows it", lambda: tab.badge() == "1 waiting" and tab.page.input_value("main .editform [name=next]") == "first", 5)
    tab.page.fill("main .editform [name=next]", "second")
    tab.press("main .editform button[type=submit]")
    check(label + " both wait", lambda: tab.badge() == "2 waiting")
    tab.page.unroute("**/p/*")
    tab.offline(False)
    check(label + " both arrive", lambda: card(slug)["next"] == "second", 8)
    tab.ctx.close()


def no_script(br, size, label):
    """The answer has the form again, based on the column the card is in now."""
    tab = rig.Tab(br, size, board.url, java_script_enabled=False)
    for what, button in (("plain", ARCHIVE), ("reason", CLOSE)):
        slug = slug_of(what, label)
        tab.go("/p/" + slug)
        board.api("/api/cards/" + slug, {"board": "wip"})
        if what == "reason":
            tab.press("details.wontdo summary")
            tab.page.fill("details.wontdo [name=reason]", "no script")
        tab.press(button)
        check("%s %s told" % (label, what), lambda: "(now: wip)" in tab.page.locator("main.msg p").first.inner_text(timeout=300))
        if check("%s %s has its button again" % (label, what), lambda: tab.page.locator("main.msg " + button).is_visible(), 3):
            tab.press("main.msg " + button)
            check("%s %s the second press works" % (label, what), lambda: column(slug) == "archived", 5)
    tab.ctx.close()


rig.run("save again tests", (archive, wontdo, both, closed, menu, moved, edited, no_script))
