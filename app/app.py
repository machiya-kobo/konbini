#!/usr/bin/env python3
"""konbini: project board built from vault frontmatter.

One listener, KANBAN_BIND:KANBAN_TAILNET_PORT (default 0.0.0.0:8081). KANBAN_AUTH picks who gets in:
- `tailscale` (the default): behind `tailscale serve` (HTTPS + identity headers), only requests whose
  Tailscale-User-Login is in KANBAN_TAILNET_USERS; serve strips client-supplied Tailscale-* headers, and
  requests from tagged nodes or without the header are refused. A header allow-list on a public bind can be
  spoofed, so a native install behind `tailscale serve` binds 127.0.0.1.
- `open`: no identity check at all, for localhost or a trusted LAN only; start-up
  prints a warning. It answers only when Host is an IP literal, localhost, KANBAN_BOARD_URL's host or a name in
  KANBAN_ALLOWED_HOSTS (DNS rebinding: another site's name pointed at this machine gets 403). The identity header is
  ignored (nothing vouches for it here) and writes are logged as `local`. The same-origin rule for form posts and the X-Agent handling stay as they are.

With MACHIYA_IDENTITY_FILE (Machiya's identity file, vaultkit.identity) the gate is the file instead: each request's
principal is resolved once (a token, a Tailscale login or tagged node, a trusted proxy's header with KANBAN_AUTH=header,
a session), and needs the konbini grant `read` to get in, `write` for any change, `areas` for new area/* lanes and new
tags (the owner's power that `agent == "web"` stood for). No proof or a bad one is 401, a missing grant 403. X-Agent
is a label then, and every event's actor is the principal's name. With the file, vaultkit.signin adds GET/POST /signin
(KANBAN_SIGNIN=1), POST /signout and POST /api/pair before the gate, and GET/PUT /api/prefs after it (konbini read);
their same-origin checks take KANBAN_BOARD_URL's origin. Without the file those routes are 404.

Reads: the board, card pages, GET /api/cards. Writes edit the
note's frontmatter in the board's clone, log an event to .board/events,
and the writer thread commits them as the configured author (KANBAN_GIT_AUTHOR_NAME) and pushes in batches
(writer.py). The SQLite index is only a cache: `app.py rebuild` recreates
it from the clone. Writes from the web UI need a same-origin Referer or
Origin; API callers identify themselves with X-Agent and send no Origin or Referer (an API write with another
site's Origin or Referer, or with neither X-Agent nor a same-origin header, is refused: CSRF). With Nogon sign-in, a token or an app
is never the web UI, whatever it sends.
"""
import gzip
import ipaddress
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

import datetime

# Native installs (machiya docs/install/bsd.md): settings may come from an env file, --env-file PATH or
# KANBAN_ENV_FILE (the real environment wins). Loaded before anything reads a setting: several modules below read
# theirs on import. A missing or bad file stops start-up, naming the file and line (never the line's text).
from vaultkit import envfile
try:
    # "kanban", not the room key "konbini": the settings keep their KANBAN_ prefix and env file name, so existing
    # installs keep working (modern.ROOM names everything else).
    ENV_FILE = envfile.load_for("kanban")
except (OSError, envfile.EnvFileError) as exc:
    sys.exit("konbini: env file: %s" % exc)

import deps  # noqa: E402
import goals
from vaultkit import shell
from vaultkit import changelog
from vaultkit import nogonauth
from vaultkit import names
from vaultkit import identity
from vaultkit import signin
from vaultkit import websafe
import vaultkit
import digest
import review
from blog import Blog
import kit as kit_mod
from kit import Kits
from nogon import Nogon
import links as links_mod
from links import ColdArchive, Links, NogonBackend, WaybackBackend
import modern
import common
import now as now_mod
import bus
from garden import Garden
from store import Store
from timeline import TZ, Timeline, today
from writer import (NAMED, WriteError, Writer, agent_label, client_id, nameless, note_type, shared_card, shorten,
                    too_long)

TAILNET_PORT = int(os.environ.get("KANBAN_TAILNET_PORT", "8081"))
TAILNET_USERS = set(filter(None, os.environ.get("KANBAN_TAILNET_USERS", "").split(",")))
def auth_mode(value, identity_file=""):
    """KANBAN_AUTH: "tailscale" (the default: Tailscale-User-Login must be in KANBAN_TAILNET_USERS, or in the identity
    file), "open" (no identity check, for localhost or a trusted LAN), "nogon" (Nogon's users are the sign-in, with
    the tailnet as the fallback; vaultkit.nogonauth, never with an identity file), or with an identity file "header"
    (a trusted proxy's login header, KANBAN_AUTH_HEADER). Anything else refuses to start rather than guess, and so
    does the old name "hister" (0.30.0: use nogon)."""
    try:
        value = names.auth_mode(value, "KANBAN_AUTH") or "tailscale"
    except names.OldName as err:
        raise SystemExit("konbini: %s" % err)
    allowed = ("tailscale", "open", "nogon", "header") if identity_file else ("tailscale", "open", "nogon")
    if value not in allowed:
        raise SystemExit("konbini: KANBAN_AUTH must be %s, not %r" % (" or ".join(allowed), value))
    return value


AUTH = auth_mode(os.environ.get("KANBAN_AUTH"), os.environ.get("MACHIYA_IDENTITY_FILE", "").strip())
# The address the listener binds. A native install behind `tailscale serve` binds 127.0.0.1: on a public bind the
# Tailscale-User-Login header could be sent by anyone who reaches the port.
BIND = os.environ.get("KANBAN_BIND", "0.0.0.0").strip() or "0.0.0.0"
OPEN_ACTOR = "local"            # open mode: who every event names
# Machiya's identity file (MACHIYA_IDENTITY_FILE, vaultkit.identity): who is calling and what they may do here (the
# konbini grants read, write, areas). None without one: the KANBAN_TAILNET_USERS gate and `agent == "web"`, as before.
# The session cookie's Secure flag and vaultkit's same-origin rule follow KANBAN_BOARD_URL's scheme (https unless it
# says http://), with or without an identity file.
SECURE = not os.environ.get("KANBAN_BOARD_URL", "").strip().startswith("http://")
# KANBAN_AUTH=nogon (vaultkit.nogonauth, docs/identity.md "Nogon sign-in"): the board asks the nogon-login helper who
# is calling. None in every other mode, so nothing below changes for them. It is loaded before the identity file, which
# it refuses to share a board with (not combined yet).
try:
    NOGONAUTH = nogonauth.load_for("konbini", os.environ, bind=BIND, secure=SECURE)
except identity.IdentityError as err:
    raise SystemExit("konbini: nogon sign-in: %s" % err)
try:
    IDENTITY = identity.load_for("konbini", os.environ, bind=BIND, secure=SECURE)
except identity.IdentityError as err:
    raise SystemExit("konbini: identity: %s" % err)
# vaultkit.nogonauth's principal.via for the owner in a browser: signed in through Nogon, or the tailnet login instead
BROWSER_VIA = ("nogon", "fallback", "tailscale")
# Answered without a sign-in in nogon mode, for the probes and the status page (they reach the rest only as the owner)
PROBES = ("/api/health", "/api/status", "/api/changelog")


def trusted_proxies(value):
    """KANBAN_TRUSTED_PROXIES: the peer addresses (single addresses or CIDRs, comma-separated) whose identity headers
    count. () when unset; anything that isn't an address or network refuses to start."""
    out = []
    for part in (value or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            raise SystemExit("konbini: KANBAN_TRUSTED_PROXIES: %r is not an address or network (like 192.0.2.10/32)" % part)
    return tuple(out)


def peer_trusted(address, proxies):
    """Whether a connection's peer is one of the trusted proxies; True when none are set."""
    if not proxies:
        return True
    try:
        ip = ipaddress.ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return any(ip.version == net.version and ip in net for net in proxies)


def check_trusted_proxies(headers_matter, bind, proxies):
    """A mode that believes Tailscale-User-Login (or the proxy's login header) on a bind that isn't loopback believes
    whoever can reach the port, unless the peers that may send it are named: refuse to start rather than guess."""
    if headers_matter and not proxies and not identity.is_loopback(bind):
        raise SystemExit(
            "konbini: this mode trusts the Tailscale-User-Login header (KANBAN_AUTH=tailscale or header, or nogon with its "
            "tailscale fallback), but the board listens on %s, so any peer that reaches the port could send it. Set "
            "KANBAN_TRUSTED_PROXIES to the address of the proxy in front of it (like 192.0.2.10/32; 0.0.0.0/0 trusts every "
            "peer), set KANBAN_AUTH_FALLBACK=none, or bind 127.0.0.1 behind `tailscale serve`." % bind)


# KANBAN_TRUSTED_PROXIES: when set, an identity header counts only on a connection from one of these addresses; from any
# other peer it is dropped before anything reads it, so the request is anonymous and meets the gate. Unset: every peer's
# headers count, as before (and a header-trusting mode on a non-loopback bind refuses to start, check_trusted_proxies).
TRUSTED_PROXIES = trusted_proxies(os.environ.get("KANBAN_TRUSTED_PROXIES"))
IDENTITY_HEADERS = tuple(dict.fromkeys(h for h in (
    "Tailscale-User-Login", "Tailscale-User-Name", "Tailscale-User-Profile-Pic", "Tailscale-App-Capabilities",
    "Remote-User", os.environ.get("KANBAN_AUTH_HEADER", "").strip()) if h))
check_trusted_proxies(
    (NOGONAUTH is not None and NOGONAUTH.fallback == "tailscale")
    or (NOGONAUTH is None and AUTH in ("tailscale", "header")),
    BIND, TRUSTED_PROXIES)


def host_name(value):
    """A Host header's (or a setting's) name, lowercased, without the port and trailing dot; "" when it is not a
    plain host[:port] or [v6][:port]."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        end = value.find("]")
        if end < 0 or not re.fullmatch(r"(:\d*)?", value[end + 1:]):
            return ""
        return value[1:end]
    name, _, port = value.partition(":")
    if port and not port.isdigit():
        return ""
    return name.rstrip(".")


def host_allowed(host_header, allowed):
    """KANBAN_AUTH=open's guard against DNS rebinding: a page on another site whose name is pointed at this machine
    arrives with that site's name in Host (and Origin, so same_origin() can't tell), and could read and write the
    board. Only an IP literal, localhost, KANBAN_BOARD_URL's host or a KANBAN_ALLOWED_HOSTS name is served."""
    host = host_name(host_header)
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return host in allowed


