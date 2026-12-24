"""A change made to a card the board doesn't have yet goes with that card or not at all (0.34.5): refused with its text while
the new card is refused or gone, sent to the real card once it is made, and never "Waiting" with no way to reach it. Nothing
that can't be sent holds up the next change, which goes to the board at once. Real presses, in Chromium and WebKit."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig  # noqa: E402

COMBOS = [(e, s) for e in ("chromium", "webkit") for s in rig.SIZES]
board = rig.Board(["%s %s %s" % (c, e, s) for c in ("Dismissed", "Stuck", "Mine", "Other") for e, s in COMBOS])
check, card = rig.check, board.card
LI = 'dialog.outbox li:has(b:text-is("%s"))'
STUB = '.card[data-slug^="tmp-~"]'


def names(label):
    engine, size = label.split()[:2]
    return lambda what: "%s-%s-%s" % (what, engine, size)


def column(tab, size, name):
    if size == "phone":
        tab.press('.coltabs [data-col="%s"]' % name)


def new_card(tab, title):
    tab.press("[data-newcard]:visible")
    tab.page.fill("dialog.newdlg [name=title]", title)
    tab.press("dialog.newdlg button[type=submit]")
    tab.page.locator("dialog.newdlg[open]").wait_for(state="detached")


def comment(tab, sel, text):
    tab.press(sel + " .more")
    tab.press("dialog.sheet [data-act=note]")
    tab.page.fill("dialog.sheet [name=text]", text)
    tab.press("dialog.sheet .askform button[type=submit]")
    tab.page.locator("dialog.sheet:not(.outbox)[open]").wait_for(state="detached")


def move(tab, sel, to):
    tab.press(sel + " .more")
    tab.press('dialog.sheet [data-move="%s"]' % to)
    tab.page.locator("dialog.sheet:not(.outbox)[open]").wait_for(state="detached")


def direct(tab, size, slug, label):
    """A change made online now is on the board, not in the outbox."""
    column(tab, size, "ready")
    before = len(tab.ops())
    move(tab, '.card[data-slug="%s"]' % slug, "wip")
    check(label + " the next change goes straight to the board", lambda: card(slug)["board"] == "wip" and len(tab.ops()) == before, 4)


def refused(br, size, label, title):
    """A new card with a title that is too long, a comment and a move on it, all made offline, then sent."""
    tab = rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/")
    tab.offline(True)
    new_card(tab, title)
    column(tab, size, "backlog")
    comment(tab, STUB, "said on a train")
    move(tab, STUB, "ready")
    check(label + " three wait", lambda: tab.badge() == "3 waiting")
    tab.offline(False)
    check(label + " all three are refused", lambda: tab.badge() == "3 to check")
    tab.page.wait_for_timeout(2500)                             # the page's own reload after a send
    tab.press(".outboxbadge")
    return tab


def dismissed(br, size, label):
    title = "d" * 130
    tab, li = refused(br, size, label, title), LI % title
    page = tab.page
    changes = page.locator(li).filter(has_not=page.locator("[name=title]"))
    check(label + " the changes have no Send Again", lambda: changes.count() == 2 and changes.locator("[data-again]").count() == 0, 3)
    check(label + " but Dismiss, and their text", lambda: changes.locator("[data-drop]").count() == 2
          and changes.locator("[name=comment]").input_value(timeout=300) == "said on a train", 3)
    check(label + " and why", lambda: "goes with it" in changes.first.inner_text(timeout=300), 3)
    again = changes.locator("[data-again]")                     # the way into the trap, where there is one
    if again.count():
        again.first.tap() if tab.phone else again.first.click()
        page.wait_for_timeout(700)
    create = page.locator(li).filter(has=page.locator("[name=title]")).locator("[data-drop]")
    create.tap() if tab.phone else create.click()
    check(label + " the card dismissed: nothing waits", lambda: [o["state"] for o in tab.ops()] == ["refused"] * 2, 5)
    check(label + " the text is still there", lambda: page.locator("dialog.outbox [name=comment]").input_value(timeout=300) == "said on a train"
          and "isn't here any more" in page.locator("dialog.outbox").inner_text(), 3)
    check(label + " its stand-in is off the board", lambda: page.locator(STUB).count() == 0, 3)
    tab.press("dialog.outbox .close")
    direct(tab, size, names(label)("dismissed"), label)
    if page.locator("dialog[open]").count() == 0:
        tab.press(".outboxbadge")
    for _ in range(2):
        tab.press("dialog.outbox [data-drop]")
        page.wait_for_timeout(300)
    check(label + " and everything can be dismissed", lambda: tab.ops() == [] and tab.badge() == "", 4)
    check(label + " no script errors: " + "; ".join(tab.errors), lambda: not tab.errors, 1)
    tab.ctx.close()


def put_right(br, size, label):
    """The card sent again, with a shorter title: its changes go to the card the board made."""
    long, slug = "p" * 130, names(label)("put-right")
    tab = refused(br, size, label, long)
    tab.page.fill("dialog.outbox [name=title]", slug.replace("-", " "))
    tab.press("dialog.outbox li:has([name=title]) [data-again]")
    check(label + " the card is made, moved and commented", lambda: card(slug).get("board") == "ready"
          and [e.get("body") for e in board.events(slug) if e["type"] == "comment"] == ["said on a train"], 8)
    check(label + " nothing is left", lambda: tab.ops() == [], 5)
    tab.ctx.close()


def stored(tab, *ops):
    """Entries as an older version left them."""
    tab.page.evaluate("""(ops) => new Promise((done, no) => { const r = indexedDB.open("konbini-outbox", 1); r.onerror = no;
        r.onsuccess = () => { const t = r.result.transaction("ops", "readwrite"); t.oncomplete = () => { r.result.close(); done(1); };
          for (const op of ops) t.objectStore("ops").add(Object.assign({ at: new Date().toISOString(), state: "waiting" }, op)); }; })""", list(ops))


OLD = "tmp-mxzk3p8qa1b2c"                                          # as 0.34.4 made them


def old_change(text):
    return {"kind": "form", "slug": OLD, "title": "An old idea", "label": "Comment: " + text, "mine": {"board": "wip"},
            "body": {"board": "wip", "o_board": "backlog", "comment": text}}


def old_create(title):
    return {"kind": "create", "slug": OLD, "tmp": OLD, "title": title, "label": "New card",
            "body": {"title": title, "area": "projects", "board": "backlog"}}


def old_style(br, size, label):
    """An older version's new card and a change to it, still waiting: both go through. Refused, they are never stuck."""
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), names(label)("old-style")
    tab.go("/")
    stored(tab, old_create(slug.replace("-", " ")), old_change("from before"))
    tab.go("/")
    check(label + " both go through", lambda: card(slug).get("board") == "wip" and tab.ops() == []
          and "from before" in [e.get("body") for e in board.events(slug)], 8)
    tab.page.wait_for_timeout(2500)
    stored(tab, old_create("o" * 130), old_change("not lost"))
    tab.go("/")
    check(label + " refused together", lambda: tab.badge() == "2 to check", 8)
    tab.page.wait_for_timeout(2500)
    tab.press(".outboxbadge")
    check(label + " no Send Again without its card", lambda: tab.page.locator("dialog.outbox [data-again]").count() == 1, 3)
    tab.press("dialog.outbox li:has([name=title]) [data-drop]")
    check(label + " the card dismissed, its text is still there", lambda: [o["state"] for o in tab.ops()] == ["refused"]
          and tab.page.input_value("dialog.outbox [name=comment]", timeout=300) == "not lost", 4)
    tab.press("dialog.outbox [data-drop]")
    check(label + " and can be dismissed", lambda: tab.ops() == [], 4)
    tab.ctx.close()


