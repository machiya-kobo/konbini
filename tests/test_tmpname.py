"""A card whose own slug begins "tmp-" ("Tmp cleanup") is the board's card, not the stand-in of one made on this device
(0.34.5): moved, edited, commented on, dragged and archived from the board like any other, online and offline. Real presses,
in Chromium and WebKit."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig  # noqa: E402

board = rig.Board(["%s %s %s" % (c, e, s) for c in ("Tmp cleanup", "Tmp away", "Tmp drag") for e in ("chromium", "webkit") for s in rig.SIZES])
check, card = rig.check, board.card


def names(label):
    engine, size = label.split()[:2]
    return lambda what: "%s-%s-%s" % (what, engine, size)


def column(tab, size, name):
    if size == "phone":
        tab.press('.coltabs [data-col="%s"]' % name)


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


def tmp_card(br, size, label):
    """A card of the board's whose slug begins "tmp-" is a card like any other, online and offline."""
    name = names(label)
    for slug, away in ((name("tmp-cleanup"), False), (name("tmp-away"), True)):
        tab, sel = rig.Tab(br, size, board.url, service_workers="block"), '.card[data-slug="%s"]' % slug
        say = "%s %s" % (label, "offline and back:" if away else "online:")
        tab.go("/")
        column(tab, size, "ready")
        if away:
            tab.offline(True)
        tab.press(sel + " .more")
        check(say + " its menu has Archive and Open card", lambda: tab.page.locator("dialog.sheet [data-act=archive]").count() == 1
              and tab.page.get_by_text("Open card").count() == 1, 2)
        tab.press("dialog.sheet .close")
        comment(tab, sel, "about it")
        tab.press(sel + " .next")
        tab.page.fill("input.inline-next", "sort the box")
        tab.page.keyboard.press("Enter")
        tab.page.locator("input.inline-next").wait_for(state="detached")
        move(tab, sel, "wip")
        if away:
            check(say + " three wait", lambda: tab.badge() == "3 waiting", 4)
            tab.offline(False)
        check(say + " a comment, a next step and a move", lambda: (card(slug)["board"], card(slug)["next"]) == ("wip", "sort the box")
              and "about it" in [e.get("body") for e in board.events(slug)] and tab.ops() == [], 6)
        tab.page.wait_for_timeout(2500)
        column(tab, size, "wip")
        if away:
            tab.offline(True)
        tab.press(sel + " .more")
        if tab.page.locator("dialog.sheet [data-act=archive]").count():
            tab.press("dialog.sheet [data-act=archive]")
            tab.page.wait_for_timeout(300)
        if away:
            tab.offline(False)
        check(say + " Archive", lambda: card(slug)["board"] == "archived" and tab.ops() == [], 6)
        tab.ctx.close()


def tmp_drag(br, size, label):
    """Dragged to another column, it is ordered there like the others."""
    if size == "phone":
        return                                                     # one column at a time: nothing to drag it to
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), names(label)("tmp-drag")
    tab.go("/")
    tab.page.wait_for_function("!!window.Sortable")
    tab.page.wait_for_timeout(500)
    a = tab.page.locator('.card[data-slug="%s"] .title' % slug)
    a.scroll_into_view_if_needed()
    a, b = a.bounding_box(), tab.page.locator(".lane .col.col-blocked").first.bounding_box()
    mouse = tab.page.mouse
    mouse.move(a["x"] + 10, a["y"] + 5)
    mouse.down()
    for i in range(1, 13):
        mouse.move(a["x"] + 10 + (b["x"] + 60 - a["x"] - 10) * i / 12, a["y"] + 5 + 3 * (i % 2))
        tab.page.wait_for_timeout(40)
    mouse.up()
    check(label + " moved", lambda: card(slug)["board"] == "blocked" and tab.ops() == [], 5)
    tab.ctx.close()


rig.run("tmp name tests", (tmp_card, tmp_drag))
