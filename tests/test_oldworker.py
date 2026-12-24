"""An update leaves the last version's service worker running beside the new page for a while. It sends what waits with its
own outbox.js (tests/outbox-0.34.3.js, that version's file as it was): a new card made on the new page, and the changes to
it, must all arrive (0.34.6). Real presses, in Chromium and WebKit; the old code runs in an empty page of the same origin,
where it does what the worker did."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig  # noqa: E402

OLD = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "outbox-0.34.3.js")).read()
STUB = ".card.queued"
board = rig.Board(["Something else"])
check, card = rig.check, board.card


def filled(br, size, title):
    """The new page, offline: a new card, and a next step and a comment on it."""
    tab = rig.Tab(br, size, board.url, service_workers="block")
    tab.go("/")
    tab.offline(True)
    tab.press("[data-newcard]:visible")
    tab.page.fill("dialog.newdlg [name=title]", title)
    tab.press("dialog.newdlg button[type=submit]")
    tab.page.locator("dialog.newdlg[open]").wait_for(state="detached")
    if size == "phone":
        tab.press('.coltabs [data-col="backlog"]')
    for act, text in (("next", "find the box"), ("note", "said on a train")):
        tab.press(STUB + " .more")
        tab.press("dialog.sheet [data-act=%s]" % act)
        tab.page.fill("dialog.sheet [name=text]", text)
        tab.press("dialog.sheet .askform button[type=submit]")
        tab.page.locator("dialog.sheet[open]").wait_for(state="detached")
    return tab


def old_flush(tab):
    """What the old worker does when the connection is back, before the page is looked at again."""
    other = tab.ctx.new_page()
    tab.page.goto("about:blank")
    tab.ctx.set_offline(False)
    other.goto(board.url + "/healthz")
    other.evaluate(OLD)
    other.evaluate("KonbiniOutbox.flush().then(() => 1)")
    other.close()


def arrives(br, size, label):
    slug = "-".join(["old", "worker"] + label.split()[:2])
    tab = filled(br, size, slug.replace("-", " "))
    check(label + " three wait", lambda: tab.badge() == "3 waiting")
    old_flush(tab)
    check(label + " the old worker made the card", lambda: card(slug).get("board") == "backlog", 5)
    tab.go("/")
    check(label + " the next step and the comment are on it", lambda: card(slug)["next"] == "find the box"
          and "said on a train" in [e.get("body") for e in board.events(slug)], 8)
    check(label + " nothing is left", lambda: tab.ops() == [] and tab.badge() == "", 4)
    tab.ctx.close()


def refused(br, size, label):
    """The old worker is told that the card can't be made: the new page has it all, to put right and send."""
    slug = "-".join(["put", "right"] + label.split()[:2])
    tab = filled(br, size, "w" * 130)
    old_flush(tab)
    tab.go("/")
    check(label + " all to check", lambda: tab.badge() == "3 to check", 5)
    tab.press(".outboxbadge")
    check(label + " only the card can be sent again", lambda: tab.page.locator("dialog.outbox [data-again]").count() == 1, 3)
    tab.page.fill("dialog.outbox [name=title]", slug.replace("-", " "))
    tab.press("dialog.outbox [data-again]")
    check(label + " and all of it arrives", lambda: card(slug)["next"] == "find the box"
          and "said on a train" in [e.get("body") for e in board.events(slug)] and tab.ops() == [], 8)
    tab.ctx.close()


rig.run("old worker tests", (arrives, refused))
