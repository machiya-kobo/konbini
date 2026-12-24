"""The board's HTML5 pages: an HTML5 document, board.css through <link>, board.js as a module, a web app
manifest and a service worker so the board installs on a phone (Safari: Share > Add to Home Screen).
"""
import datetime
import hashlib
import json
import os
import re
from urllib.parse import quote

from store import COLUMN_TITLES, WIKILINK_RE, repo_name, slugify, sort_key
import goals as goalsmod
from vaultkit import shell
from common import (COLUMN_COLOR, KIND_MARK, PRIORITY_COLOR, SHOWN, collapse_history, e, event_line, facets, filter_cards,
                    lane_of, qget, rendered, stale_days)

# The room key (vaultkit.shell): the seal, the wordmark, the icon files (static/icons/konbini-*), the localStorage keys.
# The settings keep their KANBAN_ prefix (and envfile.load_for("kanban")) so existing installs need no change.
ROOM = "konbini"
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
ICON_DIR = os.path.join(STATIC_DIR, "icons")
ICONS = set(n for n in os.listdir(ICON_DIR) if n.endswith((".png", ".svg", ".ico"))) if os.path.isdir(ICON_DIR) else set()
BOARD_URL = ""        # app.py sets KANBAN_BOARD_URL
GARDEN_URL = ""       # Niwa (machiya-kobo/niwa); app.py sets it from KANBAN_NIWA_URL; empty = no garden links
KURA_URL = ""         # Kura (machiya-kobo/kura); app.py sets it from KANBAN_KURA_URL; empty = no "View in Kura"
OBSIDIAN_VAULT = ""   # app.py sets it from KANBAN_OBSIDIAN_VAULT; empty = no "Open in Obsidian"


def obsidian_url(note):
    """obsidian://open?vault=<KANBAN_OBSIDIAN_VAULT>&file=<note> ("" when no vault name is set)."""
    return ("obsidian://open?vault=%s&file=%s" % (quote(OBSIDIAN_VAULT, safe=""), quote(note, safe=""))) if OBSIDIAN_VAULT else ""
def garden_url(card, note):
    """The note in Niwa when Niwa is configured (KANBAN_NIWA_URL) and the note is published, else ""."""
    return "%s/n/%s" % (GARDEN_URL, quote(note)) if GARDEN_URL and card.get("publish") else ""


def kura_url(note):
    """The note in Kura when Kura is configured (KANBAN_KURA_URL), else ""."""
    return "%s/n/%s" % (KURA_URL, quote(note)) if KURA_URL else ""


SHORT = {"backlog": "Backlog", "ready": "Ready", "wip": "WIP", "blocked": "Blocked", "done": "Done", "archived": "Archived"}