def stuck(br, size, label):
    """An outbox an older version left behind: a waiting change to a card nobody will make."""
    tab = rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/")
    stored(tab, {"kind": "form", "slug": OLD, "title": "An old idea", "label": "Comment: kept words", "mine": {},
                 "body": {"comment": "kept words", "client_id": "c0ffee00-0000-4000-8000-000000000045"}})
    tab.go("/")
    check(label + " it is to check, not waiting", lambda: tab.badge() == "1 to check", 5)
    tab.page.wait_for_timeout(2500)
    direct(tab, size, names(label)("stuck"), label)
    tab.press(".outboxbadge")
    check(label + " with its text", lambda: tab.page.input_value("dialog.outbox [name=comment]", timeout=300) == "kept words", 3)
    if tab.page.locator("dialog.outbox [data-drop]").count():
        tab.press("dialog.outbox [data-drop]")
    check(label + " and can be dismissed", lambda: tab.ops() == [], 3)
    tab.ctx.close()


def later(br, size, label):
    """A change to the stand-in after its card was refused is kept with it, and goes with it."""
    tab = rig.Tab(br, size, board.url, service_workers="block")
    slug = names(label)("later")
    tab.go("/")
    tab.offline(True)
    new_card(tab, "l" * 130)
    tab.offline(False)
    check(label + " refused", lambda: tab.badge() == "1 to check")
    tab.page.wait_for_timeout(2500)
    column(tab, size, "backlog")
    try:
        comment(tab, STUB, "an afterthought")
    except Exception:                                           # the board was asked for a card it doesn't have
        tab.go("/")
    check(label + " kept with it", lambda: [o["state"] for o in tab.ops()] == ["refused"] * 2 and "not saved" in tab.page.inner_text(STUB), 4)
    tab.press(".outboxbadge")
    tab.page.fill("dialog.outbox [name=title]", slug.replace("-", " "))
    tab.press("dialog.outbox li:has([name=title]) [data-again]")
    check(label + " sent with it", lambda: "an afterthought" in [e.get("body") for e in board.events(slug)], 6)
    tab.ctx.close()


