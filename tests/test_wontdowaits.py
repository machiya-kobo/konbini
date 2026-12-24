"""A won't-do reason that waited on the device isn't lost when somebody else archived the card meanwhile (0.34.6): it is
refused with the words the card page uses, and can be read and dismissed. One that did reach the board, or an archive without
a reason, counts as sent. Real presses, in Chromium and WebKit."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rig  # noqa: E402

CARDS = ("Page", "Menu", "Kept", "Answered", "Archived", "Unsaid")
board = rig.Board(["%s %s %s" % (c, e, s) for c in CARDS for e in ("chromium", "webkit") for s in rig.SIZES])
check, card = rig.check, board.card
WHY = "no room  for it"                                             # two spaces: the board keeps one


def slug_of(what, label):
    return "-".join([what] + label.split()[:2])


def reasons(slug):
    return [e.get("reason") for e in board.events(slug) if e.get("outcome") == "wontdo"]


def close(tab, reason):
    tab.press("details.wontdo summary")
    tab.page.fill("details.wontdo [name=reason]", reason)
    tab.press("details.wontdo form button")


def told(tab, label):
    """The reason is in the list, with why it wasn't saved, to read and to dismiss."""
    page = tab.page
    if not check(label + " it is to check", lambda: tab.badge() == "1 to check", 6):
        tab.ctx.close()
        return
    page.wait_for_timeout(2500)                                      # the page's own reload after a send
    tab.press(".outboxbadge")
    check(label + " it says why", lambda: "somebody else archived this card" in page.inner_text("dialog.outbox")
          and "save again" not in page.inner_text("dialog.outbox"), 3)
    box = page.locator("dialog.outbox [name=reason]")
    check(label + " the reason is there to copy", lambda: box.is_visible() and box.input_value(timeout=300) == WHY
          and box.get_attribute("readonly") is not None, 3)
    check(label + " no Send Again", lambda: page.locator("dialog.outbox :is([data-again], [data-keep])").count() == 0, 3)
    tab.press("dialog.outbox [data-drop]")
    check(label + " dismissed", lambda: tab.ops() == [] and tab.badge() == "", 4)
    check(label + " no script errors", lambda: not tab.errors, 1)
    tab.ctx.close()


def from_page(br, size, label):
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), slug_of("page", label)
    tab.go("/p/" + slug)
    tab.offline(True)
    close(tab, WHY)
    check(label + " it waits", lambda: tab.badge() == "1 waiting")
    board.api("/api/cards/" + slug, {"board": "archived"})
    tab.offline(False)
    told(tab, label)


def from_menu(br, size, label):
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), slug_of("menu", label)
    tab.go("/")
    if size == "phone":
        tab.press('.coltabs [data-col="ready"]')
    tab.offline(True)
    tab.press('.card[data-slug="%s"] .more' % slug)
    tab.press("dialog.sheet [data-act=wontdo]")
    tab.page.fill("dialog.sheet [name=text]", WHY)
    tab.press("dialog.sheet .askform button[type=submit]")
    check(label + " it waits", lambda: tab.badge() == "1 waiting")
    board.api("/api/cards/" + slug, {"board": "archived", "outcome": "wontdo", "reason": "their own reason"})
    tab.offline(False)
    told(tab, label)
    check(label + " theirs is the card's", lambda: reasons(slug) == ["their own reason"], 1)


def keep_mine(br, size, label):
    """Moved by somebody else: Keep Mine; archived by them before that arrives."""
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), slug_of("kept", label)
    tab.go("/p/" + slug)
    tab.offline(True)
    close(tab, WHY)
    check(label + " it waits", lambda: tab.badge() == "1 waiting")
    board.api("/api/cards/" + slug, {"board": "wip"})
    tab.offline(False)
    check(label + " a conflict", lambda: tab.badge() == "1 to check")
    tab.page.wait_for_timeout(2500)
    tab.press(".outboxbadge")
    board.api("/api/cards/" + slug, {"board": "archived"})
    tab.press("dialog.outbox [data-keep]")
    check(label + " it stays in the list", lambda: "somebody else archived" in tab.page.inner_text("dialog.outbox"), 5)
    if tab.page.locator("dialog.outbox[open]").count():
        tab.press("dialog.outbox .close")
    told(tab, label)


def answered(br, size, label):
    """The reason was saved and only the answer was lost: sent again, it isn't refused."""
    tab, slug = rig.Tab(br, size, board.url, service_workers="block"), slug_of("answered", label)
    tab.go("/p/" + slug)
    seen = []

    def lose(route):
        seen.append(1)
        if len(seen) == 1:
            route.fetch(max_redirects=0)                             # the board has it
            route.abort()                                            # the page never hears
        else:
            route.continue_()
    tab.page.route("**/p/" + slug, lambda r: lose(r) if r.request.method == "POST" else r.continue_())
    close(tab, WHY)
    check(label + " saved, and kept to send again", lambda: tab.badge() == "1 waiting" and reasons(slug) == ["no room for it"])
    tab.offline(False)
    check(label + " it counts as sent", lambda: tab.ops() == [] and tab.badge() == "" and len(seen) == 2, 6)
    check(label + " once", lambda: reasons(slug) == ["no room for it"], 1)
    tab.ctx.close()


def without(br, size, label):
    """Nothing typed, nothing to keep: Archive, and Won't Do without a reason."""
    for what in ("archived", "unsaid"):
        tab, slug = rig.Tab(br, size, board.url, service_workers="block"), slug_of(what, label)
        tab.go("/p/" + slug)
        tab.offline(True)
        close(tab, "") if what == "unsaid" else tab.press("form.archiveform button")
        check("%s %s waits" % (label, what), lambda: tab.badge() == "1 waiting")
        board.api("/api/cards/" + slug, {"board": "archived"})
        tab.offline(False)
        check("%s %s counts as sent" % (label, what), lambda: tab.ops() == [] and tab.badge() == "", 6)
        tab.ctx.close()


rig.run("won't do waits tests", (from_page, from_menu, keep_mine, answered, without))