def allowed_hosts(board_url, extra):
    """The names KANBAN_AUTH=open answers to besides IP literals, normalised like a Host header."""
    names = {"localhost", host_name(urlsplit(board_url or "").netloc)}
    names |= {host_name(h) for h in (extra or "").split(",")}
    return names - {""}
REPO = os.environ.get("KANBAN_REPO", "/repo")
# Machiya stack mode: the stack keeps one vault copy (a mirror). The board still writes,
# so it keeps its own clone but borrows the mirror's objects (git alternates), and may check out only what it reads.
# Empty = standalone, the clone as it is. The mirror must be mounted at the same absolute path here and on the host.
REPO_REFERENCE = os.environ.get("KANBAN_REPO_REFERENCE", "").strip()
REPO_SPARSE = [p.strip().strip("/") for p in os.environ.get("KANBAN_REPO_SPARSE", "").split(",") if p.strip()]
DB = os.environ.get("KANBAN_DB", "/data/kanban.sqlite3")
STREAM_SECONDS = 600
MAX_BODY = 1 << 20              # writes are small: a card's fields, a comment, an order of slugs
REQUEST_TIMEOUT = 30           # seconds a client may stall mid-request (or not read the answer) before its thread is freed
DRAIN_BODY = 16 << 20           # an oversized body is read and dropped up to this, so the client sees the 413
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
# GET /api/changelog serves the app's own CHANGELOG.md (docs/principles.md, principle 7): app/CHANGELOG.md, which the
# image carries because it builds from app/
CHANGELOG = os.path.join(APP_DIR, "CHANGELOG.md")
from version import VERSION     # Konbini's release version: /api/status and Settings -> About



store = Store(DB, REPO)
writer = Writer(store)
timeline = Timeline(store)
garden = Garden(store, timeline)
# Links to this board and its sister rooms: empty = that link or feature is off (a deploy sets them).
modern.BOARD_URL = os.environ.get("KANBAN_BOARD_URL", "").rstrip("/")
# Niwa, the garden, is its own service (machiya-kobo/niwa): /garden/* here redirects there.
modern.GARDEN_URL = os.environ.get("KANBAN_NIWA_URL", "").rstrip("/")
modern.KURA_URL = os.environ.get("KANBAN_KURA_URL", "").rstrip("/")
# The Obsidian vault's name for "Open in Obsidian" links (obsidian://open?vault=<name>); empty = no such links.
modern.OBSIDIAN_VAULT = os.environ.get("KANBAN_OBSIDIAN_VAULT", "").strip()
modern.set_sisters()
ALLOWED_HOSTS = allowed_hosts(modern.BOARD_URL, os.environ.get("KANBAN_ALLOWED_HOSTS", ""))
blog = Blog(os.environ.get("KANBAN_BLOG", "/blog"), os.environ.get("KANBAN_BLOG_URL", ""),
            os.environ.get("KANBAN_BLOG_PERMALINK"))   # optional: a Jekyll blog
ARCHIVE, _warn = links_mod.archive_mode(os.environ.get("KANBAN_ARCHIVE"))
if _warn:
    print("startup: WARNING: " + _warn, flush=True)
backends = [WaybackBackend()] if ARCHIVE == "wayback" else []
# Nogon (optional): private copies of links, vault search, pages I've read. Single-user and private.


def nogon_setting(name):
    """A KANBAN_NOGON_* setting (vaultkit.names.setting): set even empty, it wins. Since 0.30.0 (the rename's stage 3)
    its old KANBAN_HISTER_* name is no longer read: set on its own, it stops the board, naming the new one."""
    try:
        return names.setting(name)
    except names.OldName as err:
        raise SystemExit("konbini: %s" % err)


NOGON_URL = nogon_setting("KANBAN_NOGON_URL") or ""
NOGON_PUBLIC = nogon_setting("KANBAN_NOGON_PUBLIC") or ""        # read even without NOGON_URL: an old name alone stops it
NOGON_TOKEN_FILE = nogon_setting("KANBAN_NOGON_TOKEN_FILE") or ""
NOGON_SAVE = links_mod.setting_on(nogon_setting("KANBAN_NOGON_SAVE"))
nogon = Nogon(NOGON_URL, NOGON_PUBLIC, token_file=NOGON_TOKEN_FILE) if NOGON_URL else None
cold = ColdArchive(os.environ["KANBAN_COLD_MAP"]) if os.environ.get("KANBAN_COLD_MAP") else None
links = Links(store, garden, backends, enabled=ARCHIVE != "none", cold=cold,
              nogon=NogonBackend(nogon) if nogon else None, nogon_save=NOGON_SAVE)
kits = Kits(store, garden, timeline, blog, modern.BOARD_URL, links, nogon, garden_url=modern.GARDEN_URL)
# The built-in sign-in, Shiori's device pairing and per-user preferences (vaultkit.signin), only with an identity file.
# Their same-origin checks take KANBAN_BOARD_URL's origin, the setting the session cookie's Secure flag already
# follows (load_for(secure=...) above); without it, only an https page naming the request's own Host counts.
SIGNIN_ORIGINS = tuple(o for o in [signin.origin_of(modern.BOARD_URL)] if o)
modern.SIGNIN_META = nogonauth.signin_meta("/signout") if NOGONAUTH is not None else ""   # machiya.js: 401 -> sign-in, Sign Out
# Preferences live in their own SQLite file next to KANBAN_DB (the board's index is a cache that `rebuild` may
# recreate; nobody's preferences go with it): <KANBAN_DB's folder>/prefs.sqlite3, 0600. With an identity file they
# are the principal's; without one (vaultkit 0.12) the Tailscale login's or open mode's owner's (identity.ambient),
# so theme and text size follow the person to a new device either way. Opened on first use.
PREFS_DB = os.path.join(os.path.dirname(os.path.abspath(DB)), "prefs.sqlite3")
_prefs = []
# Without an identity file a prefs PUT must come from KANBAN_BOARD_URL (https unless it says http://), else from the
# request's own Host over https (Tailscale serve), or over http too in open mode (prefs_origins()).
PREFS_SECURE = SECURE if os.environ.get("KANBAN_BOARD_URL", "").strip() else AUTH != "open"


def prefs_store():
    if not _prefs:
        _prefs.append(signin.Prefs(PREFS_DB))
    return _prefs[0]


# Routes that exist only with an identity file (without one they answer 404, as before). The three posts sit before
# the gate (they are how a caller gets past it). /api/prefs is served in every mode, after the gate.
SIGNIN_POSTS = {"/signin": signin.MAX_FORM, "/signout": signin.MAX_FORM, "/api/pair": signin.MAX_PAIR}
SHARED_UI = ("/static/machiya.css", "/static/machiya.js", "/static/machiya-sw.js")
# The vault push into Nogon and the note reader are Kura's (machiya-kobo/kura).


def reading_for(card):
    """Pages I've read about a card, from Nogon (private), or ([], "")."""
    if not nogon:
        return [], ""
    own = list(links.own_urls(card["path"])) + [card.get("repo") or ""]  # the note's own links
    return nogon.reading(card["title"], card.get("topics") or [], exclude=own)


def V(ctx):
    """The board's pages."""
    return modern

def dep_graph(cards):
    """Dependencies resolved with the vault index (vaultkit's wikilink rules), per request."""
    garden.index()
    return deps.build(cards, garden.resolve)


def cards_with_deps():
    cards = store.cards()
    graph = dep_graph(cards)
    return deps.decorate(cards, graph), graph


checkouts = now_mod.Checkouts(kit_mod.LOCAL_REPOS)     # the writing kit's read-only checkouts: commits for the Now page
# The workshop bus's presence (bus.py): off without KANBAN_BUS_URL. Read in its own thread; pages read its snapshot.
try:
    presence = bus.Presence.from_env()
except ValueError as err:
    raise SystemExit("konbini: %s" % err)


def live_now(cards):
    """("off" | "ok" | "down", the live agents with card_known against these cards). Never waits on the bus."""
    state, items = presence.snapshot()
    return state, bus.mark_known(items, {c["slug"] for c in cards if c.get("board")})


def claims_now(cards=None):
    """The claims as the pages show them: a card a live agent is on gets the same badge (claim["live"]), so agents
    needn't write claims. Pages only: /api/cards keeps the stored claims."""
    claims = store.claims()
    if presence.snapshot()[1] and cards is None:
        cards = store.cards()
    for item in (live_now(cards)[1] if cards is not None else ()):
        if item["card_known"]:
            claim = claims.setdefault(item["card"], {"actor": item["agent"], "agent": item["agent"], "expires": None})
            claim.setdefault("live", []).append(item)
    return claims


def now_data(cards, live=None):
    """GET /api/now and /now (now.py): what's being worked on, in the board's days."""
    day = today()
    since = common.now_since(day, TZ).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    garden.index()
    return now_mod.build(cards, timeline.notes(), store.events(since=since, limit=100000), store.last_activity(),
                         store.claims(), garden.resolve, day, TZ, checkouts=checkouts,
                         live=(live if live is not None else live_now(cards))[1])


def cards_by_path():
    return {c["path"]: c for c in store.cards()}