def just_sent(br, size, label):
    """The card's menu is open while it is sent: what is pressed then is a change to the board's card."""
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), names(label)("just-sent")
    tab.go("/")
    tab.offline(True)
    new_card(tab, slug.replace("-", " "))
    column(tab, size, "backlog")
    tab.press(STUB + " .more")
    tab.offline(False)
    check(label + " sent", lambda: card(slug) and tab.ops() == [])
    tab.page.wait_for_timeout(300)
    tab.press('dialog.sheet [data-move="wip"]')
    check(label + " moved", lambda: card(slug)["board"] == "wip" and tab.ops() == [], 5)
    tab.ctx.close()


def conflict(br, size, label):
    """One card's conflict waits for the person: changes to other cards don't."""
    name = names(label)
    tab = rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/")
    tab.offline(True)
    column(tab, size, "ready")
    move(tab, '.card[data-slug="%s"]' % name("mine"), "done")
    board.api("/api/cards/" + name("mine"), {"board": "blocked"})
    tab.offline(False)
    check(label + " a conflict", lambda: tab.badge() == "1 to check")
    tab.page.wait_for_timeout(2500)
    direct(tab, size, name("other"), label)
    column(tab, size, "blocked")
    comment(tab, '.card[data-slug="%s"]' % name("mine"), "after mine")
    check(label + " the same card's next change waits behind it", lambda: tab.badge() == "1 waiting · 1 to check", 4)
    tab.press(".outboxbadge")
    tab.press("dialog.outbox [data-keep]")
    check(label + " both go once it is decided", lambda: card(name("mine"))["board"] == "done" and tab.ops() == []
          and "after mine" in [e.get("body") for e in board.events(name("mine"))], 8)
    tab.ctx.close()


rig.run("new card waits tests", (dismissed, put_right, stuck, old_style, later, just_sent, conflict))