def _hash(name):
    try:
        with open(os.path.join(STATIC_DIR, name), "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:10]
    except OSError:
        return "0"


STATIC_V = {n: _hash(n) for n in ("board.css", "board.js", "outbox.js", "Sortable.min.js")}
# The service worker's version (its cache names): the board's own static files plus vaultkit's shared UI
# (shell.UI_VERSION), so an installed Konbini picks up a new machiya.css/js too.
VERSION = hashlib.sha1("".join(sorted(STATIC_V.values()) + sorted(shell.UI_VERSION.values())).encode()).hexdigest()[:10]


def static_url(name):
    return "/static/%s?v=%s" % (name, STATIC_V.get(name, "0"))


# -- PWA: manifest, service worker ------------------------------------------

NAME, START = "Konbini", "/now"
DESCRIPTION = "Konbini: the project board, built from the vault, open all hours"


SHORTCUTS = [("Board", "Board", "/", "Every card by lane and column"),
             ("Now", "Now", "/now", "What's in progress, blocked and up next"),
             ("Review", "Review", "/review", "The weekly review"),
             ("New Card", "New Card", "/share", "Capture an idea or a link as a backlog card")]


def icon_url(suffix=""):
    """/static/icons/konbini<suffix> (".svg", "-192.png", ...): the files are named after the room key."""
    return "/static/icons/%s%s" % (ROOM, suffix)


def shell_urls():
    """What the service worker precaches: the shared UI, the board's own files, the icons every page and the
    installed app ask for (shell.page's <room>-small.svg, <room>.ico and <room>-apple-180.png, the manifest's 192) and /offline."""
    return [shell.ui_url("machiya.css"), shell.ui_url("machiya.js"), static_url("board.css"), static_url("board.js"),
            static_url("outbox.js"), static_url("Sortable.min.js"), icon_url("-small.svg"), icon_url(".ico"),
            icon_url("-apple-180.png"), icon_url("-192.png"), "/offline"]


def manifest(theme, headers=None, palette=None):
    """headers: the request's (Sec-CH-Prefers-Color-Scheme picks System's colours: shell.manifest_colors)."""
    return {**{k: v for k, v in {
        "name": NAME, "short_name": NAME, "description": DESCRIPTION,
        "id": "/", "start_url": START, "scope": "/", "display": "standalone", "lang": "en",
        "categories": ["productivity"],
        # a long press on the installed icon: the main pages, and Capture for a new card
        "shortcuts": [{"name": name, "short_name": short, "url": url, "description": desc,
                       "icons": [{"src": icon_url("-192.png"), "sizes": "192x192", "type": "image/png"}]}
                      for name, short, url, desc in SHORTCUTS],
        # The share sheet opens the Capture form prefilled (a GET changes nothing); the card is made by that form's
        # same-origin POST. A POST share target came from the OS with no Origin, or "null", and was refused (403).
        "share_target": {"action": "/share", "method": "GET", "params": {"title": "title", "text": "text", "url": "url"}},
        "icons": [
            {"src": icon_url("-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": icon_url("-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": icon_url("-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }.items() if v is not None}, **shell.manifest_colors(theme, headers, palette or shell.palettes.DEFAULT)}


def service_worker():
    """/sw.js: the shared worker core (vaultkit v0.7, machiya-sw.js). Pages, card pages (/p/...) included, are
    network-first for 2.5 s and kept (the 120 most recent) for offline use; card pages aren't notes (Kura keeps
    those). The APIs are never touched, and search, settings, the capture form and the sign-in page are never stored."""
    core = shell.service_worker(VERSION, shell_urls(), bypass=["^/api/"],
                                network=["^/search$", "^/settings$", "^/share$", "^/theme$", "^/signin$"], pages=120)
    # Background Sync (Chromium): send the outbox (outbox.js) when the connection is back, even with no page open. A
    # failed send rejects, so the browser tries again later; conflicts wait in the outbox for a page to show them.
    return core + ("importScripts(%s);\nself.addEventListener(\"sync\", (e) => {\n"
                   "  if (e.tag === KonbiniOutbox.SYNC) e.waitUntil(KonbiniOutbox.flush().then((r) => {\n"
                   "    if (r.offline) throw new Error(\"offline\");\n  }));\n});\n" % json.dumps(static_url("outbox.js")))


# -- shell -------------------------------------------------------------------

_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>'
ICON = {
    "board": _SVG % '<rect x="3" y="4" width="5" height="16" rx="1"/><rect x="10" y="4" width="5" height="10" rx="1"/><rect x="17" y="4" width="4" height="13" rx="1"/>',
    "now": _SVG % '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
    "calendar": _SVG % '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "roundup": _SVG % '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "garden": _SVG % '<path d="M12 22v-8M12 14c0-4 3-7 8-7-1 5-4 7-8 7zM12 14c0-4-3-7-8-7 1 5 4 7 8 7z"/>',
    "stream": _SVG % '<path d="M2 8c3-3 5 3 8 0s5 3 8 0 3-3 4 0M2 16c3-3 5 3 8 0s5 3 8 0 3-3 4 0"/>',
    "tags": _SVG % '<path d="M3 12V4h8l9 9-8 8-9-9z"/><circle cx="7" cy="8" r="1.5"/>',
    "queue": _SVG % '<path d="M3 13l2-8h14l2 8v6H3zM3 13h5l2 3h4l2-3h5"/>',
    "posts": _SVG % '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "review": _SVG % '<path d="M9 5h11M9 12h11M9 19h11M4 5l1 1 2-2M4 12l1 1 2-2M4 19l1 1 2-2"/>',
    "chain": _SVG % '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
}
# The rooms (Niwa, Kura, Shiori, ...) are in the shell's Rooms switcher (MACHIYA_ROOMS); the phone gets four tabs
# plus Rooms, which ends in Settings; search is the pill under the header (vaultkit v0.17), not a tab. Posts and Calendar
# are in the desktop nav and linked from Now.
# Plan holds Streams, Goals and Timeline behind one entry with a sub-nav; the old URLs stay.
KANBAN_NAV = [("/", "board", "Board"), ("/now", "now", "Now"), ("/review", "review", "Review"), ("/plan", "plan", "Plan"),
              ("/posts", "posts", "Posts"),
              ("/calendar", "calendar", "Calendar"), ("/roundup?period=week", "roundup", "Roundup")]
# The phone's tab bar (vaultkit v0.35): the app itself first (its icon and name, to the board), Now, New (a button that opens the
# New Card dialog, the one the header button opens on wide screens) and Roundup, then Rooms. Review is linked from Now.
NEW_TAB = ('<button type="button" data-newcard>%s<span>New</span></button>'
           % (_SVG % '<path d="M12 5v14M5 12h14"/>'))
KANBAN_TABS = [("/", "board", "Board"), ("/now", "now", "Now"), NEW_TAB, ("/roundup?period=week", "roundup", "Roundup")]
# a page with no New Card dialog (the offline page) keeps New off the bar
KANBAN_LINK_TABS = [t for t in KANBAN_TABS if not isinstance(t, str)]


def set_sisters():
    """Kept for app.py's call: the sister rooms now come from MACHIYA_ROOMS (vaultkit.shell)."""
POST_STATES = ("none", "idea", "outlined", "drafting", "published", "skipped")


def tabbar(tabs, current):
    return '<nav class="tabbar" aria-label="Sections">%s</nav>' % "".join(
        '<a href="%s"%s>%s<span>%s</span></a>' % (e(href), ' class="here" aria-current="page"' if key == current else "",
                                                  ICON.get(key, ""), e(label))
        for href, key, label in tabs)


SIGNIN_META = ""      # app.py sets nogonauth.signin_meta() with KANBAN_AUTH=nogon: machiya.js then handles 401 and Sign Out


def page(ctx, what, body, tabs=(), current="", foot=()):
    """Every page: the Machiya shell (vaultkit.shell, room konbini: its icon, magenta) around the body, with the
    footer's status line; what = the page's name for its title ("Now - Konbini"; "" for the board: "Konbini");
    foot = extra [(href, label)] footer links for the page."""
    status = getattr(ctx, "status", None)
    head = (('<meta name="obsidian-vault" content="%s">\n' % e(OBSIDIAN_VAULT)) if OBSIDIAN_VAULT else "") + SIGNIN_META
    html = shell.page(ctx, ROOM, shell.title(ROOM, what), body + shell.footer(ROOM, status, list(foot)), tabs, current,
                      head=head, stylesheets=[static_url("board.css")], scripts=[static_url("outbox.js"), static_url("board.js")], icons=ICON,
                      prefs_url=getattr(ctx, "prefs_url", ""), who=getattr(ctx, "who", ""))
    style = setting(ctx, "cardStyle")
    # Card Style (vaultkit 0.27.5): <body data-card-style="solid|bar|none">; no attribute is the default, Tint
    return html.replace("<body ", '<body data-card-style="%s" ' % style, 1) if style and style != "tint" else html


def header(ctx, brand, brand_href, links, current, subtitle="", tools="", stats="", cls=""):
    """The shell's header (the room's icon, wordmark, nav, the Rooms switcher, the settings gear) with the page's stats and
    alert row under the search."""
    # the room's one search field (vaultkit v0.17): in the top bar from 1100px, else a pill under it, results as you type
    # (machiya.js fetches /search?q= and swaps <main>); the query is only set on the search page
    bar = shell.search_bar(getattr(ctx, "q", ""), "/search", "Search Cards", "Search cards")
    # New Card: a filled button after the tabs (vaultkit v0.31 puts the app's own tools there), its form in a dialog
    newbtn = '<button type="button" class="newbtn" data-newcard>New Card</button>'
    return (shell.header(ROOM, links, current, shell.rooms(), subtitle, newbtn + tools, who=getattr(ctx, "who", ""), search=bar,
                         below=stats, cls=cls) + new_form(getattr(ctx, "areas", ()), getattr(ctx, "streams", ())))


def counts_of(cards):
    counts = {}
    for c in cards:
        if c["board"]:
            counts[c["board"]] = counts.get(c["board"], 0) + 1
    return counts


def state_stats(counts, cls="stats"):
    return '<div class="%s">%s</div>' % (cls, "".join(
        '<span class="stat col-%s">%s <b>%d</b></span>' % (col, e(SHORT[col]), counts.get(col, 0)) for col in SHOWN))


def board_header(ctx, counts, subtitle="", current="board", bycol=False):
    """bycol: the board page shows its totals as a sticky row over the columns (colbar), not in the header."""
    stats = "" if bycol else state_stats(counts)
    if ctx.alert:
        links = "".join(' <a class="nlink" href="%s">open %s</a>' % (e(h), e(l)) for l, h in getattr(ctx, "alert_links", []))
        stats += '<p class="alert" role="alert">Needs a look: %s%s</p>' % (e(ctx.alert), links)
    return header(ctx, ROOM, "/", KANBAN_NAV, current, subtitle, "", stats)


def ago(value):
    try:
        d = datetime.date.fromisoformat((value or "")[:10])
    except ValueError:
        return ""
    n = (datetime.date.today() - d).days
    if n <= 0:
        return "today"
    if n == 1:
        return "yesterday"
    if n < 14:
        return "%dd ago" % n
    if n < 60:
        return "%dw ago" % (n // 7)
    if n < 365:
        return "%dmo ago" % (n // 30)
    return "%dy ago" % (n // 365)


# -- cards -------------------------------------------------------------------

def chips(card, show_area=False):
    out = []
    if card.get("priority"):
        out.append('<span class="chip p%d">P%d</span>' % (card["priority"], card["priority"]))
    if card.get("effort"):
        out.append('<span class="chip effort">effort %s</span>' % e(card["effort"].upper()))
    if show_area and card.get("area"):
        out.append('<span class="chip area">%s</span>' % e(card["area"]))
    if card.get("publish"):
        out.append('<span class="chip garden">garden</span>')
    return out


LIVE_WORDS = {"working": "Working", "waiting_owner": "Waiting on You"}


def live_chip(item):
    """A live agent's "working on this" badge: the claim chip, saying now instead of the minutes left."""
    what = "%s: %s" % (item["agent"], LIVE_WORDS.get(item["state"], "Working"))     # the agent and what it's doing
    if item.get("note"):
        what += " (%s)" % item["note"]
    return '<span class="chip claim live" title="%s">%s now</span>' % (e(what), e(item["agent"]))


def claim_badge(claim):
    """A claim's badge (the agent and the minutes left), and one per agent live on the card (claim["live"])."""
    if not claim:
        return ""
    import time
    out = ""
    who = claim["agent"] if claim["agent"] not in ("web", "api") else claim["actor"]
    if claim.get("expires"):
        mins = max(1, int((claim["expires"] - time.time()) / 60))
        out = '<span class="chip claim">%s %dm</span>' % (e(who), mins)
    return out + "".join(live_chip(i) for i in claim.get("live") or () if not (out and i["agent"] == who))


def for_how_long(since):
    """How long an agent has been in its state: "for 5 min", "for 2 h", "" when unknown."""
    try:
        start = datetime.datetime.fromisoformat((since or "").replace("Z", "+00:00"))
    except ValueError:
        return ""
    mins = int((datetime.datetime.now(datetime.timezone.utc) - start).total_seconds() // 60)
    if mins < 1:
        return "just now"
    if mins < 120:
        return "for %d min" % mins
    return "for %d h" % (mins // 60) if mins < 48 * 60 else "for %d days" % (mins // 1440)


def live_strip(cards, items, state):
    """The top of the Now page: the agents working right now (the workshop bus), each with its card. Nothing when the bus
    isn't set up (state "off")."""
    if state == "off":
        return ""
    by_slug = {c["slug"]: c for c in cards}
    rows = []
    for i in items:
        c = by_slug.get(i["card"]) if i["card_known"] else None
        card = ('<a class="title" href="/p/%s">%s</a>' % (quote(c["slug"]), e(c["title"])) if c
                else '<span class="nocard">no card</span>')
        rows.append('<li class="liverow live-%s"><span class="chip agent">%s</span> <span class="chip state">%s</span> %s%s%s</li>'
                    % (e(i["state"]), e(i["agent"]), e(LIVE_WORDS.get(i["state"], "Working")), card,
                       (' <span class="livenote">%s</span>' % e(i["note"])) if i["note"] else "",
                       (' <span class="when">%s</span>' % e(for_how_long(i["since"]))) if i["since"] else ""))
    if state == "down":
        body = '<p class="none">Can\'t tell which agents are working right now.</p>'
    else:
        body = ('<ul class="livelist">%s</ul>' % "".join(rows)) if rows else '<p class="none">No agents working right now.</p>'
    return ('<section class="nowsec nowlane nowlive" id="n-live"><h2 class="nowhead">Agents Now%s</h2>%s</section>'
            % ((' <span class="colcount">%d</span>' % len(rows)) if state == "ok" else "", body))


def move_form(card):
    opts = "".join('<option value="%s"%s>%s</option>' % (c, " selected" if c == card["board"] else "", e(SHORT[c]))
                   for c in SHOWN)
    return ('<form class="moveform" method="post" action="/move"><input type="hidden" name="slug" value="%s">'
            '<select name="board" data-submit>%s</select>'
            '<noscript><button type="submit">Move</button></noscript></form>' % (e(card["slug"]), opts))


def card_html(ctx, card, claim=None, show_area=False, show_updated=False, why=(), line=None, lane=""):
    """lane: the name of the board lane the card sits in, whose topic tag it leaves out (the lane already says it)."""
    note = card["path"][:-3] if card["path"].endswith(".md") else card["path"]
    lines = ['<a class="title" href="/p/%s">%s</a>' % (quote(card["slug"]), e(card["title"]))]
    text = card.get("summary") or ""
    if text:
        if len(text) > 180:
            text = text[:177].rstrip() + "..."
        lines.append('<p class="snippet">%s</p>' % e(text))
    waits = card.get("_waiting_on") or []
    if card.get("board") == "blocked" and card.get("blocked_by"):
        lines.append('<p class="blocked">blocked: %s</p>' % e(card["blocked_by"]))
    elif waits:
        lines.append('<p class="blocked">waiting on: %s</p>' % e(", ".join(waits)))
    elif card.get("next"):
        nxt = card["next"] if len(card["next"]) <= 140 else card["next"][:137].rstrip() + "..."
        lines.append('<p class="next" title="click to edit">next: %s</p>' % e(nxt))
    if line:                    # the Now page: (what happened last, when)
        lines.append('<p class="nowline">%s%s</p>' % (('<span class="when">%s</span> ' % e(line[1])) if line[1] else "", e(line[0])))
    meta = chips(card, show_area)
    if card.get("stream"):
        meta.insert(0, '<a class="chip link stream" href="/streams/%s">%s</a>' % (quote(card["stream"], safe=""), e(card["stream"])))
    if card.get("goal"):
        meta.insert(1 if card.get("stream") else 0,
                    '<a class="chip link goal" href="/goals#g-%s">%s</a>' % (slugify(card["goal"]), e(card["goal"])))
    state = goalsmod.due_state(card)
    if state:
        d = goalsmod.due_date(card)
        meta.append('<span class="chip due due-%s" title="due %s">%s %s</span>'
                    % (state, d.isoformat(), "overdue" if state == "overdue" else "due", e(d.strftime("%b %-d"))))
    if waits:
        meta.append('<span class="chip dep" title="waiting on %s">%s%d</span>' % (e(", ".join(waits)), ICON["chain"], len(waits)))
    if claim:
        meta.append(claim_badge(claim))
    if card.get("checks_total"):
        meta.append('<span class="chip checks">%d/%d</span>' % (card["checks_done"], card["checks_total"]))
    said = {(lane or "").lower(), (card.get("area") or "").lower() if show_area else ""} - {""}   # a topic the lane or area chip repeats
    meta += ['<span class="tag">%s</span>' % e(t) for t in [t for t in card.get("topics", []) if t.lower() not in said][:3]]
    if card.get("_stale"):
        meta.append('<span class="chip stale" title="untouched for %d days">stale %dd</span>' % (card["_stale"], card["_stale"]))
    if show_updated and card.get("updated"):
        meta.append('<span class="when">%s</span>' % e(ago(card["updated"])))
    meta += ['<span class="chip why">%s</span>' % e(w) for w in why]
    if meta:
        lines.append('<div class="meta">%s</div>' % "".join(meta))
    # the sheet's links to the sister rooms, only where the card page has them: Niwa for a published note, Kura
    links = "".join(' data-%s="%s"' % (k, e(v)) for k, v in (("garden", garden_url(card, note)), ("kura", kura_url(note))) if v)
    # data-board, -next and -priority: what the page showed, which a change made offline is based on (board.js, outbox.js)
    return ('<article class="card tinted is-card col-%s" id="c-%s" data-slug="%s" data-board="%s" data-title="%s" data-next="%s" '
            'data-priority="%s" data-note="%s"%s>%s'
            '<button class="more" type="button" aria-label="Actions for %s">&#8943;</button>%s</article>'
            % (e(card["board"] or ""), e(card["slug"]), e(card["slug"]), e(card["board"] or ""), e(card["title"]),
               e(card.get("next") or ""), e(card.get("priority") or ""), e(note), links, "\n".join(lines), e(card["title"]),
               move_form(card)))


def lane_html(ctx, lane, cards, claims=None, color=""):
    by_col = {c: sorted((x for x in cards if x["board"] == c), key=sort_key) for c in SHOWN}
    by_col["done"].sort(key=lambda x: x.get("updated") or "", reverse=True)
    done_limit = setting(ctx, "doneCards")
    cols = []
    for col in SHOWN:
        items = by_col[col]
        shown = items[:int(done_limit)] if col == "done" and done_limit != "all" else items
        body = "\n".join(card_html(ctx, c, (claims or {}).get(c["slug"]), lane=lane) for c in shown)  # empty: the dashed column says it
        if len(shown) < len(items):
            body += ('<p class="colmore" data-more="%d">+%d more <a href="/settings">(Done Cards)</a></p>'
                     % (len(items) - len(shown), len(items) - len(shown)))
        cols.append('<div class="col col-%s" data-board="%s" data-col="%s"><h3 class="colhead col-%s">%s <span class="colcount">%d</span></h3>\n%s</div>'
                    % (col, col, e(SHORT[col]), col, e(SHORT[col]), len(items), body))
    # the lane's heading counts its cards by state, in the column colours (board.js recount keeps them current)
    counts = "".join('<span class="lanecount col-%s" data-board="%s" title="%d %s" aria-label="%d %s"%s>%d</span>'
                     % (col, col, len(by_col[col]), SHORT[col], len(by_col[col]), SHORT[col], "" if by_col[col] else " hidden",
                        len(by_col[col])) for col in SHOWN)
    # a lane with no cards at all (a stream whose cards are all archived) says so once, not in each column
    empty = "" if any(by_col.values()) else '<p class="laneempty">No cards in this lane</p>'
    return ('<section class="lane" data-lane="%s"><h2 class="lanehead"><span class="lanename"%s>%s</span>'
            '<span class="lanecounts">%s</span><span class="lanegrip" aria-hidden="true" title="Drag to reorder">&#8942;&#8942;</span>'
            '</h2>%s<div class="cols">%s</div></section>\n'
            % (e(lane), (' style="color: %s"' % color) if color else "", e(lane), counts, empty, "".join(cols)))


def new_form(areas, streams=()):
    """The New Card dialog (board.js opens it from the header's button, or the n key): a title and an area, the least a
    card needs. The vault's area/* names are a select; a vault with none yet gets a text box for its first one (a new area/*
    tag is a maintainer's to create, so the form confirms it). "More" holds what a card can start with besides those."""
    return ('<dialog class="newdlg" aria-labelledby="newtitle"><form class="newform" method="post" action="/new">'
            '<h2 id="newtitle">New Card</h2>%s'
            '<div class="newacts"><button type="button" class="quiet" data-close>Cancel</button>'
            '<button type="submit">Add to Backlog</button></div>%s</form></dialog>' % (new_fields(areas), stream_list(streams)))


def in_area(text):
    """Text inside a <textarea>, whose first line break a browser drops."""
    return ("\n" if text.startswith("\n") else "") + e(text)


def options(choices, value=""):
    """<option>s for [(value, label)], this one selected."""
    return "".join('<option value="%s"%s>%s</option>' % (e(v), " selected" if v == value else "", e(label)) for v, label in choices)


def new_fields(areas, values=None):
    """The New Card form's fields, holding `values` (what was typed, when the board refused it). None of them has a maxlength,
    here or in the other forms: a browser cuts a longer paste to it without a word, and the board's answer says the numbers."""
    values = values or {}
    get = lambda key: str(values.get(key) or "")
    if areas:
        field = '<select name="area">%s</select>' % options([(a, a) for a in areas], get("area"))
    else:
        field = ('<input type="text" name="area" value="%s" placeholder="first lane, e.g. tools" required> '
                 '<input type="hidden" name="confirm_new_tags" value="1">' % e(get("area")))
    more = any(get(k) for k in ("summary", "stream", "priority", "description"))
    return ('<label>Title <input type="text" name="title" value="%s" placeholder="Fix the porch light" required></label>'
            '<label>Area %s</label>'
            '<details class="newmore"%s><summary>More</summary>'
            '<label>Summary <input type="text" name="summary" value="%s" placeholder="Swap in a warm LED"></label>'
            '<label>Stream <input type="text" name="stream" value="%s" list="streams" placeholder="Home Repairs"></label>'
            '<label>Priority <select name="priority">%s</select></label>'
            '<label>Description <textarea name="description" rows="4">%s</textarea></label>'
            '</details>'
            % (e(get("title")), field, " open" if more else "", e(get("summary")), e(get("stream")),
               options([("", "-"), ("1", "High"), ("2", "Normal"), ("3", "Low")], get("priority")), in_area(get("description"))))


def new_again(ctx, values):
    """The New Card form on a page of its own, when the board refused it."""
    return ('<form class="editform" method="post" action="/new">%s<div class="row"><button type="submit">Add to Backlog</button></div></form>'
            % new_fields(getattr(ctx, "areas", ()), values))


def stream_list(streams):
    """A datalist of the vault's streams for the forms' Stream fields (id "streams")."""
    return '<datalist id="streams">%s</datalist>' % "".join('<option value="%s">' % e(v) for v in streams)


# One colour per area (or stream, or family) on the board's pills and lane headings. The theme's accents, the colours that
# name a column (orange, blue, green, red) after the others so a lane is less often mistaken for a state; a name's colour
# is its place in the sorted list of all of them, so no two share one until the palette is used up.
HUES = ["var(--magenta)", "var(--cyan)", "var(--yellow)", "var(--teal)", "var(--orange)", "var(--blue)",
        "color-mix(in srgb, var(--cyan) 50%, var(--green))", "var(--green)", "var(--red)"]


def hues(names):
    """{name: a CSS colour} for these names, by their place in the sorted list."""
    return {n: HUES[i % len(HUES)] for i, n in enumerate(sorted(set(names), key=str.lower))}


def pill(href, text, current=False, count=None, color="", page=False):
    """One filter pill (machiya.css .pill, Shiori's look): outlined in its colour (the room's, unless the choice is a thing
    with a colour of its own), the current one filled. A pill that changes the page you are on says aria-current="true";
    a pill of a page nav says "page"."""
    return '<a class="pill" href="%s"%s%s>%s%s</a>' % (
        e(href), (' aria-current="%s"' % ("page" if page else "true")) if current else "",
        (' style="--pill: %s"' % color) if color else "", e(text),
        (' <span class="count">%d</span>' % count) if count is not None else "")


def pills(label, items, cls="", title=""):
    """A row of pills: one line that scrolls sideways, with no scrollbar and a fade at the edge, never wrapping.
    title: a small label at the row's start."""
    return '<nav class="pills%s" data-fade="end" aria-label="%s">%s%s</nav>' % (
        (" " + cls) if cls else "", e(label), ('<span class="pillabel">%s</span>' % e(title)) if title else "", "".join(items))


def segment(href, text, current=False, count=None, page=False, file=""):
    """One option of a view switch (machiya.css .segmented): the chosen one is the raised pill. file: the link is a raw
    file, by this name when the installed app shares or saves it (board.js, a[data-file])."""
    return '<a href="%s"%s%s>%s%s</a>' % (
        e(href), (' aria-current="%s"' % ("page" if page else "true")) if current else "",
        (' data-file="%s"' % e(file)) if file else "", e(text),
        (' <span class="count">%d</span>' % count) if count is not None else "")


def segmented(label, items, cls="", title=""):
    """A view switch (Group By, the Plan pages, a period): how a page is shown or where it goes, not what it holds, so
    neutral (vaultkit 0.27.1) and never a coloured filter pill. title: a small label before it."""
    box = '<nav class="segmented%s" aria-label="%s">%s</nav>' % ((" " + cls) if cls else "", e(label), "".join(items))
    return ('<div class="viewswitch"><span class="pillabel">%s</span>%s</div>' % (e(title), box)) if title else box


def filter_bar(query, cards, claims):
    f = facets(cards, claims)

    def sel(name, opts, label=None):
        return '<select name="%s" aria-label="%s"><option value="">%s</option>%s</select>' % (
            name, label or name, label or name, "".join(
                '<option value="%s"%s>%s</option>' % (e(v), " selected" if qget(query, name) == v else "", e(v)) for v in opts))
    group = qget(query, "group")
    keys = ("area", "topic", "machine", "agent", "effort", "stream", "q")
    active = [(k, qget(query, k)) for k in keys if qget(query, k)]

    def url(**change):
        """The board with this filter and grouping changed (a value of None drops it)."""
        keep = dict(active, **({"group": group} if group else {}))
        keep.update(change)
        pairs = [(k, v) for k, v in keep.items() if v]
        return "/?" + "&".join("%s=%s" % (k, quote(v)) for k, v in pairs) if pairs else "/"
    chips = ""
    if active:
        chips = '<p class="activefilters">%s <a class="clear" href="%s">clear all</a></p>' % ("".join(
            '<a class="chip link fchip" href="%s">%s: %s &times;</a>' % (url(**{k: None}), e(k), e(v)) for k, v in active),
            "/?group=%s" % group if group else "/")
    # Group By and Area are short, closed choices: pills (machiya.css), always visible, also on a phone; the facets with
    # many values (topic, machine, claimed, effort, stream) stay selects in the filter form
    board_cards = [c for c in filter_cards([c for c in cards if c["board"]], {k: v for k, v in (query or {}).items() if k != "area"}, claims)]
    per_area = {a: sum(1 for c in board_cards if a in (c.get("areas") or [c["area"]])) for a in f["area"]}
    # Group By is how the board is laid out (a view switch: neutral); Area is what it shows (a filter: coloured pills)
    rows = segmented("Group By", [segment(url(group="area"), "Area", group not in ("stream", "family")),
                                  segment(url(group="stream"), "Stream (Project)", group == "stream"),
                                  segment(url(group="family"), "Family", group == "family")], title="Group By")
    if len(f["area"]) > 1:
        colors = hues(f["area"])
        rows += pills("Area", [pill(url(area=None), "All", not qget(query, "area"), len(board_cards))] +
                      [pill(url(area=a), a, qget(query, "area") == a, per_area[a], colors[a]) for a in f["area"]], title="Area")
    rows = '<div class="viewrow">%s</div>' % rows
    # text search is the header's search field now (/search); a ?q= on the board still filters and shows as a chip
    return ('%s<form class="filterbar" method="get" action="/">%s%s'
            '%s%s%s%s%s<button type="submit" class="quiet">Filter</button></form>%s'
            % (rows, ('<input type="hidden" name="q" value="%s">' % e(qget(query, "q"))) if qget(query, "q") else "",
               ('<input type="hidden" name="group" value="%s">' % e(group)) if group else "",
               ('<input type="hidden" name="area" value="%s">' % e(qget(query, "area"))) if qget(query, "area") else "",
               sel("topic", f["topic"]), sel("machine", f["machine"]),
               sel("agent", ["any"] + f["agent"], "claimed"), sel("effort", f["effort"]) + (sel("stream", f["stream"]) if f["stream"] else ""),
               chips))


def board(ctx, cards, lane_filter=None, imported="", claims=None, rev="", query=None, activity=None, areas=()):
    query = dict(query or {})
    if "group" not in query and setting(ctx, "group") in ("family", "stream"):   # the Group By setting; ?group= wins
        query["group"] = [setting(ctx, "group")]
    group = qget(query, "group")
    carded = [dict(c) for c in filter_cards([c for c in cards if c["board"]], query, claims)]
    for c in carded:
        c["area"] = lane_of(c, group)
        c["_stale"] = stale_days(c, activity)
    unsorted = sorted((c for c in cards if not c["board"]), key=lambda c: c["title"].lower())
    counts = counts_of(carded)
    lanes = sorted({c["area"] for c in carded if c["board"] in SHOWN})
    shown = [lane_filter] if lane_filter in lanes else lanes
    coltabs = '<div class="pills coltabs" data-fade="end" role="tablist" aria-label="Columns">%s</div>' % "".join(
        '<button type="button" role="tab" data-col="%s" class="pill col-%s">%s <span class="count">%d</span></button>'
        % (col, col, e(SHORT[col]), counts.get(col, 0)) for col in SHOWN)
    parts = ['<button type="button" class="filterbtn quiet">Filters</button>', filter_bar(query, cards, claims),
             state_stats(counts, "stats bycol colbar") if shown else "", coltabs]
    if shown:       # board.js puts the lanes in this browser's saved order and lets the headings be dragged
        # a lane's colour is its place among all the board's lanes (not only those the filter shows); by area it is the colour
        # of its pill
        names = facets(cards, claims)["area"] if group not in ("stream", "family") else {lane_of(c, group) for c in cards if c["board"] in SHOWN}
        colors = hues(names)
        parts.append('<div class="lanes">%s</div>' % "".join(
            lane_html(ctx, lane, [c for c in carded if c["area"] == lane], claims, colors.get(lane, "")) for lane in shown))
    if not shown:
        parts.append('<p class="none"><b>No Matching Cards</b> <a href="/">Clear the filters</a> to see the whole board.</p>')
    if unsorted and not lane_filter:
        parts.append('<p class="unsorted"><b>Unsorted</b> (no status): %s</p>' % ", ".join(
            '<a href="/p/%s">%s</a>' % (quote(c["slug"]), e(c["title"])) for c in unsorted))
    archived_n = sum(1 for c in cards if c["board"] == "archived")
    parts.append('<p class="keys">Imported %s &middot; keys: j/k select, 1-5 move, / search, n new</p>' % e(imported))
    main = '<main id="board" class="board" data-rev="%s" data-sortable="%s">\n%s\n</main>' % (
        e(rev), e(static_url("Sortable.min.js")), "\n".join(parts))
    return page(ctx, "", board_header(ctx, counts, bycol=True) + main, KANBAN_TABS, "board",
                foot=[("/archived", "Archived (%d)" % archived_n), ("/share", "Capture a Link"), ("/api/cards", "API")])


def local_ago(at):
    """ago() for a Now timestamp: a UTC time is counted in the board's days (TZ), a date as it is."""
    if at and len(at) > 10:
        try:
            at = datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone().date().isoformat()
        except ValueError:
            pass
    return ago(at)


def now_lists(ctx, cards, claims, data):
    """Working on (cards with something in the last NOW_DAYS, newest first, each with its latest line), Quiet WIP folded
    under it, and the change-log rows that link no card, by host (read-only: nothing here proposes a card)."""
    by_slug = {c["slug"]: c for c in cards}
    working = [(by_slug[w["slug"]], w) for w in data["working"] if w["slug"] in by_slug]
    quiet = [(by_slug[q["slug"]], q) for q in data["quiet"] if q["slug"] in by_slug]
    body = "\n".join(card_html(ctx, c, claims.get(c["slug"]), show_area=True, line=(w["line"], local_ago(w["at"])))
                     for c, w in working) or '<p class="none"><b>Nothing This Week</b></p>'
    fold = ""
    if quiet:
        fold = ('<details class="nowquiet"><summary>Quiet WIP <span class="colcount">%d</span> '
                '<span class="hint">nothing in %d days</span></summary><div class="cards nowlist">%s</div></details>'
                % (len(quiet), data["days"], "\n".join(
                    card_html(ctx, c, claims.get(c["slug"]), show_area=True,
                              line=("Last activity " + local_ago(q["last_at"]) if q["last_at"] else "No activity yet", ""))
                    for c, q in quiet)))
    parts = ['<section class="nowsec nowlane" id="n-working"><h2 class="nowhead col-wip">Working on <span class="colcount">%d</span></h2>'
             '<div class="cards nowlist">%s</div>%s</section>' % (len(working), body, fold)]
    if data["uncarded"]:
        hosts = "".join('<details class="nowhost"><summary>%s <span class="colcount">%d</span></summary><ul class="nowrows">%s</ul>'
                        '</details>' % (e(h["host"]), len(h["rows"]), "".join(
                            '<li><span class="when">%s</span> %s</li>' % (e(local_ago(r["date"])), e(r["change"])) for r in h["rows"]))
                        for h in data["uncarded"])
        parts.append('<section class="nowsec nowlane" id="n-uncarded"><h2 class="nowhead">No Card Yet <span class="colcount">%d</span>'
                     '</h2><p class="hint">Changes from the last %d days that aren&rsquo;t on a card.</p>%s</section>'
                     % (sum(len(h["rows"]) for h in data["uncarded"]), data["days"], hosts))
    return parts


def now(ctx, cards, claims, rev, data, bus_state="off"):
    """/now: the agents working right now (the workshop bus: bus_state "off", "ok" or "down"), what's being worked on
    (data: now.build), then Blocked and the top of Ready."""
    counts = counts_of(cards)
    claims = claims or {}
    sections = [("Blocked", "blocked", sorted((c for c in cards if c["board"] == "blocked"), key=sort_key))]
    ready = sorted((c for c in cards if c["board"] == "ready"), key=lambda c: (c.get("priority") or 9, sort_key(c)))[:5]
    sections.append(("Up next", "ready", ready))
    parts = [live_strip(cards, data["live"], bus_state),
             '<p class="nowtop"><a class="btn quiet nowreview" href="/review">Weekly Review</a></p>'] + now_lists(ctx, cards, claims, data)
    parts = [p for p in parts if p]
    for name, col, items in sections:
        body = "\n".join(card_html(ctx, c, claims.get(c["slug"]), show_area=True, show_updated=True) for c in items) \
            or '<p class="none"><b>Nothing Here</b></p>'
        parts.append('<section class="nowsec nowlane"><h2 class="nowhead col-%s">%s <span class="colcount">%d</span></h2>'
                     '<div class="cards nowlist">%s</div></section>' % (col, e(name), len(items), body))
    parts.append('<p class="nowmore"><a href="/plan">Plan</a> (<a href="/streams">streams</a>, '
                 '<a href="/goals">goals</a>, <a href="/timeline">timeline</a>) &middot; '
                 '<a href="/posts">Posts</a> &middot; '
                 '<a href="/calendar">Calendar</a> &middot; <a href="/roundup?period=week">Roundup</a></p>')
    main = '<main id="board" class="now" data-rev="%s">%s</main>' % (e(rev), "\n".join(parts))
    return page(ctx, "Now", board_header(ctx, counts, "", "now") + main, KANBAN_TABS, "now")


def deps_page(ctx, cards, graph, chart):
    """Every dependency: a Mermaid graph (dependency -> the card that waits for it) and the same as a list."""
    rows = []
    for c in sorted(cards, key=lambda c: c["title"].lower()):
        g = graph.get(c["slug"]) or {}
        if not g.get("waits_for") or c.get("board") == "archived":
            continue
        rows.append('<li><a class="ntl" href="/p/%s">%s</a> <span class="chip col-%s colchip">%s</span> waits for %s</li>'
                    % (quote(c["slug"]), e(c["title"]), e(c.get("board") or "none"), e(SHORT.get(c.get("board"), "Unsorted")),
                       dep_links(g["waits_for"])))
    body = ('<main class="posts deps"><p class="none">A card counts as blocked until its dependencies are done. '
            'Set them on its page.</p>%s%s</main>'
            % (('<pre><code class="language-mermaid">%s</code></pre>' % e(chart)) if chart else "",
               ('<ul class="garden-list plain deplist">%s</ul>' % "".join(rows)) if rows
               else '<p class="none"><b>No Dependencies</b> No card depends on another yet.</p>'))
    return page(ctx, "Dependencies", board_header(ctx, counts_of(cards), "Dependencies", "") + body,
                KANBAN_TABS, "board")


def review(ctx, cards, data, claims=None, rev=""):
    """The weekly review (review.py): one section per question, each card once, the other reasons as chips."""
    claims = claims or {}
    jump = [segment("#r-" + key, title, count=len(rows)) for key, title, _, rows in data["sections"]]
    limits = "".join('<span class="chip lim%s" title="%d in WIP, limit %d">%s %d/%d</span>'
                     % (" over" if n > lim else "", n, lim, e(area), n, lim) for area, n, lim in data["areas"])
    parts = [segmented("Sections", jump + [segment("/deps", "Dependencies")], "revjump")]
    if limits:
        parts.append('<p class="limits">WIP by area %s</p>' % limits)
    for key, title, hint, rows in data["sections"]:
        body = "\n".join(card_html(ctx, c, claims.get(c["slug"]), show_area=True, show_updated=True, why=why)
                         for c, why in rows) or '<p class="none"><b>All Clear</b></p>'
        parts.append('<section class="nowsec revsec nowlane" id="r-%s"><h2 class="nowhead">%s <span class="colcount">%d</span></h2>'
                     '<p class="hint">%s</p><div class="cards nowlist">%s</div></section>' % (key, e(title), len(rows), e(hint), body))
    main = '<main id="board" class="now review" data-rev="%s">%s</main>' % (e(rev), "\n".join(parts))
    return page(ctx, "Review", board_header(ctx, counts_of(cards), "Weekly review", "review") + main,
                KANBAN_TABS, "now")     # reached from Now, so Now stays lit


def stream_rollup(cards):
    """A stream's progress from its cards (archived left out): done/total, checklist items, cards per column,
    how many are blocked (the column, a waiting: reason or an unfinished dependency)."""
    live = [c for c in cards if c.get("board") and c["board"] != "archived"]
    cols = {col: sum(1 for c in live if c["board"] == col) for col in SHOWN}
    return {"total": len(live), "done": cols.get("done", 0), "cols": cols,
            "checks": (sum(c.get("checks_done") or 0 for c in live), sum(c.get("checks_total") or 0 for c in live)),
            "blocked": sum(1 for c in live if c["board"] == "blocked" or c.get("waiting") or c.get("_waiting_on"))}


def rollup_html(name, r, link=True):
    pct = round(100 * r["done"] / r["total"]) if r["total"] else 0
    title = ('<a href="/streams/%s">%s</a>' % (quote(name, safe=""), e(name))) if link else e(name)
    text = ["%d of %d done" % (r["done"], r["total"])]
    if r["checks"][1]:
        text.append("checklists %d/%d" % r["checks"])
    stats = ['<span class="stat col-%s">%s <b>%d</b></span>' % (col, e(SHORT[col]), r["cols"][col])
             for col in ("wip", "ready", "backlog") if r["cols"].get(col)]
    if r["blocked"]:
        stats.append('<span class="stat col-blocked">Blocked <b>%d</b></span>' % r["blocked"])
    parts = ["<span>%s</span>" % " &middot; ".join(text)] + stats     # the stats carry their own coloured dots
    return ('<div class="rollup"><h2 class="rollname">%s</h2><div class="pbar" role="progressbar" aria-valuenow="%d" '
            'aria-valuemin="0" aria-valuemax="100" aria-label="%s done"><span style="width:%d%%"></span></div>'
            '<p class="rollmeta">%s</p></div>' % (title, pct, e(name), pct, "".join(parts)))


PLAN_TABS = [("/streams", "streams", "Streams"), ("/goals", "goals", "Goals"), ("/timeline", "timeline", "Timeline")]


def plan_nav(current):
    """The Plan sub-nav: Streams · Goals · Timeline."""
    return segmented("Plan", [segment(href, label, key == current, page=True) for href, key, label in PLAN_TABS], "subnav")


def streams_page(ctx, cards, what="Plan"):
    """/plan and /streams (what: the title): every workstream (cards' stream: field) with its progress, busiest first."""
    by = {}
    for c in cards:
        if c.get("board") and c.get("stream"):
            by.setdefault(c["stream"], []).append(c)
    rows = sorted(((name, stream_rollup(cs)) for name, cs in by.items()),
                  key=lambda t: (-(t[1]["total"] - t[1]["done"]), t[0].lower()))
    loose = sum(1 for c in cards if c.get("board") and c["board"] != "archived" and not c.get("stream"))
    body = "".join(rollup_html(n, r) for n, r in rows) or \
        '<p class="none"><b>No Streams Yet</b> Give a card a stream on its page.</p>'
    body += ('<p class="none">%d card%s without a stream &middot; <a href="/?group=stream">the board by stream</a></p>'
             % (loose, "" if loose == 1 else "s")) if loose else ""
    return page(ctx, what, board_header(ctx, counts_of(cards), "Streams", "plan") +
                '<main class="streams">%s<p class="none">A stream is a project: cards that share one group together.</p>%s</main>'
                % (plan_nav("streams"), body), KANBAN_TABS, "")


def stream_page(ctx, name, cards, claims=None, rev=""):
    """/streams/<name>: one stream's progress and its cards as a board (columns), like one lane of the board."""
    mine = [c for c in cards if c.get("board") and (c.get("stream") or "").lower() == name.lower()]
    if not mine:
        return None
    name = mine[0]["stream"]
    archived = sum(1 for c in mine if c["board"] == "archived")
    body = (rollup_html(name, stream_rollup(mine), link=False) + lane_html(ctx, name, mine, claims)
            + ('<p class="none">%d archived</p>' % archived if archived else "")
            + '<p class="nowmore"><a href="/streams">All streams</a> &middot; <a href="/?stream=%s">on the board</a></p>'
            % quote(name, safe=""))
    return page(ctx, name, board_header(ctx, counts_of(cards), name, "plan") +
                # data-rev: board.js reloads a #board page whose revision differs from the server's
                '<main id="board" class="board stream" data-rev="%s" data-sortable="%s">%s%s</main>'
                % (e(rev), e(static_url("Sortable.min.js")), plan_nav("streams"), body), KANBAN_TABS, "board")


def ago_or_in(value):
    try:
        d = datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return ""
    n = (d - datetime.date.today()).days
    return "today" if n == 0 else ("in %dd" % n if n > 0 else "%dd ago" % -n)


def goals_page(ctx, cards, goals, soon):
    """/goals: each goal (a card's goal: field) with its target (the latest due of its cards) and progress."""
    parts = []
    for g in goals:
        pct = round(100 * g["done"] / g["total"]) if g["total"] else 0
        target = ('<span class="chip due due-%s">target %s &middot; %s</span>'
                  % ("overdue" if g["state"] == "overdue" else "soon" if g["state"] == "soon" else "later",
                     g["target"].strftime("%b %-d, %Y"), e(ago_or_in(g["target"].isoformat())))) if g["target"] \
            else '<span class="chip">no due dates</span>'
        rows = "".join('<li><a class="ntl" href="/p/%s">%s</a> <span class="chip col-%s colchip">%s</span>%s</li>'
                       % (quote(c["slug"]), e(c["title"]), e(c["board"]), e(SHORT.get(c["board"], "")),
                          (' <span class="when">due %s</span>' % e(c["due"])) if c.get("due") else "") for c in g["cards"])
        parts.append('<section class="goal" id="g-%s"><h2 class="rollname">%s %s</h2><div class="pbar" role="progressbar" '
                     'aria-valuenow="%d" aria-valuemin="0" aria-valuemax="100"><span style="width:%d%%"></span></div>'
                     '<p class="rollmeta"><span>%d of %d done</span></p><ul class="garden-list plain">%s</ul></section>'
                     % (slugify(g["name"]), e(g["name"]), target, pct, pct, g["done"], g["total"], rows))
    if not parts:
        parts.append('<p class="none"><b>No Goals Yet</b> Give cards a goal and due dates on their pages.</p>')
    if soon:
        parts.append('<section class="goal"><h2 class="sechead">Due Soon or Overdue</h2><ul class="garden-list plain">%s</ul></section>'
                     % "".join('<li><a class="ntl" href="/p/%s">%s</a> <span class="chip due due-%s">%s %s</span></li>'
                               % (quote(c["slug"]), e(c["title"]), goalsmod.due_state(c), e(c["due"]), e(ago_or_in(c["due"])))
                               for c in soon))
    return page(ctx, "Goals", board_header(ctx, counts_of(cards), "Goals", "plan") +
                '<main class="streams goals">%s%s</main>' % (plan_nav("goals"), "".join(parts)), KANBAN_TABS, "")


def timeline_page(ctx, cards, data, start, end, group):
    """/timeline: started -> done bars per card, Log-row milestones as dots, due dates as diamonds, a today line,
    grouped by area or stream."""
    span = (end - start).days or 1
    today = datetime.date.today()
    pos = lambda d: (d - start).days / span * 100
    months, m = [], start.replace(day=1)
    while m < end:
        if m >= start:
            months.append('<span class="tick" style="left:%.2f%%">%s</span>' % (pos(m), e(m.strftime("%b" if m.month != 1 else "%b %Y"))))
        m = (m + datetime.timedelta(days=32)).replace(day=1)
    ticks = '<div class="grow tlhead"><span></span><div class="tlticks">%s</div><span></span></div>' % "".join(months)
    todayline = ('<span class="gtoday" style="left:%.2f%%"></span>' % pos(today)) if start <= today < end else ""
    sections = []
    for name, rows in data["groups"]:
        bars = []
        for r in rows:
            c = r["card"]
            inner = ""
            if r["start"]:
                a = max(r["start"], start)
                b = min(r["end"] or today, end - datetime.timedelta(days=1))
                b = max(a, b)
                inner += ('<div class="gbar col-%s%s" style="left:%.2f%%;width:%.2f%%" title="%s &rarr; %s"></div>'
                          % (c["board"], "" if r["end"] else " open", pos(a), max((b - a).days + 1, 1) / span * 100,
                             r["start"].isoformat(), r["end"].isoformat() if r["end"] else "ongoing"))
            inner += "".join('<span class="gmile" style="left:%.2f%%" title="%s: %s"></span>' % (pos(d), d.isoformat(), e(t))
                             for d, t in r["milestones"])
            if r["due"] and start <= r["due"] < end:
                inner += '<span class="gdue due-%s" style="left:%.2f%%" title="due %s"></span>' % (
                    goalsmod.due_state(c) or "done", pos(r["due"]), r["due"].isoformat())
            dates = "%s &rarr; %s" % (r["start"].strftime("%b %-d") if r["start"] else "&middot;",
                                      r["end"].strftime("%b %-d") if r["end"] else ("now" if r["start"] else "&middot;"))
            bars.append('<div class="grow"><a class="gname" href="/p/%s">%s</a><div class="gtrack">%s%s</div>'
                        '<span class="gdates">%s <span class="chip col-badge col-%s">%s</span></span></div>'
                        % (quote(c["slug"]), e(c["title"]), todayline, inner, dates, c["board"], e(SHORT.get(c["board"], ""))))
        sections.append('<section class="tlgroup"><h2 class="sechead">%s <span class="colcount">%d</span></h2>'
                        '<div class="gantt">%s</div></section>' % (e(name), len(rows), "".join(bars)))
    shift = lambda n: (start.replace(day=1) + datetime.timedelta(days=31 * n)).replace(day=1)
    months_n = max(1, round(span / 30.4))
    ym = start.strftime("%Y-%m")
    nav = ('<div class="viewrow">%s%s</div>' % (
        segmented("Range", [segment("/timeline?from=%s&months=%d&by=%s" % (shift(-3).strftime("%Y-%m"), months_n, group), "Earlier"),
                            segment("/timeline?by=" + group, "Now"),
                            segment("/timeline?from=%s&months=%d&by=%s" % (shift(3).strftime("%Y-%m"), months_n, group), "Later")]),
        segmented("Group By", [segment("/timeline?from=%s&months=%d&by=%s" % (ym, months_n, by), label, group == by)
                               for by, label in (("area", "Area"), ("stream", "Stream"))], title="Group By")) +
           '<p class="tlnav"><span class="gmile inline"></span> Log milestone &middot; <span class="gdue inline"></span> due</p>')
    body = nav + ticks + ("".join(sections) or '<p class="none"><b>Nothing in This Range</b> No card was worked on or is due '
                                                 'in these months.</p>')
    title = "%s &ndash; %s" % (start.strftime("%b %Y"), (end - datetime.timedelta(days=1)).strftime("%b %Y"))
    return page(ctx, "Timeline", board_header(ctx, counts_of(cards), "Timeline", "plan") +
                '<main class="timeline">%s<h1 class="tltitle">%s</h1>%s</main>' % (plan_nav("timeline"), title, body), KANBAN_TABS, "")


def search_page(ctx, cards, q, claims=None):
    """/search: the room search (vaultkit v0.6). Konbini searches its cards (title, summary, next, waiting, tags,
    family, stream, goal), title matches first, then by column, archived last; then hands off to Shiori."""
    order = {c: i for i, c in enumerate(list(SHOWN) + ["archived"])}
    hits = []
    if q.strip():
        from common import filter_cards
        hits = filter_cards([c for c in cards if c.get("board")], {"q": [q.strip()]}, claims)
        hits.sort(key=lambda c: (q.strip().lower() not in c["title"].lower(), order.get(c["board"], 9), sort_key(c)))
    if not q.strip():
        body = '<p class="none"><b>Search Cards</b></p>'
    elif not hits:
        body = '<p class="none"><b>No Matching Cards</b> Nothing on the board mentions &ldquo;%s&rdquo;.</p>' % e(q)
    else:
        body = ('<p class="none">%d card%s</p><div class="cards nowlist">%s</div>'
                % (len(hits), "" if len(hits) == 1 else "s",
                   "\n".join(card_html(ctx, c, (claims or {}).get(c["slug"]), show_area=True, show_updated=True) for c in hits)))
    body += shell.handoff(q.strip())      # the field is the header's pill, which fetches this page as you type
    return page(ctx, ("%s - Search" % q) if q else "Search",
                board_header(ctx, counts_of(cards), "Search", "search") + '<main class="now search">%s</main>' % body,
                KANBAN_TABS, "")


CARD_STYLES = [("tint", "Tint"), ("solid", "Solid"), ("bar", "Left Bar"), ("none", "None")]      # Shiori's names and order
BOARD_SETTINGS = [("group", "Group By", [("area", "Area"), ("stream", "Stream (Project)"), ("family", "Family")], "area"),
                  ("doneCards", "Done Cards", [("5", "5"), ("10", "10"), ("all", "All")], "all"),
                  ("cardStyle", "Card Style", CARD_STYLES, "tint")]


# Konbini's own settings follow the signed-in person (docs/contracts/prefs.md): the account keeps them as konbini.group,
# konbini.done_cards and konbini.card_style; the cookie is the first-render path (the board reads them when it draws)
shell.APP_PREFS = {"group": {"type": "choice", "values": ["area", "stream", "family"], "cookie": True},
                   "doneCards": {"type": "choice", "values": ["5", "10", "all"], "cookie": True},
                   "cardStyle": {"type": "choice", "values": [v for v, _ in CARD_STYLES], "cookie": True}}


def setting(ctx, key):
    """A Board setting from its cookie (machiya.js writes it from /settings), else its default."""
    for k, _, choices, default in BOARD_SETTINGS:
        if k == key:
            value = (getattr(ctx, "extra", None) or {}).get(key, default)
            return value if value in dict(choices) else default
    return None


def account_section(name, session=False):
    """Settings -> Account (#account, where the header's person button points) with an identity file: who this is,
    and for a principal signed in with the built-in sign-in (a session) a sign-out button (a same-origin form post to
    /signout, vaultkit.signin; machiya.js clears the offline copies first)."""
    if not name:
        return None
    if not session:
        return ("Account", [shell.row("Signed In As", e(name))],
                "You stay signed in here, with nothing to sign out of.")
    return ("Account", [shell.row("Signed In As", e(name)),
                        '<form class="item" method="post" action="/signout"><span>This Browser</span>'
                        '<button type="submit">Sign Out</button></form>'],
            "Signs out of this browser only and removes its offline copies.")


def settings(ctx, cards, version, vaultkit, status_text, account="", session=False, state="standalone"):
    """/settings (docs/ui.md, vaultkit 0.23; settings_page sorts the sections): Appearance (Theme, Mode, Text Size: they
    follow the person to every app and device; `state` says where they are kept now), Board (this app's own settings,
    which follow the person too, and Offline Copies, this device's only row), Rooms, Account (a signed-in person only),
    About."""
    board = ("Board", [shell.select(label, key, choices, setting(ctx, key), cookie=True)
                       for key, label, choices, _ in BOARD_SETTINGS] + [shell.offline_row()],
             "Group By, Done Cards and Card Style follow you to your other devices when signed in. "
             "Offline Copies stay on this device.")
    body = shell.settings_page([shell.shared_section(ctx, ROOM, shell.rooms(), state, account), board,
                                account_section(account, session), shell.about_section(ROOM, version, status_text, vaultkit)],
                               ROOM)
    return page(ctx, "Settings", board_header(ctx, counts_of(cards), "Settings", "") + body,
                KANBAN_TABS, "")


# -- card page -----------------------------------------------------------------

def reading_section(reading, query, search_url=""):
    """Pages I've read, from Nogon (private: the authenticated pages only)."""
    if not reading:
        return ""
    rows = "".join(
        '<li><a href="%s">%s</a> <span class="when">%s%s</span> <a class="nlink" href="%s" title="Your saved copy">copy</a>%s</li>'
        % (e(r["url"]), e(r["title"]), e(r["domain"]), (" &middot; saved " + e(r["added"])) if r["added"] else "", e(r["copy"]),
           (' <span class="chip">%s</span>' % e(r["why"])) if r["why"] else "")
        for r in reading)
    more = (' <a class="nlink" href="%s">search your pages for &ldquo;%s&rdquo;</a>' % (e(search_url), e(query))) if search_url else ""
    return ('<section class="readsec"><h3 class="sechead">Pages I&rsquo;ve read</h3>'
            '<ul class="garden-list plain readlist">%s</ul><p class="none">Your saved pages, seen only by you.%s</p></section>'
            % (rows, more))


def dep_links(items):
    return " ".join('<a class="deplink" href="/p/%s">%s</a> <span class="chip col-%s colchip">%s</span>'
                    % (quote(d["slug"]), e(d["title"]), e(d.get("board") or "none"),
                       e(SHORT.get(d.get("board"), "Unsorted"))) for d in items)


def describe(text):
    """A card's description as HTML: Markdown, with [[links]] as their plain text."""
    return rendered(WIKILINK_RE.sub(lambda m: m.group(2) or m.group(1), text))


def closed_note(col, closeout):
    """The line a closed card carries: how it was closed, and how to reopen it ("" for a card that isn't archived)."""
    if col != "archived":
        return ""
    co = closeout or {}
    if co.get("outcome") == "wontdo":
        what = "Won&rsquo;t do" + ((": " + e(co["reason"])) if co.get("reason") else "")
    else:
        what = "Archived"
    return '<p class="closed" role="status"><b>%s</b> Move it back to a column to reopen it.</p>' % what


def closeout_forms(card, reason=None):
    """Archive, and Won't do with an optional reason (both a move to Archived through the card form, so a card changed
    meanwhile is refused like any other edit)."""
    slug, col = quote(card["slug"]), e(card["board"] or "")
    hidden = '<input type="hidden" name="board" value="archived"><input type="hidden" name="o_board" value="%s">' % col
    return ('<div class="closeout">'
            '<form class="archiveform" method="post" action="/p/%s">%s'
            '<button type="submit" class="quiet" title="Take it off the board; the note stays">Archive</button></form>'
            '<details class="wontdo"%s><summary>Won&rsquo;t do&hellip;</summary>'
            '<form method="post" action="/p/%s">%s<input type="hidden" name="outcome" value="wontdo">'
            '<input type="text" name="reason" value="%s" placeholder="why not? (optional)" aria-label="Reason">'
            '<button type="submit">Close Card</button></form></details></div>'
            % (slug, hidden, " open" if reason is not None else "", slug, hidden, e(reason or "")))


def detail(ctx, card, cards, events=(), claim=None, tagmsg="", pending="", reading="", dep=None, description="",
           closeout=None, areas=()):
    note = card["path"][:-3] if card["path"].endswith(".md") else card["path"]
    obsidian = obsidian_url(note)
    col = card["board"] or ""
    badges = ['<span class="chip col-%s colchip">%s</span>' % (col or "none", e(COLUMN_TITLES.get(col, "Unsorted")))]
    badges += chips(card, show_area=True)
    if card.get("stream"):
        badges.append('<a class="chip link stream" href="/streams/%s" title="Stream (project)">%s</a>'
                      % (quote(card["stream"], safe=""), e(card["stream"])))
    if card.get("goal"):
        badges.append('<a class="chip link goal" href="/goals#g-%s" title="Goal">%s</a>' % (slugify(card["goal"]), e(card["goal"])))
    if card.get("due"):
        badges.append('<span class="chip due due-%s">due %s &middot; %s</span>'
                      % (goalsmod.due_state(card) or "done", e(card["due"]), e(ago_or_in(card["due"]))))
    if card.get("blocked_by"):
        badges.append('<span class="chip dep">waiting: %s</span>' % e(card["blocked_by"]))
    if claim:
        badges.append(claim_badge(claim))
    moves = ('<form class="moves" method="post" action="/move" data-board="%s"><input type="hidden" name="slug" value="%s">%s</form>'
             % (e(col), e(card["slug"]), "".join(
                 '<button type="submit" name="board" value="%s" class="mv col-%s"%s>%s</button>'
                 % (c, c, " disabled" if c == col else "", e(SHORT[c])) for c in SHOWN)))
    shown_description = ('<section class="desc nbody">%s</section>' % describe(description)) \
        if description and description.strip() != (card.get("summary") or "").strip() else ""
    # what the board works out, not what you type: the form below has the rest
    rows = [
        ("Waits for", (dep_links((dep or {}).get("waits_for", []))
                       + "".join(' <span class="chip why" title="No such card or note">%s?</span>' % e(u)
                                 for u in (dep or {}).get("unresolved", [])))
         + (' <a class="nlink" href="/deps">graph</a>' if (dep or {}).get("waits_for") else "")),
        ("Unblocks", dep_links((dep or {}).get("unblocks", []))),
        ("Checklist", "%d/%d" % (card["checks_done"], card["checks_total"]) if card["checks_total"] else ""),
        ("Topics", " ".join('<span class="tag">%s</span>' % e(t) for t in card.get("topics") or [])),
        ("Machines", e(" ".join(card.get("machines") or []))),
        ("Family", e(card.get("family"))),
        ("Repo", link_or_text(card["repo"]) if card.get("repo") else ""),
        ("Updated", '%s <span class="when">%s</span>' % (e(card.get("updated")), e(ago(card.get("updated"))))
         if card.get("updated") else ""),
        ("Garden", ('%s<a class="chip link niwa" href="%s/n/%s">Niwa</a>' % ("" if card.get("publish") else "not published (preview, publish) ", e(GARDEN_URL), quote(note)))
         if GARDEN_URL else ""),
        ("Post", post_cell(card) if (card.get("post") or "none") != "none" else ""),
        ("Writing kit", '<a href="/p/%s/kit">outline and facts</a> &middot; <a href="/p/%s/kit.md" data-file="%s-kit.md">markdown</a>'
         % (quote(card["slug"]), quote(card["slug"]), e(card["slug"]))),
        # The note is read in Kura and edited in Obsidian; the board shows the card and its description.
        ("Note", '%s%s%s' % (
            e(card["path"]), (' <a class="chip link kura" href="%s">Kura</a>' % e(kura_url(note))) if KURA_URL else "",
            (' <a class="chip link obsidian" href="%s">Obsidian</a>' % e(obsidian)) if obsidian else "")),
    ]
    table = "".join('<tr><th>%s</th><td>%s</td></tr>' % (k, v) for k, v in rows if v)
    # Two columns on a wide window (board.css, "card page"): the card and its form in .cardmain, what the board knows
    # about it in .cardside. Narrower, the two wrappers step aside and the page reads in one column, the facts before
    # the form. .cardgrid is inside <main> so the search pill's results, which replace main's contents, never get the grid.
    body = (
        '<main class="detail cardpage"><div class="cardgrid">'
        '<div class="cardmain"><h1 class="ntitle">%s</h1><p class="badges">%s</p>%s%s%s%s%s</div>'
        '<div class="cardside"><table class="detail">%s</table>%s%s%s</div></div>'
        '<p class="foot"><a href="/">&larr; board</a> &middot; <a href="/api/cards/%s" data-file="%s.json">json</a></p></main>'
        % (e(card["title"]), "".join(badges), closed_note(col, closeout), moves,
           closeout_forms(card) if col != "archived" else "", shown_description,
           edit_form(ctx, card, description, areas)
           + '<datalist id="goals">%s</datalist>' % "".join(
               '<option value="%s">' % e(v) for v in sorted({c["goal"] for c in cards if c.get("goal")}, key=str.lower)),
           table, tags_form(card, tagmsg, pending) + repos_form(card), reading,
           history(ctx, events), quote(card["slug"]), e(card["slug"])))
    return page(ctx, card["title"], board_header(ctx, counts_of(cards), "", "") + body,
                KANBAN_TABS, "board")


# The card page's edit form: the fields it posts. It also carries each field's value as it was drawn (o_<name>), so the
# board can tell what you changed from what you only passed through, and a change to a field somebody else changed
# meanwhile is refused instead of overwriting it (the sweep's KONB-3).
FORM_FIELDS = ("title", "summary", "description", "priority", "area", "stream", "next", "due", "blocked_by", "dependsOn",
               "goal", "post", "post_url")


def form_values(card, description=""):
    return {"title": card.get("title") or "", "summary": card.get("summary") or "", "description": description,
            "priority": str(card.get("priority") or ""), "area": card.get("area") or "",
            "next": card.get("next") or "", "blocked_by": card.get("blocked_by") or "",
            "dependsOn": ", ".join(card.get("dependsOn") or []), "stream": card.get("stream") or "", "goal": card.get("goal") or "",
            "due": card.get("due") or "", "post": card.get("post") or "none", "post_url": card.get("post_url") or ""}


def link_or_text(url):
    """A link for a note's own address (repo:, post_url:), only when it is an http(s) one: a javascript: or data: value from
    frontmatter is shown as text (the CSP blocks it anyway)."""
    url = str(url or "")
    if url.lower().startswith(("http://", "https://")):
        return '<a href="%s">%s</a>' % (e(url), e(url))
    return e(url)


def edit_form(ctx, card, description="", areas=(), comment=""):
    originals = "".join('<input type="hidden" name="o_%s" value="%s">' % (k, e(v)) for k, v in form_values(card, description).items())
    return card_fields(card, form_values(card, description), originals, areas, comment)


def card_form_again(ctx, card, what, data, description="", areas=()):
    """The form on a card's page that the board refused, holding what was typed in it. what: "" (the card's own forms),
    "/tags" or "/repos"."""
    if what == "/tags":
        return tags_form(card, "", str(data.get("add") or ""), data.get("confirm") in ("1", "true", True)) if data.get("add") else ""
    if what == "/repos":
        return repos_form(card, str(data.get("add") or "")) if data.get("add") else ""
    if data.get("outcome") or data.get("board") == "archived":
        reason = str(data.get("reason") or "") if data.get("outcome") else None
        return closeout_forms(card, reason) if card.get("board") != "archived" else ""
    now = form_values(card, description)
    if not data.get("comment") and not any(k in data for k in now):
        return ""                                                       # a move: nothing was typed
    # What you changed is as you typed it; what you only passed through is as the board has it now, and so is what each
    # is compared with (o_<name>): saving again takes yours, also over somebody else's change, which the reason names.
    text = lambda v: str(v if v is not None else "").replace("\r\n", "\n")
    mine = {k: text(data[k]) for k in now if k in data and text(data[k]) != text(data.get("o_" + k, now[k]))}
    originals = "".join('<input type="hidden" name="o_%s" value="%s">' % (k, e(v)) for k, v in now.items())
    return card_fields(card, dict(now, **mine), originals, areas, str(data.get("comment") or ""))


def card_fields(card, values, originals="", areas=(), comment=""):
    """The card page's edit form holding `values` (form_values' names)."""
    get = values.get
    pri = options([("", "-"), ("1", "High (P1)"), ("2", "Normal (P2)"), ("3", "Low (P3)")], get("priority"))
    lane = options([(a, a) for a in sorted(set(areas) | {get("area")} - {""}, key=str.lower)], get("area"))
    finished = card.get("board") in ("done", "archived") or get("post") != "none"
    post = ('<label>Post <select name="post">%s</select></label>'
            '<label>Post URL <input type="text" name="post_url" value="%s" placeholder="https://example.com/blog/..."></label>'
            % (post_options(card, get("post")), e(get("post_url")))) if finished else ""
    return (
        '<form class="editform" method="post" action="/p/%s">'
        '<label>Title <input type="text" name="title" value="%s" required></label>'
        '<label>Summary <input type="text" name="summary" value="%s" placeholder="Swap in a warm LED"></label>'
        '<label>Description <textarea name="description" rows="6">%s</textarea></label>'
        '<label>Stream <input type="text" name="stream" value="%s" list="streams" placeholder="Home Repairs"></label>'
        '<label>Area <select name="area">%s</select><small>The swimlane it sits in.</small></label>'
        '<label>Priority <select name="priority">%s</select></label>'
        '<label>Next <input type="text" name="next" value="%s"></label>'
        '<label>Due <input type="date" name="due" value="%s"></label>'
        '<details class="more"><summary>More</summary>'
        '<label>Waiting on <input type="text" name="blocked_by" value="%s" placeholder="what is holding it up"></label>'
        '<label>Depends on <input type="text" name="dependsOn" value="%s" placeholder="card titles, comma-separated"></label>'
        '<label>Goal <input type="text" name="goal" value="%s" placeholder="the goal it counts toward" list="goals"></label>'
        '%s</details>'
        '<label>Comment <input type="text" name="comment" value="%s" placeholder="a line for the history"></label>'
        '%s<div class="row"><button type="submit">Save</button></div></form>'
    ) % (quote(card["slug"]), e(get("title")), e(get("summary")), in_area(get("description")),
         e(get("stream")), lane, pri, e(get("next")), e(get("due")), e(get("blocked_by")), e(get("dependsOn")), e(get("goal")),
         post, e(comment), originals)


def tags_form(card, tagmsg="", pending="", confirm=None):
    chips = "".join(
        '<form class="tagchip" method="post" action="/p/%s/tags"><input type="hidden" name="remove" value="%s">'
        '<span class="tag">%s</span><button type="submit" class="x" aria-label="remove %s">&times;</button></form>'
        % (quote(card["slug"]), e(t), e(t), e(t)) for t in card.get("tags") or [] if t.startswith(("topic/", "machine/", "effort/")))
    return ('<section class="tagsec"><h3 class="sechead">Tags</h3><div class="tagrow">%s'
            '<form class="tagadd" method="post" action="/p/%s/tags"><input type="text" name="add" placeholder="topic/x" value="%s">'
            '<label class="check"><input type="checkbox" name="confirm" value="1"%s> new tag</label>'
            '<button type="submit" class="quiet">Add</button></form></div>%s</section>'
            % (chips, quote(card["slug"]), e(pending), " checked" if (pending if confirm is None else confirm) else "",
               ('<p class="tagmsg">%s</p>' % e(tagmsg)) if tagmsg else ""))


def repos_form(card, pending=""):
    """The card's repos (the frontmatter's `repos:`, else its legacy `repo:`): chips to remove one, a box to add more, and
    Confirm when the list is the one `repo:` gave (it saves it as `repos:` and drops `repo:`). Posts to /p/<slug>/repos."""
    slug, repos = quote(card["slug"]), card.get("repos") or []
    chips = "".join(
        '<form class="tagchip" method="post" action="/p/%s/repos"><input type="hidden" name="remove" value="%s">'
        '<span class="chip repo">%s</span><button type="submit" class="x" aria-label="remove %s">&times;</button></form>'
        % (slug, e(r), e(r), e(r)) for r in repos)
    guessed = ('<form class="repoconfirm" method="post" action="/p/%s/repos"><span>From <code>repo:</code>.</span>'
               '<button type="submit" class="quiet">Confirm</button></form>' % slug) \
        if card.get("repo") and repos == [repo_name(card["repo"])] else ""
    return ('<section class="tagsec repos"><h3 class="sechead">Repos</h3><div class="tagrow">%s'
            '<form class="tagadd" method="post" action="/p/%s/repos">'
            '<input type="text" name="add"%s placeholder="name or URL" aria-label="Add a repo">'
            '<button type="submit" class="quiet">Add</button></form></div>%s'
            '<p class="repohelp">Commits in these repos show on Now.</p></section>'
            % (chips, slug, ' value="%s"' % e(pending) if pending else "", guessed))


def history(ctx, events):
    if not events:
        return ""
    items = []
    for kind, *rest in collapse_history(events):
        if kind == "event":
            items.append("<li>%s</li>" % event_line(rest[0]))
        else:
            who, group = rest
            span = "%s to %s" % (e(group[-1].get("ts", "")[11:16]), e(group[0].get("ts", "")[11:16]))
            items.append('<li><details><summary>%s &middot; %s &middot; %d notes (%s)</summary><ul>%s</ul></details></li>'
                         % (e(group[0].get("ts", "")[:10]), e(who), len(group), span,
                            "".join("<li>%s</li>" % event_line(ev) for ev in group)))
    return '<section class="history"><h3>History</h3><ul class="history">%s</ul></section>' % "".join(items)


def archived(ctx, cards, activity=None, closeouts=None):
    closeouts = closeouts or {}
    items = sorted((c for c in cards if c["board"] == "archived"), key=lambda c: c.get("updated") or "", reverse=True)

    def how(c):
        co = closeouts.get(c["slug"]) or {}
        if co.get("outcome") != "wontdo":
            return ""
        return '<span class="chip why">won&rsquo;t do</span>' + (('<p class="summary">%s</p>' % e(co["reason"])) if co.get("reason") else "")
    rows = "".join('<li><a class="ntl" href="/p/%s">%s</a> <span class="when">%s</span>%s<p class="summary">%s</p>'
                   '<div class="meta"><span class="chip area">%s</span><a class="btn quiet" href="/p/%s/kit">Write Post</a></div></li>'
                   % (quote(c["slug"]), e(c["title"]), e(ago(c.get("updated"))), how(c), e(c.get("summary") or ""),
                      e(c.get("area") or ""), quote(c["slug"]))
                   for c in items) or '<li class="none"><b>Nothing Archived</b></li>'
    body = ('<main class="posts"><p class="none">Archived cards keep their notes. Move one back from its page. '
            'Cards closed as won&rsquo;t do stay out of Posts.</p>'
            '<section><h2 class="sechead">Archived <span class="colcount">%d</span></h2><ul class="postlist plainlist">%s</ul></section></main>'
            % (len(items), rows))
    return page(ctx, "Archived", board_header(ctx, counts_of(cards), "Archived", "") + body, KANBAN_TABS, "board")


def share(ctx, cards, title="", url="", text="", lanes=()):
    body = ('<main class="detail share"><h1 class="ntitle">Capture</h1>'
            '<p class="none">Share to Konbini from your phone or browser.</p>%s</main>'
            % share_form(lanes, {"title": title, "url": url, "text": text}))
    return page(ctx, "Capture", board_header(ctx, counts_of(cards), "Capture", "") + body, KANBAN_TABS, "board")


def share_form(lanes, values):
    """The Capture form, holding what was shared (or typed, when the board refused it)."""
    get = lambda key: str(values.get(key) or "")
    return ('<form class="editform" method="post" action="/share">'
            '<label>Title <input type="text" name="title" value="%s" required></label>'
            '<label>Link <input type="text" name="url" value="%s"></label>'
            '<label>Notes <textarea name="text" rows="3">%s</textarea></label>'
            '<label>Area <select name="area">%s</select></label>'
            '<div class="row"><button type="submit">Add to Backlog</button></div></form>'
            % (e(get("title")), e(get("url")), in_area(get("text")),
               options([(l, l) for l in lanes], get("area") or "projects")))


def message(ctx, title, text, actions=(("/", "Go to the Board"),), again=""):
    """A short page (a write that wasn't saved, ...) inside the room's header and tabs, never a dead end. again: the refused
    form, or what was typed in it, under the reason."""
    body = shell.message(title, text, actions)
    if again:
        body = body.rsplit("</main>", 1)[0] + again + "</main>"
    return page(ctx, title, header(ctx, ROOM, "/", KANBAN_NAV, "") + body, KANBAN_TABS, "")


def typed_text(data):
    """What was typed in a form that can't be shown again (its card is gone): to read and copy."""
    skip = ("slug", "client_id", "board", "area", "priority", "post", "outcome", "confirm", "confirm_new_tags", "remove")
    rows = "".join('<label>%s <textarea readonly rows="3">%s</textarea></label>' % (e(k.replace("_", " ").capitalize()), e(v))
                   for k, v in data.items() if isinstance(v, str) and v.strip() and k not in skip and not k.startswith("o_")
                   and v.replace("\r\n", "\n") != str(data.get("o_" + k, "")).replace("\r\n", "\n"))
    return '<div class="editform">%s</div>' % rows if rows else ""


def not_found(ctx, what=""):
    """A 404 inside the room's header and tabs: what wasn't found, and the way home."""
    return page(ctx, "Not Found", header(ctx, ROOM, "/", KANBAN_NAV, "") + shell.not_found(ROOM, what),
                KANBAN_TABS, "")


def offline(ctx):
    """The precached /offline (shell.offline): the header and tabs, but no search box, status line or anything else
    that would be stale when it's shown."""
    body = (shell.header(ROOM, KANBAN_NAV, "", shell.rooms()) + shell.offline(ROOM) + shell.footer(ROOM))
    return shell.page(ctx, ROOM, shell.title(ROOM, "Offline"), body, KANBAN_LINK_TABS, "",
                      stylesheets=[static_url("board.css")], scripts=[static_url("outbox.js"), static_url("board.js")], icons=ICON)


# -- calendar and roundups -------------------------------------------------------

def calendar(ctx, month, cards):
    start = month["start"]
    head = "".join('<th>%s</th>' % d for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
    rows, day = [], start - datetime.timedelta(days=start.weekday())
    while day < month["end"] or day.weekday() != 0:
        cells = []
        for _ in range(7):
            inside = start <= day < month["end"]
            seen, items = {}, []
            for i in month["days"].get(day, []):
                key = (i.kind, i.title)  # machine changes fold per host, milestones per project
                if key in seen:
                    seen[key][1] += 1
                else:
                    seen[key] = [i, 1]
                    items.append(seen[key])
            lines = []
            for i, n in items[:6]:
                if i.kind == "systems":
                    label = "%s: %s" % (i.title, ("%d changes" % n) if n > 1 else i.text[:40])
                    inner = '<a href="/roundup?period=day&amp;date=%s">%s</a>' % (day.isoformat(), e(label[:48]))
                    lines.append('<div class="ev ev-systems">%s</div>' % inner)
                    continue
                label = i.title
                inner = ('<a href="/p/%s">%s</a>' % (quote(i.slug), e(label[:48]))) if i.slug else e(label[:48])
                lines.append('<div class="ev ev-%s">%s%s</div>' % (
                    i.kind, inner, (' <span class="evn">&times;%d</span>' % n) if n > 1 else ""))
            if len(items) > 6:
                lines.append('<div class="evmore">+%d more</div>' % (len(items) - 6))
            num = ('<a class="daynum" href="/roundup?period=day&amp;date=%s">%d</a>' % (day.isoformat(), day.day)
                   if inside else '<span class="daynum">%d</span>' % day.day)
            cells.append('<td class="day%s%s">%s%s</td>' % ("" if inside else " out",
                                                            " today" if day == datetime.date.today() else "",
                                                            num, "".join(lines)))
            day += datetime.timedelta(days=1)
        rows.append("<tr>%s</tr>" % "".join(cells))
        if day >= month["end"] and day.weekday() == 0:
            break
    legend = "".join('<span class="lg ev-%s">%s</span>' % (k, n) for n, k in
                     (("started", "started"), ("done", "done"), ("milestone", "milestone"),
                      ("system change", "systems"), ("new card", "idea")))
    # Projects this month as a timeline: one bar per project across the month's days.
    today = datetime.date.today()
    days_in = (month["end"] - start).days
    bars = []
    for s, en, c in month["spans"]:
        a = max(s, start)
        b = min(en or min(today, month["end"] - datetime.timedelta(days=1)), month["end"] - datetime.timedelta(days=1))
        if b < a:
            b = a
        left = (a - start).days / days_in * 100
        width = max(((b - a).days + 1) / days_in * 100, 1.5)
        marks = ""
        if start <= s < month["end"]:
            marks += '<span class="gmark gstart" title="started %s"></span>' % s.isoformat()
        if en and start <= en < month["end"]:
            marks += '<span class="gmark gend" title="finished %s"></span>' % en.isoformat()
        bars.append(
            '<div class="grow"><a class="gname" href="/p/%s">%s</a>'
            '<div class="gtrack">%s<div class="gbar col-%s%s" style="left:%.1f%%;width:%.1f%%" title="%s &rarr; %s">%s</div></div>'
            '<span class="gdates">%s <span class="chip col-badge col-%s">%s</span></span></div>'
            % (quote(c["slug"]), e(c["title"]),
               ('<span class="gtoday" style="left:%.1f%%"></span>' % ((today - start).days / days_in * 100)) if start <= today < month["end"] else "",
               c["board"] or "none", "" if en else " open", left, width, s.isoformat(), en.isoformat() if en else "ongoing", marks,
               ("%s &rarr; %s" % (s.strftime("%b %d"), en.strftime("%b %d"))) if en else s.strftime("%b %d"),   # no end: no arrow
               c["board"] or "none", e(SHORT.get(c["board"], ""))))
    spans = "".join(bars)
    # Phones: a compact month grid with dots, then only the days that have something.
    mini, daylist = [], []
    d = start - datetime.timedelta(days=start.weekday())
    while d < month["end"] or d.weekday() != 0:
        inside = start <= d < month["end"]
        items = month["days"].get(d, []) if inside else []
        kinds = []
        for i in items:
            if i.kind not in kinds:
                kinds.append(i.kind)
        dots = "".join('<i class="ev-%s"></i>' % k for k in kinds[:4])
        mini.append('<a class="mday%s%s%s" href="#d%s">%d<span class="dots">%s</span></a>'
                    % ("" if inside else " out", " today" if d == today else "", " has" if items else "",
                       d.isoformat() if inside else "", d.day, dots))
        if items:
            seen, lines = {}, []
            for i in items:
                key = (i.kind, i.title)
                if key in seen:
                    seen[key][1] += 1
                else:
                    seen[key] = [i, 1]
            for i, n in list(seen.values())[:8]:
                if i.kind == "systems":
                    label = "%s: %s" % (i.title, ("%d changes" % n) if n > 1 else i.text[:40])
                    lines.append('<div class="ev ev-systems"><a href="/roundup?period=day&amp;date=%s">%s</a></div>' % (d.isoformat(), e(label[:60])))
                else:
                    inner = ('<a href="/p/%s">%s</a>' % (quote(i.slug), e(i.title[:60]))) if i.slug else e(i.title[:60])
                    lines.append('<div class="ev ev-%s">%s%s</div>' % (i.kind, inner, (' <span class="evn">&times;%d</span>' % n) if n > 1 else ""))
            if len(seen) > 8:
                lines.append('<div class="evmore">+%d more</div>' % (len(seen) - 8))
            daylist.append('<li id="d%s"%s><a class="daynum" href="/roundup?period=day&amp;date=%s">%s</a>%s</li>'
                           % (d.isoformat(), ' class="today"' if d == today else "", d.isoformat(), d.strftime("%a %b %d"), "".join(lines)))
        d += datetime.timedelta(days=1)
        if d >= month["end"] and d.weekday() == 0:
            break
    phone = ('<div class="minigrid">%s%s</div><ul class="daylist">%s</ul>'
             % ("".join('<b>%s</b>' % w for w in ("M", "T", "W", "T", "F", "S", "S")), "".join(mini),
                "".join(daylist) or '<li class="none"><b>Nothing This Month</b></li>'))
    body = (
        '<main class="calpage">%s' % segmented("Month", [
            segment("/calendar?month=" + month["prev"].strftime("%Y-%m"), "\u2039 " + month["prev"].strftime("%b")),
            segment("/roundup?period=month&date=" + start.isoformat(), "Roundup for " + start.strftime("%B")),
            segment("/calendar?month=" + month["next"].strftime("%Y-%m"), month["next"].strftime("%b") + " \u203a")], "monthnav") +
        '<table class="cal"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (head, "".join(rows)) +
        phone +
        '<p class="legend">%s</p>' % legend +
        ('<section class="spans"><h3 class="sechead">Projects this month</h3><div class="gantt">%s</div></section>' % spans if spans else "") + '</main>')
    return page(ctx, "Calendar",
                board_header(ctx, counts_of(cards), start.strftime("%b %Y"), "calendar") + body, KANBAN_TABS, "calendar")


def roundup(ctx, r, cards):
    navline = segmented("Period", [segment("/roundup?period=%s&date=%s" % (r["kind"], r["prev"].isoformat()), "\u2039 Previous")] +
                        [segment("/roundup?period=%s&date=%s" % (k, r["start"].isoformat()), k.title(), k == r["kind"], page=True)
                         for k in ("day", "week", "month", "year")] +
                        [segment("/roundup?period=%s&date=%s" % (r["kind"], r["next"].isoformat()), "Next \u203a"),
                         segment("/roundup.md?period=%s&date=%s" % (r["kind"], r["start"].isoformat()), "Markdown",
                                 file="roundup-%s-%s.md" % (r["kind"], r["start"].isoformat()))], "monthnav periodnav")
    parts = []
    for key, name, rows in r["sections"]:
        items = []
        for row in rows:
            if isinstance(row, tuple):
                title, slug, group = row
                t = ('<a href="/p/%s">%s</a>' % (quote(slug), e(title))) if slug else e(title)
                if len(group) == 1:
                    items.append("<li><b>%s</b>: %s%s</li>" % (t, e(group[0].text), "" if r["kind"] == "day" else
                                 ' <span class="when">%s</span>' % group[0].date.strftime("%b %d")))
                else:
                    sub = "".join("<li>%s%s</li>" % (e(i.text), "" if r["kind"] == "day" else
                                                     ' <span class="when">%s</span>' % i.date.strftime("%b %d"))
                                  for i in group)
                    items.append("<li><b>%s</b><ul>%s</ul></li>" % (t, sub))
            elif key == "commit":
                items.append('<li>%s <span class="when">%s</span></li>' % (e(row.title), e(row.text)))
            else:
                t = ('<a href="/p/%s%s">%s</a>' % (quote(row.slug), "/kit" if key == "write" else "", e(row.title))) if row.slug else e(row.title)
                when = "" if r["kind"] == "day" else ' <span class="when">%s%s</span>' % (
                    "~" if row.approx else "", row.date.strftime("%b %d"))
                items.append("<li><b>%s</b>%s%s</li>" % (t, (": " + e(row.text)) if row.text else "", when))
        parts.append('<section class="rsec"><h3 class="sechead ev-%s">%s <span class="colcount">%d</span></h3>'
                     '<ul class="roundup">%s</ul></section>' % (key, e(name), len(rows), "".join(items)))
    if not parts:
        parts.append('<p class="none"><b>Nothing Recorded</b> No moves, Log rows or changes in this period.</p>')
    return page(ctx, r["label"] + " - Roundup",
                board_header(ctx, counts_of(cards), r["short"], "roundup") +
                '<main class="roundup">%s%s</main>' % (navline, "\n".join(parts)), KANBAN_TABS, "roundup")


# -- writing kits and posts --------------------------------------------------------

def post_options(card, selected=None):
    cur = selected if selected is not None else (card.get("post") or "none")
    return "".join('<option value="%s"%s>%s</option>' % (p, " selected" if p == cur else "", p) for p in POST_STATES)


def post_cell(card):
    state = card.get("post") or "none"
    out = '<span class="chip post-%s">%s</span>' % (state, e(state))
    if card.get("post_url"):
        out += " " + link_or_text(card["post_url"])
    return out


def post_form(card, cls="postform"):
    return ('<form class="%s" method="post" action="/p/%s"><label>Post <select name="post">%s</select></label>'
            '<label>URL <input type="text" name="post_url" value="%s" placeholder="https://example.com/blog/..."></label>'
            '<button type="submit" class="quiet">Save</button></form>'
            % (cls, quote(card["slug"]), post_options(card), e(card.get("post_url"))))


def size_chips(size):
    out = []
    if size.get("milestones"):
        out.append('<span class="chip">%d milestones</span>' % size["milestones"])
    if size.get("facts"):
        out.append('<span class="chip">%d facts</span>' % size["facts"])
    if size.get("images"):
        out.append('<span class="chip">%d images</span>' % size["images"])
    if size.get("days") is not None:
        out.append('<span class="chip">%d days</span>' % size["days"])
    return "".join(out)


def kit_page(ctx, card, k, html, cards):
    slug = quote(card["slug"])
    when = "%s &rarr; %s%s" % (e(k["started"] or "?"), e(k["finished"] or "not finished"), " (approx.)" if k["finished_approx"] else "")
    tools = ('<div class="kittools">'
             '<button type="button" class="kit-share" data-url="/p/%s/kit.md" data-name="%s-kit.md">Share</button>'
             '<button type="button" class="kit-copy quiet" data-url="/p/%s/kit.md">Copy Markdown</button>'
             '<a class="btn quiet" href="/p/%s/kit.md" data-file="%s-kit.md">kit.md</a><a class="btn quiet" href="/p/%s">Card</a>'
             '<a class="btn quiet" href="/posts">Posts</a></div>' % (slug, e(card["slug"]), slug, slug, e(card["slug"]), slug))
    body = ('<main class="detail kit"><h1 class="ntitle">Writing kit: %s</h1>'
            '<p class="badges"><span class="chip colchip col-%s">%s</span><span class="chip">%s</span>%s</p>'
            '%s%s<div class="nbody kitbody">%s</div>'
            '<p class="foot"><a href="/posts">&larr; posts</a> &middot; <a href="/api/cards/%s/kit" data-file="%s-kit.json">json</a></p></main>'
            % (e(card["title"]), e(card["board"] or "none"), e(COLUMN_TITLES.get(card["board"], "Unsorted")), when,
               size_chips(k["size"]), tools, post_form(card), html, slug, e(card["slug"])))
    return page(ctx, "Writing Kit: " + card["title"],
                board_header(ctx, counts_of(cards), "Writing kit", "posts") + body, KANBAN_TABS, "posts")


def posts(ctx, data, cards, show="ready"):
    show = show if show in ("ready", "progress", "skipped", "published") else "ready"
    def row(entry):
        c = entry["card"]
        slug = quote(c["slug"])
        fin = entry.get("finished") or ""
        when = ('<span class="when">%sfinished %s</span>' % ("~" if entry.get("approx") else "", e(ago(fin) or fin))) if fin else ""
        status = ('<span class="chip post-%s">%s</span>' % (entry["status"], e(entry["status"]))) if entry["status"] != "none" else ""
        exist = ""
        if entry.get("existing"):
            ex = entry["existing"][0]
            exist = ('<form class="markform" method="post" action="/p/%s"><span class="hint">Already written? '
                     '<a href="%s">%s</a> (%s)</span><input type="hidden" name="post" value="published">'
                     '<input type="hidden" name="post_url" value="%s"><button type="submit" class="quiet">Mark published</button></form>'
                     % (slug, e(ex["url"]), e(ex["title"]), e(ex["date"]), e(ex["url"])))
        skip = ('<form class="skipform" method="post" action="/p/%s"><input type="hidden" name="post" value="skipped">'
                '<button type="submit" class="quiet" title="Skip this post (reversible)">Skip</button></form>' % slug)
        return ('<li class="postrow"><div class="postmain"><a class="ntl" href="/p/%s/kit">%s</a> %s%s'
                '<p class="summary">%s</p><div class="meta">%s<span class="chip area">%s</span></div>%s</div>'
                '<div class="postacts"><a class="btn" href="/p/%s/kit">Write Post</a><a class="btn quiet" href="/p/%s">Card</a>%s</div></li>'
                % (slug, e(c["title"]), status, when, e(c.get("summary") or ""), size_chips(entry["size"]), e(c.get("area") or ""),
                   exist, slug, slug, skip))
    tabs = [("ready", "Ready to Write"), ("progress", "In Progress"), ("skipped", "Skipped"), ("published", "Published")]
    chips = [segment("/posts?show=" + k, label, k == show, len(data.get(k) or [])) for k, label in tabs if data.get(k) or k in ("ready", show)]
    parts = ['<main class="posts">',
             '<p class="none">Finished projects without a blog post. Write one, then mark the card <strong>published</strong>.</p>',
             segmented("Show", chips)]
    if show == "ready":
        parts.append('<ul class="postlist">%s</ul>' % ("".join(row(x) for x in data["ready"]) or '<li class="none"><b>All Written Up</b> Every finished project has a post, or was skipped.</li>'))
    elif show == "progress":
        parts.append('<ul class="postlist">%s</ul>' % ("".join(row(x) for x in data["progress"]) or '<li class="none"><b>No Posts in Progress</b></li>'))
    elif show == "published":
        parts.append('<ul class="garden-list plain">%s</ul>' % ("".join(
            '<li><a href="/p/%s">%s</a> &middot; <a href="%s">%s</a></li>'
            % (quote(x["card"]["slug"]), e(x["card"]["title"]), e(x["url"]), e(x["url"] or "no URL")) for x in data["published"])
            or '<li class="none"><b>Nothing Published Yet</b></li>'))
    else:
        parts.append('<p class="none">Not writing about these for now. Reconsider puts one back.</p>'
                     '<ul class="garden-list plain">%s</ul>' % ("".join(
                         '<li class="skiprow"><a href="/p/%s">%s</a> <a class="nlink" href="/p/%s/kit">write post</a>'
                         '<form class="skipform" method="post" action="/p/%s"><input type="hidden" name="post" value="none">'
                         '<button type="submit" class="quiet">Reconsider</button></form></li>'
                         % (quote(x["card"]["slug"]), e(x["card"]["title"]), quote(x["card"]["slug"]), quote(x["card"]["slug"]))
                         for x in data["skipped"]) or '<li class="none"><b>Nothing Skipped</b></li>'))
    parts.append("</main>")
    return page(ctx, "Posts", board_header(ctx, counts_of(cards), "Posts", "posts") + "\n".join(parts),
                KANBAN_TABS, "posts")