YEARS = range(1970, 2201)        # dates outside this are a mistake (9999-12-31 + a week overflows), not a request


def anchor_date(value):
    try:
        day = datetime.date.fromisoformat((value or "")[:10])
    except ValueError:
        return today()
    return day if day.year in YEARS else today()


def local_target(referer, keep_query=True):
    """The Referer's path (and query) when it stays on this site, else "". A path must start with one "/" not
    followed by another "/" or a "\\" (browsers read //host and /\\host as another site), and nothing in it may be a
    control character."""
    try:
        ref = urlsplit(referer or "")
    except ValueError:          # e.g. an unclosed [ in the host
        return ""
    target = ref.path + ("?" + ref.query if keep_query and ref.query else "")
    if not target.startswith("/") or target[1:2] in ("/", "\\") or any(ord(c) < 32 or ord(c) == 127 for c in target):
        return ""
    return target


GZIP_MIN = 1024                 # smaller answers aren't worth the header
GZIP_TYPES = {"text/html", "text/css", "text/javascript", "text/plain", "text/markdown", "application/json",
              "application/manifest+json", "image/svg+xml"}
GZIPPED = {}                    # (type, length, hash) -> the gzipped bytes of a cached static file


def page_headers(headers):
    """An HTML page's headers plus vaultkit's security headers (v0.13): the CSP (script-src 'self': no inline script or
    on...= attribute runs), nosniff and a same-origin Referer. A header the page already has is kept, except that a CSP
    is always added: a page with its own (the sign-in pages' frame-ancestors 'none') gets both, and both apply."""
    have = {k.lower() for k, _ in headers}
    return list(headers) + [(k, v) for k, v in shell.security_headers()
                            if k == "Content-Security-Policy" or k.lower() not in have]


def cookies(header):
    out = {}
    for part in (header or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


# Anything that reaches a header or the log: no control characters (CR and LF would split the response; a crafted link such as
# /garden/x%0D%0ASet-Cookie:... used to). Tab is fine in a header value.
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")


class HeaderInjection(ValueError):
    pass


def make_handler(listener):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"  # no keep-alive, no chunked encoding
        server_version = "konbini/1"
        timeout = REQUEST_TIMEOUT      # a client that stops sending lets its thread go

        def parse_request(self):
            """After the headers are read: an untrusted peer's identity headers go (KANBAN_TRUSTED_PROXIES)."""
            ok = super().parse_request()
            if ok and not peer_trusted(self.client_address[0] if self.client_address else "", TRUSTED_PROXIES):
                for name in IDENTITY_HEADERS:
                    del self.headers[name]
            return ok

        def log_message(self, fmt, *args):
            try:
                if urlsplit(self.path).path == "/healthz":      # the container health check polls it; keep it out of the log
                    return
            except ValueError:
                pass
            # the request without its query: a search term or a filter is the user's, not the log's
            sys.stderr.write("%s %s %s\n" % (listener, self.log_name(), re.sub(r"\?\S*", "", CONTROL.sub("?", fmt % args))))

        def send_header(self, keyword, value):
            """No header, in any answer, takes a control character (the last line of defence behind guarded()):
            vaultkit.websafe.header_value refuses CR, LF and the rest."""
            try:
                websafe.header_value(keyword)
                websafe.header_value(value)
            except ValueError:
                raise HeaderInjection("control character in a response header")
            super().send_header(keyword, value)

        def end_headers(self):
            self._started = True
            super().end_headers()

        def guarded(self, fn):
            """Runs a request: an address with a control character in its path or query (decoded, so %0D%0A counts) or one
            urlsplit can't read is a 400, and anything unexpected from the handler is a plain 500 (JSON for the API)
            instead of a dropped connection."""
            self._started = False
            try:
                try:
                    url = urlsplit(self.path)
                except ValueError:
                    raise HeaderInjection("unreadable address")
                if CONTROL.search(unquote(url.path)) or CONTROL.search(unquote(url.query)):
                    raise HeaderInjection("control character in the address")
                return fn()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                raise
            except Exception as exc:        # nothing here may kill the thread or leave the client without an answer
                bad = isinstance(exc, HeaderInjection)
                if not bad:
                    sys.stderr.write("%s %s internal error: %s\n" % (listener, self.log_name(), type(exc).__name__))
                if self._started:
                    self.close_connection = True
                    return
                try:
                    text = "bad request" if bad else "internal error"
                    try:
                        api = urlsplit(self.path).path.startswith("/api/")
                    except ValueError:
                        api = False
                    if api:
                        self.send_json(400 if bad else 500, {"error": text})
                    else:
                        self.send(400 if bad else 500, text + "\n", "text/plain")
                except Exception:
                    self.close_connection = True

        def log_name(self):
            """Who is asking, for the log: the principal and how it was proven, or the login as before."""
            if getattr(self, "headers", None) is None:      # a request line too broken to have headers
                return "-"
            if NOGONAUTH is not None:
                return self.hres().actor or "-"
            if IDENTITY is not None:
                who = self.who()
                return "%s(%s)" % (who.principal.name, who.principal.via) if who else "-"
            return OPEN_ACTOR if AUTH == "open" else self.headers.get("Tailscale-User-Login", "-")

        def hres(self):
            """KANBAN_AUTH=nogon: vaultkit.nogonauth's decision for this request (a Result), worked out once. A page is
            a browser's top-level load; everything else (an API call, a fetch, the service worker) is never redirected."""
            if getattr(self, "_hres", None) is None:
                self._hres = NOGONAUTH.resolve(self.headers, is_page=self.is_page(), path=self.path,
                                               client=self.client_address[0] if self.client_address else None)   # v0.29: the peer, for KANBAN_TRUSTED_PROXIES
            return self._hres

        def is_page(self):
            return self.command in ("GET", "HEAD") and not urlsplit(self.path).path.startswith("/api/") and self.browser()

        def who(self):
            """The identity file's answer for this request (vaultkit.identity Result), worked out once."""
            if getattr(self, "_who", None) is None:
                self._who = IDENTITY.resolve(self.headers, self.client_address[0] if self.client_address else "")
            return self._who

        def owner(self):
            """The owner: everyone the gate admits without an identity file (as before), else the file's owner."""
            if NOGONAUTH is not None:
                return self.allowed()           # one owner: whoever the gate admits (the probes pass without it)
            if IDENTITY is None:
                return True
            who = self.who()
            return bool(who) and who.principal.owner

        def can(self, action):
            """The principal holds the konbini grant `action` (read, write, areas). Without an identity file everyone
            the gate admits may read and write; the owner's powers are then `agent == "web"` (see areas())."""
            if IDENTITY is None:
                return action != "areas" and self.allowed()
            who = self.who()
            return bool(who) and who.principal.can("konbini", action)

        def principal(self):
            """Whose preferences these are: the identity file's principal, or without a file the one the old gate let
            in (identity.ambient: the Tailscale login, or open mode's owner). None: nobody known (no preferences)."""
            if NOGONAUTH is not None:
                res = self.hres()
                return res.principal if self.host_ok() and res else None
            if IDENTITY is not None:
                who = self.who()
                return who.principal if who else None
            return identity.ambient(AUTH, self.headers) if self.allowed() else None

        def signed_in(self):
            """The signed-in name for the header's person button and Settings, Account (identity file mode only)."""
            p = self.principal() if IDENTITY is not None else None
            return p.name if p else ""

        def areas(self):
            """For writer's tag checks: whether this request may add area/* lanes and new tags (the areas grant), or
            None without an identity file (the writer then asks `agent == "web"`, as before). With Nogon sign-in that
            power is a browser's alone, by its credential: a token or an app gets writer.NAMED."""
            if self.headless():
                return NAMED
            return self.can("areas") if IDENTITY is not None else None

        def allowed(self):
            if not self.host_ok():
                return False            # DNS rebinding, with or without an identity file
            if NOGONAUTH is not None:
                return bool(self.hres())
            if IDENTITY is not None:
                return self.can("read")
            if AUTH == "open":
                return True
            return self.headers.get("Tailscale-User-Login", "") in TAILNET_USERS

        def refuse(self):
            api = urlsplit(self.path).path.startswith("/api/")
            if NOGONAUTH is not None and self.host_ok():
                # signed out: a page goes to the helper (once, then a page with a link), an API call gets 401 JSON with
                # the sign-in address; a Nogon user this board doesn't admit is 403; no fallback and no helper is 503
                status, headers, body = NOGONAUTH.respond(self.hres(), is_page=self.is_page(),
                                                           ctx=shell.prefs(self.headers.get("Cookie")))
                return self.reply(status, headers, body)
            if not self.host_ok():
                status, text = 403, ("forbidden: KANBAN_AUTH=open serves localhost, IP addresses, KANBAN_BOARD_URL's "
                                     "host and KANBAN_ALLOWED_HOSTS, not %r" % self.headers.get("Host", ""))
            elif IDENTITY is not None:
                who = self.who()            # 401: no proof or a bad one; 403: nobody in the file, or no read grant
                status, text = (403, "not allowed in konbini") if who else (who.status, who.error)
            else:
                status, text = 403, "forbidden"
            if IDENTITY is not None and api:
                self.send_json(status, {"error": text}, headers=[("Cache-Control", "no-store")])
            elif IDENTITY is not None and status == 401 and (IDENTITY.signin or self.browser()):
                # a browser nobody is signed in on: vaultkit's 401 page (the plain header, nothing about the house),
                # with the way in when sign-in is on (KANBAN_SIGNIN=1), back here afterwards; else how Konbini knows
                # people. Anything that isn't a browser without sign-in keeps the plain-text answer.
                target = self.path if self.command in ("GET", "HEAD") else "/"
                html = signin.needed("konbini", signin.safe_next(target), shell.prefs(self.headers.get("Cookie")),
                                     signin=IDENTITY.signin)
                self.reply(status, list(signin.PAGE_HEADERS) + [("Set-Cookie", c) for c in self.session_cookies()],
                           html.encode())
            elif IDENTITY is not None:
                self.send(status, text + "\n", "text/plain", headers=[("Cache-Control", "no-store")])
            else:
                self.send(status, text + "\n", "text/plain")

        def browser(self):
            """A browser asking for a page (its Accept names HTML)."""
            return "text/html" in (self.headers.get("Accept") or "")

        def reply(self, status, headers, body):
            """Send a vaultkit.signin answer: (status, [(header, value)], body bytes). A page (the sign-in form) also
            gets vaultkit's security headers; its own CSP (frame-ancestors 'none') stays, and both apply."""
            if any(k.lower() == "content-type" and v.startswith("text/html") for k, v in headers):
                headers = page_headers(headers)
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def host_ok(self):
            """Open mode's DNS-rebinding rule, which comes before everything, the sign-in routes too."""
            return AUTH != "open" or host_allowed(self.headers.get("Host"), ALLOWED_HOSTS)

        def host_refused(self):
            if self.host_ok():
                return False
            self.refuse()
            return True

        def signin_post(self, path):
            """POST /signin, /signout and /api/pair (vaultkit.signin), before the gate: they are how a caller gets
            past it. Their bodies are read with signin.read_body and its limits, and Konbini's own CSRF rules don't
            apply: sign-in and sign-out have vaultkit's same-origin rule (SIGNIN_ORIGINS), and pairing carries no
            cookie (the one-time code is the proof), so it needs neither X-Agent nor an Origin."""
            if self.host_refused():
                return
            if self.command != "POST":
                return self.reply(405, [("Content-Type", "text/plain"), ("Allow", "POST")], b"POST only\n")
            body = signin.read_body(self.headers, self.rfile, SIGNIN_POSTS[path])
            if body is None:
                self.close_connection = True
                return self.reply(413, [("Content-Type", "text/plain"), ("Connection", "close")],
                                  b"request body too large\n")
            client = self.client_address[0] if self.client_address else ""
            if path == "/signin":
                return self.reply(*signin.handle_post(IDENTITY, self.headers, body, client, SIGNIN_ORIGINS))
            if path == "/signout":
                return self.reply(*signin.handle_signout(IDENTITY, self.headers, SIGNIN_ORIGINS))
            return self.reply(*signin.handle_pair(IDENTITY, self.headers, body, client))

        def nogon_signout(self):
            """POST /signout in nogon mode, before the gate (a signed-out or expired session may still sign out): the
            helper ends the Nogon session and every id on it, the cookie is cleared, and the browser empties its HTTP
            cache and goes to / (which sends it to the helper's sign-in). Same-origin only: vaultkit's rule."""
            if self.host_refused():
                return
            if self.command != "POST":
                return self.reply(405, [("Content-Type", "text/plain"), ("Allow", "POST")], b"POST only\n")
            if signin.read_body(self.headers, self.rfile, signin.MAX_FORM) is None:
                self.close_connection = True
                return self.reply(413, [("Content-Type", "text/plain"), ("Connection", "close")], b"request body too large\n")
            if not signin.same_origin(self.headers, SECURE, SIGNIN_ORIGINS):
                return self.reply(403, [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store")],
                                  b"cross-site sign-out refused\n")
            _, cookies = NOGONAUTH.signout(self.headers)
            self.reply(303, [("Location", "/"), ("Cache-Control", "no-store"), ("Clear-Site-Data", '"cache"')]
                       + [("Set-Cookie", c) for c in cookies], b"")

        def prefs(self):
            """GET/PUT /api/prefs, after the gate (konbini read), as the resolved principal (without an identity file:
            identity.ambient's). A PUT follows vaultkit's rule, not the board's /api write rule: a token
            (Authorization) needs no Origin and no X-Agent (a browser never adds a token on its own); a cookie,
            Tailscale, proxy or open-mode principal must be same-origin (SIGNIN_ORIGINS). Preferences aren't the
            board, so no write grant is asked."""
            body = b""
            if self.command == "PUT":
                body = signin.read_body(self.headers, self.rfile, signin.MAX_PREFS)
                if body is None:
                    self.close_connection = True
                    return self.reply(413, list(signin.JSON_HEADERS) + [("Connection", "close")],
                                      b'{"error": "request body too large"}')
            method = "GET" if self.command == "HEAD" else self.command
            if NOGONAUTH is not None:      # the account's, from the helper (vaultkit 0.21, docs/contracts/prefs.md)
                fwd = NOGONAUTH.forward_prefs(self.hres(), method, self.headers, body, self.prefs_origins())
                if fwd is not None:
                    return self.reply(*fwd)
            secure = IDENTITY.secure if IDENTITY is not None else PREFS_SECURE
            status, headers, out = signin.handle_prefs(prefs_store(), self.principal(), method, self.headers, body,
                                                       secure, self.prefs_origins())
            self.reply(status, headers + [("Set-Cookie", c) for c in self.session_cookies()], out)

        def prefs_origins(self):
            """Where a cookie-borne (or open-mode) prefs PUT may come from: KANBAN_BOARD_URL's origin; else, in open
            mode with no identity file, this request's own Host, which host_allowed() already checked (an IP literal,
            localhost or a listed name, never a name a stranger's page pointed here), so the theme syncs over plain
            http on localhost too. vaultkit's rule alone refuses every plain-http page without origins."""
            if SIGNIN_ORIGINS or IDENTITY is not None or AUTH != "open":
                return SIGNIN_ORIGINS
            host = (self.headers.get("Host") or "").strip().lower()
            return ("http://" + host, "https://" + host) if host_allowed(host, ALLOWED_HOSTS) else ()

        def public_asset(self, path):
            """What answers before the gate: the room's icons always (a browser asks for its tab icon before anyone has
            signed in) and, when sign-in is on, the shared UI the sign-in page needs: vendored static files, no board data."""
            if path.startswith("/static/icons/") or path == "/favicon.ico":
                return True             # the room's icons: the sign-in page's tab icon, no board data, in every mode
            return IDENTITY is not None and IDENTITY.signin and path in SHARED_UI

        def session_cookies(self):
            """Set-Cookie values for this response: a renewed session, or a bad one cleared (vaultkit.identity)."""
            if getattr(self, "_hres", None) is not None:
                return self._hres.cookies
            return self._who.cookies if getattr(self, "_who", None) is not None else ()

        def to_niwa(self, path):
            """/garden/<rest> (the garden's old home here) -> Niwa."""
            url = urlsplit(self.path)
            rest = websafe.location(path[len("/garden"):] or "/")        # the decoded path, encoded again: nothing raw in a header
            return modern.GARDEN_URL + rest + ("?" + url.query if url.query else "")

        def ctx(self):
            # first render: the cookies, else the account's shared settings (a fresh browser has no cookies yet)
            p = shell.prefs(self.headers.get("Cookie"), account=self.hres().prefs if NOGONAUTH is not None else None)
            c = common.Ctx(p.theme, p.text, p.extra)
            c.palette = p.palette                                        # the chosen theme (vaultkit 0.15)
            c.status = footer_status()
            c.alert = board_alert()
            c.prefs_url = "/api/prefs" if self.principal() else ""     # machiya.js syncs theme and text size
            c.who = self.signed_in()
            c.areas, c.streams = known_areas(), known_streams()       # the New Card dialog every page carries
            c.alert_links = [(os.path.splitext(os.path.basename(r))[0], modern.obsidian_url(r[:-3]))
                             for r in store.phone_conflicts[:5]] if modern.OBSIDIAN_VAULT else []
            return c

        def send(self, status, body, ctype="text/html", headers=()):
            if ctype == "text/html":
                headers = page_headers(headers)
            have = {k.lower() for k, _ in headers}      # vaultkit.websafe: nosniff, framing and referrer rules on every answer
            headers = list(headers) + [(k, v) for k, v in websafe.base_headers() if k.lower() not in have]
            if isinstance(body, str):
                data = body.encode("utf-8")
                ctype += "; charset=utf-8"
            else:
                data = body
            if ctype.startswith("text/html") and getattr(self, "_hres", None) is not None and self._hres.banner:
                # signed in through the tailnet because sign-in is unavailable: say so at the top of the page
                data = re.sub(rb"(<main\b[^>]*>)", lambda m: m.group(1) + nogonauth.banner_html().encode("utf-8"), data,
                              count=1)
            headers, data = self.compressed(ctype, headers, data)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            for k, v in headers:
                self.send_header(k, v)
            for c in self.session_cookies():
                self.send_header("Set-Cookie", c)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def compressed(self, ctype, headers, data):
            """(headers, data) gzipped when the client takes it and it is text worth it: a board of hundreds of cards is
            hundreds of KB of HTML and JSON, a tenth of that over the wire (tailscale serve doesn't compress). A cached
            file (it has a max-age) is compressed once."""
            if len(data) < GZIP_MIN or not ctype.split(";")[0] in GZIP_TYPES or "gzip" not in (self.headers.get("Accept-Encoding") or ""):
                return headers, data
            cached = any(k.lower() == "cache-control" and "max-age" in v for k, v in headers)
            key = (ctype, len(data), hash(data)) if cached else None
            packed = GZIPPED.get(key) if key else None
            if packed is None:
                packed = gzip.compress(data, compresslevel=5 if not cached else 9, mtime=0)
                if key:
                    if len(GZIPPED) >= 32:
                        GZIPPED.pop(next(iter(GZIPPED)))
                    GZIPPED[key] = packed
            vary = [v for k, v in headers if k.lower() == "vary"]
            headers = [(k, v) for k, v in headers if k.lower() != "vary"]
            headers += [("Content-Encoding", "gzip"), ("Vary", ", ".join(vary + ["Accept-Encoding"]))]
            return headers, packed

        def stream(self):
            """Server-sent events: one `rev` message whenever the board changes.

            HTTP/1.0 with no Content-Length, so the response simply streams
            until either side closes; tailscale serve flushes event streams
            immediately. Clients reconnect after STREAM_SECONDS."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            for c in self.session_cookies():
                self.send_header("Set-Cookie", c)
            self.end_headers()
            last, started, beat = None, time.time(), time.time()
            try:
                self.wfile.write(b"retry: 5000\n\n")
                while time.time() - started < STREAM_SECONDS:
                    rev = store.meta("rev")
                    if rev != last:
                        self.wfile.write(("data: %s\n\n" % rev).encode())
                        self.wfile.flush()
                        last = rev
                    elif time.time() - beat > 20:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        beat = time.time()
                    time.sleep(1)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def send_json(self, status, obj, headers=()):
            self.send(status, json.dumps(obj, indent=1), "application/json", headers)

        def do_HEAD(self):
            self.do_GET()

        # -- writes ----------------------------------------------------

        def actor(self):
            # With an identity file: the principal's name ("local" in open mode). Without: open mode is always
            # "local" (nothing vouches for the header there), else the Tailscale login.
            if NOGONAUTH is not None:
                # continuity: the owner signed in through Nogon is the same person in the history and the roundups as the
                # owner on the tailnet, so with exactly one tailnet login in KANBAN_TAILNET_USERS events keep that actor
                p = self.hres().principal
                one = sorted(NOGONAUTH.fallback_users)
                return p.name if p.via == "fallback" or len(one) != 1 else one[0]
            if IDENTITY is not None:
                return self.who().principal.name
            return OPEN_ACTOR if AUTH == "open" else self.headers.get("Tailscale-User-Login", "")

        def agent(self):
            # a label for the history ("which session did this"); with an identity file never a permission
            label = agent_label(self.headers.get("X-Agent"))
            if self.headless() and nameless(label):
                return self.via()       # "token" or "app": "web" is a browser's, and an Origin header doesn't make one
            return label or "web"

        def via(self):
            """How this request's principal was proven, for the event log: "nogon" (a browser signed in through Nogon),
            "token", "app", "fallback", "tailscale", "open", "session", … Without what the identity file adds after a
            colon (a token's id, a device's name)."""
            p = self.principal()
            return (p.via if p else "").split(":")[0]

        def headless(self):
            """Nogon sign-in, and a caller that isn't a signed-in browser (or the tailnet login standing in for one): a
            room token, an app. It may do everything but the maintainer's own: see areas()."""
            return NOGONAUTH is not None and self.via() not in BROWSER_VIA

        def body(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise WriteError(400, "invalid Content-Length")
            if length < 0:
                raise WriteError(400, "invalid Content-Length")
            if length > MAX_BODY:
                left = min(length, DRAIN_BODY)      # unread data at close would reset the connection before the 413
                while left > 0:
                    chunk = self.rfile.read(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
                raise WriteError(413, "request body too large (%d bytes at most)" % MAX_BODY)
            raw = self.rfile.read(length) if length else b""
            if "json" in (self.headers.get("Content-Type") or ""):
                try:
                    data = json.loads(raw or b"{}")
                except ValueError:
                    raise WriteError(400, "invalid JSON")
                if not isinstance(data, dict):
                    raise WriteError(400, "the JSON body must be an object")
                return data
            form = parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True)
            return {k: v[-1] for k, v in form.items()}

        def same_origin(self):
            host = self.headers.get("Host", "")
            ref = self.headers.get("Origin") or self.headers.get("Referer") or ""
            return bool(host) and urlsplit(ref).netloc == host

        def back(self, fallback="/"):
            target = local_target(self.headers.get("Referer")) or fallback
            self.send(302, "", "text/plain", headers=[("Location", target or "/")])

        def do_write(self):
            self.guarded(self._write)

        def _write(self):
            url = urlsplit(self.path)
            path = unquote(url.path)
            if IDENTITY is not None and path in SIGNIN_POSTS:
                return self.signin_post(path)
            if NOGONAUTH is not None and path == "/signout":
                return self.nogon_signout()
            if not self.allowed():
                self.refuse()
                return
            if path in SIGNIN_POSTS:            # no identity file: these routes don't exist
                return self.send_json(404, {"error": "not found"}) if path.startswith("/api/") \
                    else self.send(404, "not found\n", "text/plain")
            if path == "/api/prefs":
                return self.prefs()
            if path == "/api/garden/suggest" or path == "/garden" or path.startswith("/garden/"):
                # The garden's writes and suggestions are Niwa's.
                target = modern.GARDEN_URL + "/api/suggest" if path == "/api/garden/suggest" else self.to_niwa(path)
                self.send(308, "", "text/plain", headers=[("Location", target)])
                return
            api, data = path.startswith("/api/"), {}
            try:
                data = self.body()
                if not api and not self.same_origin():
                    raise WriteError(403, "cross-site form post refused")
                if api and not self.same_origin():
                    # Like machiya-mcp: a browser always names the page it posts from, so an Origin (or Referer) that
                    # isn't the board's own is another site's page riding the owner's login (CSRF). Agents and
                    # scripts send neither, and name themselves with X-Agent; a write that does neither is refused.
                    if self.headers.get("Origin") or self.headers.get("Referer"):
                        raise WriteError(403, "cross-site API write refused")
                    if not agent_label(self.headers.get("X-Agent")):
                        raise WriteError(403, "an API write names its caller with X-Agent")
                if not self.can("write"):
                    raise WriteError(403, "not allowed: changing the board needs the konbini write grant")
                actor, agent, areas, via = self.actor(), self.agent(), self.areas(), self.via()
                if api and agent == "web" and not self.same_origin():
                    agent = "api"
                if self.command == "PATCH" and path.startswith("/api/cards/"):
                    card = writer.update(path[len("/api/cards/"):], data, actor, agent,
                                         self.headers.get("If-Match"), areas=areas, via=via)
                    self.send_json(200, card)
                elif self.command == "POST" and path == "/api/cards":
                    self.send_json(201, writer.create(data, actor, agent, areas=areas, via=via))
                elif self.command == "POST" and re.match(r"^/api/cards/[^/]+/events$", path):
                    slug = path.split("/")[3]
                    if not store.card(slug):
                        raise WriteError(404, "not found")
                    text = str(data.get("body") or "").strip()
                    if not text:
                        raise WriteError(422, "body is required")
                    cid, etype = client_id(data.get("client_id")), note_type(data.get("type"))
                    with writer.lock:
                        ev = writer.store.event_by_client(cid, etype, slug) if cid else None    # a retry: already written
                        if not ev:
                            if too_long("comment", text):
                                raise too_long("comment", text)
                            ev = writer.event(slug, etype, actor, agent, via, body=text, client_id=cid)
                            writer.touch(slug, slug + " (note)")
                    self.send_json(201, ev)
                elif self.command in ("POST", "DELETE") and re.match(r"^/api/cards/[^/]+/claim$", path):
                    slug = path.split("/")[3]
                    if not store.card(slug):
                        raise WriteError(404, "not found")
                    try:
                        minutes = 0 if self.command == "DELETE" else int(data.get("minutes") or 15)
                    except (TypeError, ValueError, OverflowError):
                        raise WriteError(422, "minutes must be a whole number")
                    store.claim(slug, actor, agent, min(minutes, 240))
                    self.send_json(200, {"card": slug, "claimed_by": agent if minutes else None, "minutes": minutes})
                elif self.command == "POST" and path == "/api/order":
                    slugs = data.get("slugs") or []
                    if not isinstance(slugs, list) or not all(isinstance(x, str) for x in slugs) or len(slugs) > 500:
                        raise WriteError(422, "slugs must be a list of card slugs")
                    origin = data.get("from") if isinstance(data.get("from"), dict) else None
                    skipped, failed = writer.order(slugs, data.get("board"), actor, agent, areas=areas, via=via, origin=origin)
                    self.send_json(200, dict({"ok": True, "skipped": skipped}, **({"failed": failed} if failed else {})))
                # HTML forms (no JavaScript needed)
                elif self.command == "POST" and path == "/move":
                    writer.update(data.get("slug", ""), {"board": data.get("board")}, actor, agent, areas=areas, via=via)
                    self.back()
                elif self.command == "POST" and re.match(r"^/p/[^/]+/tags$", path):
                    slug = path.split("/")[2]
                    add = [t.strip().lstrip("#") for t in str(data.get("add") or "").replace(",", " ").split() if t.strip()]
                    remove = [t for t in [str(data.get("remove") or "").strip()] if t]
                    try:
                        writer.update(slug, {"tags_add": add, "tags_remove": remove,
                                             "confirm_new_tags": data.get("confirm") in ("1", "true", True)},
                                      actor, agent, areas=areas, via=via)
                    except WriteError as err:
                        if err.extra.get("code") == "unknown_tag":
                            self.send(302, "", "text/plain", headers=[("Location", "/p/%s?tagmsg=%s&pending=%s" % (
                                slug, quote("new tag: tick 'new tag' to create " + ", ".join(err.extra.get("tags") or add)), quote(" ".join(add))))])
                            return
                        raise
                    self.send(302, "", "text/plain", headers=[("Location", "/p/" + slug)])
                elif self.command == "POST" and re.match(r"^/p/[^/]+/repos$", path):
                    # The card page's repo chips: add names, remove one, or keep the list as shown (Confirm, for the
                    # mapping a legacy repo: line gave). Applied to the card as it is now, like the tag chips, so a page
                    # left open doesn't undo a change made meanwhile.
                    slug = path.split("/")[2]
                    with writer.lock:
                        card = store.card(slug)
                        if not card:
                            raise WriteError(404, "not found")
                        remove = str(data.get("remove") or "").strip().lower()
                        repos = [r for r in card.get("repos") or [] if r.lower() != remove]
                        add = [r for r in str(data.get("add") or "").replace(" ", ",").split(",") if r.strip()]
                        writer.update(slug, {"repos": repos + add}, actor, agent, areas=areas, via=via)
                    self.send(302, "", "text/plain", headers=[("Location", "/p/" + slug)])
                elif self.command == "POST" and path.startswith("/p/"):
                    slug = path[3:]
                    # Only what you changed is saved: the form carries each field as it was drawn (o_<name>), and a field
                    # you changed that somebody else changed meanwhile is refused (a card page open for an hour must not
                    # revert what an agent wrote in the meantime).
                    # One lock from the comparison to the write, so a change that lands in between is seen, not overwritten.
                    with writer.lock:
                        card = store.card(slug)
                        if not card:
                            raise WriteError(404, "not found")      # no orphan note for a card that doesn't exist
                        now = dict(modern.form_values(card, writer.description(card)), board=card.get("board") or "")   # o_board: a move made offline
                        fields = {}
                        for k in ("board", "status", "next", "blocked_by", "waiting", "priority", "post", "post_url", "dependsOn", "stream",
                                  "goal", "due", "title", "summary", "description", "area"):
                            if k not in data:
                                continue
                            value = str(data[k] if data[k] is not None else "").replace("\r\n", "\n")   # a browser posts CRLF
                            orig = data.get("o_" + k)
                            if isinstance(orig, str):
                                orig = orig.replace("\r\n", "\n")
                            if k == "board" and value != orig and value == now[k] == "archived":    # somebody else archived it meanwhile
                                if str(data.get("outcome") or "") != "wontdo":
                                    continue                            # that is what was asked
                                raise WriteError(409, "somebody else archived this card since you opened the page",
                                                 code="version_conflict")
                            if orig is None:                            # no original (a quick-move form, an old page): only a real change
                                if k not in now or value != now[k]:
                                    fields[k] = data[k]
                            elif value != orig:
                                if now.get(k, orig) != orig:
                                    raise WriteError(409, "%s changed since you opened this page (now: %s); save again to use yours"
                                                     % (k, shorten(now[k], 80) or "empty"), code="version_conflict")
                                fields[k] = data[k]
                        if str(data.get("outcome") or "") == "wontdo" and fields.get("board") == "archived":
                            fields["outcome"], fields["reason"] = "wontdo", data.get("reason") or ""
                        comment = str(data.get("comment") or "").strip()
                        cid = client_id(data.get("client_id"))
                        if cid and writer.store.event_by_client(cid, "comment", slug):
                            comment = ""                                # a retry of one that was saved
                        if too_long("comment", comment):                # before the update: the form is saved whole or not at all
                            raise too_long("comment", comment)
                        if fields:
                            writer.update(slug, fields, actor, agent, areas=areas, via=via)
                        if comment:                                     # after the update validated: a failed save adds no duplicate
                            writer.event(slug, "comment", actor, agent, via, body=comment, client_id=cid)
                            writer.touch(slug, slug + " (note)")
                    self.back("/p/" + slug)
                elif self.command == "POST" and path == "/share":
                    shared = shared_card(data.get("title"), data.get("text"), data.get("url"))
                    card = writer.create(dict(shared, area=data.get("area") or "projects", board="backlog",
                                              client_id=data.get("client_id")),
                                         actor, agent, areas=areas, via=via, whole=True)
                    self.send(302, "", "text/plain", headers=[("Location", "/p/" + card["slug"])])
                elif self.command == "POST" and path == "/new":
                    fields = {k: data.get(k) for k in ("title", "area", "board", "summary", "stream", "priority", "description")}
                    fields["confirm_new_tags"] = data.get("confirm_new_tags") in ("1", "true", True)   # the first-lane box
                    card = writer.create(fields, actor, agent, areas=areas, via=via)
                    self.send(302, "", "text/plain", headers=[("Location", "/p/" + card["slug"])])
                else:
                    raise WriteError(405, "no such write endpoint")
            except WriteError as e:
                close = [("Connection", "close")] if e.status == 413 else []
                if api:
                    self.send_json(e.status, dict(error=e.message, **e.extra), close)
                else:
                    self.not_saved(path, data, e.status, e.message, close)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                raise
            except Exception as exc:        # a fault in the board: a form still comes back with what was typed in it
                if api or self._started:
                    raise
                sys.stderr.write("%s %s internal error: %s\n" % (listener, self.log_name(), type(exc).__name__))
                self.not_saved(path, data, 500, "the board had an error")

        def not_saved(self, path, data, status, why, headers=()):
            """The page for a form that was refused: the reason, and the form again with what was typed, so a browser without
            JavaScript loses nothing. (board.js and outbox.js read the reason from it: `main.msg p`, the first one.)"""
            ctx, again = self.ctx(), ""
            if not self.same_origin():      # another site's form: nothing of it is shown
                data = {}
            slug = path.split("/")[2] if path.startswith("/p/") else ""
            card = store.card(slug) if slug else None
            if card:
                again = modern.card_form_again(ctx, card, path[len("/p/" + slug):], data, writer.description(card), known_areas())
            elif path == "/new":
                again = modern.new_again(ctx, data)
            elif path == "/share":
                again = modern.share_form(sorted({c["area"] for c in store.cards() if c["board"]} | {"projects"}), data)
            self.send(status, V(ctx).message(ctx, "Not Saved", why, again=again or modern.typed_text(data)), headers=headers)

        do_POST = do_PATCH = do_PUT = do_DELETE = do_write

        def do_GET(self):
            self.guarded(self._get)

        def _get(self):
            if urlsplit(self.path).path == "/healthz":      # liveness only: no data, no identity check, any KANBAN_AUTH
                self.send(200, "ok\n", "text/plain", headers=[("Cache-Control", "no-store")])
                return
            url = urlsplit(self.path)
            path, query = unquote(url.path), parse_qs(url.query)
            if IDENTITY is not None and path == "/signin":       # before the gate: the way in
                if not self.host_refused():
                    self.reply(*signin.handle_get(IDENTITY, self.headers, url.query))
                return
            if IDENTITY is not None and path in SIGNIN_POSTS:    # /signout, /api/pair: POST only
                if not self.host_refused():
                    self.reply(405, [("Content-Type", "text/plain"), ("Allow", "POST")], b"POST only\n")
                return
            probe = NOGONAUTH is not None and path in PROBES and self.host_ok()
            if not (self.public_asset(path) and self.host_ok()) and not probe and not self.allowed():
                self.refuse()
                return
            if path == "/api/prefs":
                return self.prefs()
            ctx = self.ctx()
            if path == "/manifest.webmanifest":
                self.send(200, json.dumps(modern.manifest(ctx.theme, self.headers, getattr(ctx, "palette", None)), indent=1), "application/manifest+json",
                          headers=[("Cache-Control", "no-cache"), ("Vary", shell.MANIFEST_VARY)])
                return
            if path == "/sw.js":
                self.send(200, modern.service_worker(), "text/javascript", headers=[("Cache-Control", "no-cache")])
                return
            if path == "/offline":
                self.send(200, V(ctx).offline(ctx))
                return
            if path == "/favicon.ico":      # what a browser or a tool asks for first: the room's favicon.ico
                path = modern.icon_url(".ico")
            if path.startswith("/static/icons/"):
                name = path.rsplit("/", 1)[1]
                rest = name[len("kanban"):] if name.startswith("kanban") else None
                if rest is not None and modern.ROOM + rest in modern.ICONS:
                    # the icons' old names (kanban-*): home-screen icons and old caches still ask for them
                    self.send(301, "", "text/plain", headers=[("Location", modern.icon_url(rest)),
                                                             ("Cache-Control", "public, max-age=604800")])
                elif name in modern.ICONS:
                    ctype = {".svg": "image/svg+xml", ".ico": "image/x-icon"}.get(name[-4:], "image/png")
                    with open(os.path.join(modern.ICON_DIR, name), "rb") as f:
                        # asset_headers: an SVG icon is sandboxed (it can't run script on the board's origin)
                        self.send(200, f.read(), ctype, headers=[("Cache-Control", "public, max-age=604800")]
                                  + [h for h in (websafe.base_headers() if name.endswith(".ico") else websafe.asset_headers(name))
                                     if h[0] != "Content-Type"])
                else:
                    self.send(404, "not found\n", "text/plain")
                return
            if (path == "/garden" or path.startswith("/garden/")) and modern.GARDEN_URL:
                self.send(302, "", "text/plain", headers=[("Location", self.to_niwa(path))])
                return
            if path == "/now":
                cards = cards_with_deps()[0]
                live = live_now(cards)
                self.send(200, V(ctx).now(ctx, cards, claims_now(cards), store.meta("rev"), now_data(cards, live), live[0]))
                return
            if path == "/api/now":
                self.send_json(200, now_data(store.cards()))
                return
            if path == "/search":
                ctx.q = (query.get("q") or [""])[0][:200]
                self.send(200, V(ctx).search_page(ctx, cards_with_deps()[0], ctx.q, claims_now()))
                return
            if path == "/goals":
                cards = cards_with_deps()[0]
                self.send(200, V(ctx).goals_page(ctx, cards, goals.build(cards), goals.due_soon(cards)))
                return
            if path == "/timeline":
                cards = cards_with_deps()[0]
                group = "stream" if (query.get("by") or [""])[0] == "stream" else "area"
                try:
                    months = min(max(int((query.get("months") or ["7"])[0]), 1), 24)
                except ValueError:
                    months = 7
                try:
                    start = datetime.date.fromisoformat((query.get("from") or [""])[0] + "-01")
                    if start.year not in YEARS:
                        raise ValueError("year out of range")
                except ValueError:
                    first = datetime.date.today().replace(day=1)
                    start = (first - datetime.timedelta(days=4 * 30)).replace(day=1)   # four months back, three ahead
                end = start
                for _ in range(months):
                    end = (end + datetime.timedelta(days=32)).replace(day=1)
                self.send(200, V(ctx).timeline_page(ctx, cards, timeline.range(start, end, cards, group), start, end, group))
                return
            if path in ("/plan", "/streams"):          # Plan opens on Streams
                self.send(200, V(ctx).streams_page(ctx, cards_with_deps()[0], "Plan" if path == "/plan" else "Streams"))
                return
            if path.startswith("/streams/"):
                html = V(ctx).stream_page(ctx, unquote(path[len("/streams/"):]), cards_with_deps()[0], claims_now(),
                                          store.meta("rev"))
                self.send(200 if html else 404, html or V(ctx).not_found(ctx, path))
                return
            if path == "/deps":
                cards, graph = cards_with_deps()
                self.send(200, V(ctx).deps_page(ctx, cards, graph, deps.mermaid(cards, graph)))
                return
            if path == "/api/review":
                data = review.build(cards_with_deps()[0], lambda slug: store.events(card=slug, limit=200),
                                    store.last_activity())
                self.send_json(200, review.as_json(data))
                return
            if path == "/review":
                cards = cards_with_deps()[0]
                data = review.build(cards, lambda slug: store.events(card=slug, limit=200), store.last_activity())
                self.send(200, V(ctx).review(ctx, cards, data, claims_now(cards), store.meta("rev")))
                return
            if path == "/":
                html = V(ctx).board(ctx, cards_with_deps()[0], (query.get("lane") or [None])[0],
                                    store.meta("imported"), claims_now(), store.meta("rev"),
                                    query=query, activity=store.last_activity(), areas=known_areas())
                self.send(200, html)
            elif path == "/archived":
                every = store.cards()
                closeouts = {c["slug"]: store.closeout(c["slug"]) for c in every if c["board"] == "archived"}
                self.send(200, V(ctx).archived(ctx, every, store.last_activity(), closeouts))
            elif path == "/share":
                lanes = sorted({c["area"] for c in store.cards() if c["board"]} | {"projects"})
                self.send(200, V(ctx).share(ctx, store.cards(), (query.get("title") or [""])[0], (query.get("url") or [""])[0],
                                           (query.get("text") or [""])[0], lanes))
            elif path == "/posts":
                self.send(200, V(ctx).posts(ctx, kits.posts(), store.cards(), (query.get("show") or ["ready"])[0]))
            elif re.match(r"^/p/[^/]+/kit(\.md)?$", path):
                slug = path.split("/")[2]
                card = store.card(slug)
                if not card:
                    self.send(404, V(ctx).not_found(ctx, path))
                else:
                    k = kits.build(card)
                    md = kits.markdown(k)
                    if path.endswith(".md"):
                        self.send(200, md, "text/markdown")
                    else:
                        self.send(200, V(ctx).kit_page(ctx, card, k, kits.html(md), store.cards()))
            elif path.startswith("/p/"):
                card = store.card(path[3:])
                if card:
                    cards, graph = cards_with_deps()
                    card = next((c for c in cards if c["slug"] == card["slug"]), card)
                    # The note itself is read in Kura (the card page links there).
                    reading = ""
                    if nogon:  # private
                        docs, q = reading_for(card)
                        reading = modern.reading_section(docs, q, nogon.search_url(q) if q else "")
                    self.send(200, V(ctx).detail(ctx, card, cards, store.events(card=card["slug"], limit=60),
                                                claims_now(cards).get(card["slug"]),
                                                (query.get("tagmsg") or [""])[0], (query.get("pending") or [""])[0],
                                                reading, graph.get(card["slug"]), writer.description(card),
                                                store.closeout(card["slug"]) if card["board"] == "archived" else None,
                                                known_areas()))
                else:
                    self.send(404, V(ctx).not_found(ctx, path))
            elif path == "/calendar":
                month = (query.get("month") or [""])[0]
                anchor = anchor_date(month + "-01" if len(month) == 7 else month)
                self.send(200, V(ctx).calendar(ctx, timeline.month(anchor), store.cards()))
            elif path in ("/roundup", "/roundup.md", "/api/roundup"):
                period = (query.get("period") or ["week"])[0]
                r = timeline.roundup(period, anchor_date((query.get("date") or [""])[0]))
                if path == "/roundup.md":
                    self.send(200, timeline.markdown(r), "text/plain")
                elif path == "/api/roundup":
                    self.send_json(200, {
                        "period": r["kind"], "start": r["start"].isoformat(), "end": r["end"].isoformat(),
                        "label": r["label"], "markdown": timeline.markdown(r),
                        "items": [i.as_dict() for i in timeline.items(r["start"], r["end"])]})
                else:
                    self.send(200, V(ctx).roundup(ctx, r, store.cards()))
            elif path == "/theme":
                # the no-JavaScript fallback; /settings is the real control (machiya.js sets the cookie)
                theme = (query.get("set") or ["system"])[0]
                theme = "system" if theme == "auto" or theme not in ("night", "day", "system") else theme
                # 302 back to the page the toggle was on, if it is on this site.
                self.send(302, "", "text/plain", headers=[
                    ("Location", local_target(self.headers.get("Referer"), keep_query=False) or "/"), ("Set-Cookie", "theme=%s; path=/; max-age=31536000" % theme)])
            elif path in SHARED_UI:
                name = path.rsplit("/", 1)[1]      # the shared UI, vendored with vaultkit (app/vaultkit/ui/)
                # shell.ui_url versions them (?v=<content hash>), so a versioned URL caches for good
                cache = "public, max-age=31536000, immutable" if query.get("v") else "max-age=300"
                with open(os.path.join(APP_DIR, "vaultkit", "ui", name), "rb") as f:
                    self.send(200, f.read(), "text/css" if name.endswith(".css") else "text/javascript",
                              headers=[("Cache-Control", cache)])
            elif path == "/settings":
                p = self.principal() if IDENTITY is not None or NOGONAUTH is not None else None
                if NOGONAUTH is not None:      # where the Shared settings are kept now: the account, or (fallback) not reachable
                    state = NOGONAUTH.prefs_state(self.hres())
                    # a Nogon sign-in (cookie or app id) can sign out here; a token or the tailnet fallback can't
                    session = bool(p) and p.via in ("nogon", "app")       # vaultkit 0.41: a cookie is via "nogon"
                else:
                    state = "room" if IDENTITY is not None else "standalone"
                    session = bool(p) and p.via == "session"
                self.send(200, V(ctx).settings(ctx, store.cards(), VERSION, "v" + vaultkit.__version__,
                                               footer_status()["text"], p.name if p else "", session, state))
            elif path in ("/static/board.css", "/static/board.js", "/static/outbox.js", "/static/Sortable.min.js",
                          "/static/mermaid.min.js"):
                name = path.rsplit("/", 1)[1]
                ctype = "text/css" if name.endswith(".css") else "text/javascript"
                # Versioned URLs (?v=<hash>, see modern.static_url) never change, so they cache for a year.
                cache = "public, max-age=31536000, immutable" if query.get("v") else "max-age=300"
                with open(os.path.join(STATIC, name), "rb") as f:
                    self.send(200, f.read(), ctype, headers=[("Cache-Control", cache)])
            elif path == "/api/cards":
                cards = store.cards()
                for key in ("board", "area", "machine", "topic"):
                    want = (query.get(key) or [None])[0]
                    if want:
                        field = {"machine": "machines", "topic": "topics"}.get(key, key)
                        cards = [c for c in cards if (want in c[field] if isinstance(c[field], list) else c[field] == want)]
                tag = (query.get("tag") or [None])[0]
                if tag:
                    cards = [c for c in cards if tag in c["tags"]]
                self.send_json(200, {"cards": cards, "imported": store.meta("imported"), "head": store.meta("head")})
            elif re.match(r"^/api/cards/[^/]+/kit$", path):
                card = store.card(path.split("/")[3])
                if card:
                    k = kits.build(card)
                    k["markdown"] = kits.markdown(k)
                    self.send_json(200, k)
                else:
                    self.send_json(404, {"error": "not found"})
            elif re.match(r"^/api/cards/[^/]+/events$", path):
                self.send_json(200, {"events": store.events(card=path.split("/")[3], limit=200)})
            elif path.startswith("/api/cards/"):
                card = store.card(path[len("/api/cards/"):])
                if card:
                    card = dict(card, claim=store.claims().get(card["slug"]), description=writer.description(card))
                self.send_json(200 if card else 404, card or {"error": "not found"})
            elif path == "/api/events":
                q = lambda k: (query.get(k) or [None])[0]
                try:
                    limit = min(max(int(q("limit") or 200), 1), 10000)
                except ValueError:
                    limit = 200
                self.send_json(200, {"events": store.events(since=q("since"), until=q("until"), limit=limit)})
            elif path == "/api/links":
                status = (query.get("status") or [""])[0]
                rows = store.links("status = ?", (status,)) if status else store.links()
                self.send_json(200, {"links": rows, "stats": links.stats()})
            elif path == "/api/rev":
                self.send_json(200, {"rev": store.meta("rev")})
            elif path == "/api/stream":
                self.stream()
            elif path == "/api/digest":
                # The board half of the stream: Niwa renders the stream and adds the garden half.
                try:
                    days = max(1, min(90, int((query.get("days") or ["30"])[0])))
                except ValueError:
                    days = 30
                start, end = digest.window(days)
                now, entries = digest.board_part(store, timeline, start, end, {})
                self.send(200, json.dumps({"start": start + datetime.timedelta(days=1), "end": end, "days": days,
                                           "now": now, "entries": entries, "head": store.meta("head")},
                                          indent=1, default=str, ensure_ascii=False), "application/json")
            elif path == "/api/changelog":      # behind the same gate as /api/health (a 404 without the file, a 304 on a match)
                status, body, hdrs = changelog.handle(CHANGELOG, self.headers)
                ctype = next((v for k, v in hdrs if k == "Content-Type"), "text/plain")
                self.send(status, body, ctype, [(k, v) for k, v in hdrs if k != "Content-Type"])
            elif path in ("/api/health", "/api/status") and not self.owner():
                # with an identity file, only the owner sees the details below: Nogon's internal address and raw git
                # and Nogon error texts (they can name hosts and paths). Others get what a probe needs.
                self.send_json(200, {"ok": True, "version": VERSION, "head": store.meta("head"),
                                     "cards": store.count(), "auth": AUTH,
                                     "vaultkit": "v" + vaultkit.__version__,
                                     "error": "sync failed" if writer.status().get("error") else None})
            elif path in ("/api/health", "/api/status"):      # /api/status: the probe path every room answers
                self.send_json(200, {"ok": True, "version": VERSION, "imported": store.meta("imported"), "head": store.meta("head"),
                                     "vaultkit": "v" + vaultkit.__version__, "cards": store.count(), "sync": writer.status(),
                                     "nogon": nogon.status() if nogon else "off",       # 0.30.0: no "hister" twin
                                     "livesync": {"status": livesync_status(), "problems": livesync_problems(),
                                                  "phone_conflicts": store.phone_conflicts},
                                     "auth": AUTH, "legacy_names": store.legacy})
            else:
                self.send(404, V(ctx).not_found(ctx, path))

    return Handler


LIVESYNC_STATUS = os.environ.get("KANBAN_LIVESYNC_STATUS", "")
_livesync = {"at": 0.0, "data": None}


def livesync_status():
    """The Obsidian LiveSync bridge's status.json (optional; KANBAN_LIVESYNC_STATUS, mounted read-only),
    re-read at most every 10 s; None when there's no bridge (or no file yet)."""
    if not LIVESYNC_STATUS:
        return None
    now = time.time()
    if now - _livesync["at"] > 10:
        _livesync["at"] = now
        try:
            with open(LIVESYNC_STATUS, encoding="utf-8") as f:
                _livesync["data"] = json.load(f)
        except (OSError, ValueError):
            _livesync["data"] = None
    return _livesync["data"]


def livesync_problems():
    s = livesync_status()
    if not s:
        return []
    out = []
    if s.get("daemon") != "running":
        out.append("livesync daemon %s" % (s.get("daemon") or "unknown"))
    if time.time() - (s.get("last_cycle_ts") or 0) > 300:
        out.append("livesync bridge stalled (last cycle %s)" % (s.get("last_cycle") or "never"))
    git_ts = s.get("git_ok_ts") or 0  # missing/0: an older bridge, or its first minute
    if s.get("daemon") == "running" and git_ts and time.time() - git_ts > 1800:
        out.append("LiveSync bridge can't sync with its git remote since %s: phone edits are piling up"
                   % (s.get("git_ok_at") or "?"))
    if s.get("held_deletes"):
        out.append("livesync holding %d phone deletes (release them in the bridge to apply)"
                   % len(s["held_deletes"]))
    if s.get("unresolved"):
        out.append("livesync: %d unresolved conflict%s (%s)" % (
            len(s["unresolved"]), "" if len(s["unresolved"]) == 1 else "s", ", ".join(s["unresolved"][:3])))
    return out


def footer_status():
    """The shell footer's line: the vault commit the board has and how long ago it was imported."""
    head, imported = store.meta("head")[:7], store.meta("imported")
    try:
        mins = int((datetime.datetime.now() - datetime.datetime.fromisoformat(imported)).total_seconds() // 60)
    except ValueError:
        return {"text": "not imported yet", "state": "stale"}
    ago = "just now" if mins < 1 else ("%d min ago" % mins if mins < 120 else "%d h ago" % (mins // 60))
    return {"text": "synced %s %s · %d cards" % (head, ago, store.count()),
            "state": "ok" if mins < 30 else "stale"}


def known_areas():
    """The vault's area/* names (every note's tags), sorted: the New-card form's choices."""
    return sorted(t[5:] for t in store.known_tags() if t.startswith("area/") and len(t) > 5)


def known_streams():
    """The vault's streams (cards' stream: field), sorted: the New Card dialog's suggestions."""
    return sorted({c["stream"] for c in store.cards() if c.get("stream")}, key=str.lower)


def board_alert():
    """One line for the board header when a note is broken, sync is stuck, the phone
    bridge needs a look, or phone conflict copies are waiting to be merged."""
    parts = ["%s: %s" % (rel, why) for rel, why in store.broken[:3]]
    if len(store.broken) > 3:
        parts.append("%d more" % (len(store.broken) - 3))
    if writer.error:
        parts.append("sync: " + writer.error)
    recent = [text for at, text in writer.dropped if time.time() - at < 86400]
    if recent:      # a board edit that a replay couldn't merge is no longer only a log line
        parts.append("a board edit was not kept after a conflict (%s)" % "; ".join(recent[-2:]))
    parts += livesync_problems()
    n = len(store.phone_conflicts)
    if n:
        parts.append("%d phone conflict cop%s to merge: %s" % (n, "y" if n == 1 else "ies", ", ".join(
            os.path.splitext(os.path.basename(r))[0] for r in store.phone_conflicts[:3]) + (", …" if n > 3 else "")))
    return "; ".join(parts)


def share_objects():
    """Borrow the Machiya vault mirror's objects (vaultkit.git.borrow: alternates + repack, idempotent) and set the
    sparse cone. Everything the board reads or writes is under the notes folder and .board/ (plus the root .gitattributes,
    which cone mode always includes); git log reads history, which is in the objects either way. A missing mirror
    is logged and the board carries on standalone."""
    if not REPO_REFERENCE and not REPO_SPARSE:
        return
    from vaultkit.git import Git, borrow
    t = time.time()
    try:
        if REPO_REFERENCE:
            had = borrow(REPO, REPO_REFERENCE, REPO_SPARSE)
            print("startup: objects %s %s (%.0fs)" % ("borrowed from" if had else "now borrowed from",
                                                      REPO_REFERENCE, time.time() - t), flush=True)
        else:
            git = Git(REPO)
            on = git.run("config", "--get", "--default", "false", "core.sparseCheckout").strip() == "true"
            if not on or sorted(git.run("sparse-checkout", "list").split()) != sorted(REPO_SPARSE):
                git.run("sparse-checkout", "set", "--cone", *REPO_SPARSE, timeout=1800)
        if REPO_SPARSE:
            print("startup: sparse checkout %s" % ", ".join(REPO_SPARSE), flush=True)
    except Exception as exc:  # the board works without the mirror; say so and go on
        print("startup: can't share objects with %s: %s" % (REPO_REFERENCE or "(none)", exc), flush=True)


def auth_banner():
    """Start-up lines about where the settings came from and who can get in (KANBAN_AUTH, KANBAN_BIND)."""
    where = "%s:%d" % (BIND, TAILNET_PORT)
    lines = ["startup: settings from %s" % ENV_FILE] if ENV_FILE else []
    if TRUSTED_PROXIES:
        lines.append("startup: identity headers only from %s" % ", ".join(str(n) for n in TRUSTED_PROXIES))
    if IDENTITY is not None:
        config, _ = IDENTITY.current()
        lines.append("startup: identity file %s (%d principal%s), KANBAN_AUTH=%s on %s; KANBAN_TAILNET_USERS is not "
                     "used" % (IDENTITY.path, len(config.principals), "" if len(config.principals) == 1 else "s",
                               AUTH, where))
        if AUTH == "open":
            lines.append("startup: WARNING: KANBAN_AUTH=open: a request without a token is the owner. Use it only on "
                         "localhost or a trusted LAN; it answers to IP addresses and %s"
                         % ", ".join(sorted(ALLOWED_HOSTS)))
        return lines
    if NOGONAUTH is not None:
        h = NOGONAUTH
        lines.append("startup: KANBAN_AUTH=nogon on %s: Nogon users %s sign in through %s; when sign-in is unavailable: %s"
                     % (where, ", ".join(sorted(h.users)), h.signin,
                        "the tailnet login in KANBAN_TAILNET_USERS (%d)" % len(h.fallback_users) if h.fallback == "tailscale"
                        else "nobody (503)"))
        return lines
    if AUTH == "open":
        return lines + ["startup: WARNING: KANBAN_AUTH=open: no identity check. Anyone who can reach %s can read and "
                        "change the board. Use it only on localhost or a trusted LAN." % where,
                        "startup: KANBAN_AUTH=open answers to IP addresses and %s (KANBAN_ALLOWED_HOSTS adds names)"
                        % ", ".join(sorted(ALLOWED_HOSTS))]
    lines.append("startup: KANBAN_AUTH=tailscale on %s: only Tailscale-User-Login in KANBAN_TAILNET_USERS (%d user%s)"
                 % (where, len(TAILNET_USERS), "" if len(TAILNET_USERS) == 1 else "s"))
    if not TAILNET_USERS:
        lines.append("startup: WARNING: KANBAN_TAILNET_USERS is empty, so every request is refused")
    return lines


def serve(port, listener):
    presence.start()                                # the workshop bus's presence, when KANBAN_BUS_URL is set
    ThreadingHTTPServer((BIND, port), make_handler(listener)).serve_forever()


if __name__ == "__main__":
    if "rebuild" in sys.argv[1:]:
        print("rebuilt: %d cards" % store.rebuild())
        sys.exit(0)
    for line in auth_banner():
        print(line, flush=True)
    writer.plain_links()
    share_objects()
    print("startup: %d cards indexed" % store.rebuild(), flush=True)
    threading.Thread(target=writer.worker, daemon=True).start()
    threading.Thread(target=links.worker, daemon=True).start()
    threading.Thread(target=kits.warm, daemon=True).start()
    threading.Thread(target=garden.index, daemon=True).start()      # the first page needn't wait for the vault index
    serve(TAILNET_PORT, "tailnet")
