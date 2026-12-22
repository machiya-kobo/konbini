"""Nogon sign-in (KANBAN_AUTH=nogon): the maintainer's power (new area/* lanes, confirming a new tag) and the label "web" are a
signed-in browser's (or the tailnet login's while sign-in is down), decided by the credential vaultkit resolved and never by
Origin, Host or X-Agent. A room token and an app keep the rest: cards, moves, notes, claims, new_topics. Every new event says
how its caller was let in (`via`), and events without it are still read. Real vaultkit, a fake sign-in helper."""
import http.client, http.server, json, os, socket, subprocess, sys, tempfile, textwrap, threading, time
from urllib.parse import urlencode

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
BOARD = "https://board.example.test"
ROOM, TOKEN, SID, OLD = "mhr_" + "R" * 43, "mht_" + "T" * 43, "mhs_" + "A" * 43, "mhs_" + "B" * 43
KINDS = {ROOM: "room", TOKEN: "token", SID: "app", OLD: "browser"}        # what the helper says each one is


class Helper(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        cred = self.headers.get("X-Machiya-Session")
        ok = self.path == "/healthz" or cred in KINDS
        body = json.dumps({"username": "owner", "user_id": 1, "room": BOARD, "kind": KINDS.get(cred, "")} if ok else {}).encode()
        self.send_response(200 if ok else 401); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


helper = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Helper)
threading.Thread(target=helper.serve_forever, daemon=True).start()
SERVER = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    app.serve(int(sys.argv[2]), "tailnet")
""")
procs = []


def start(**extra):
    d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); os.makedirs(d + "/.board/events")
    open(d + "/Projects/Kura.md", "w").write("---\ntitle: Kura\ntags:\n  - type/project\n  - area/projects\nproject: kura\nstatus: wip\n---\n# Kura\n")
    open(d + "/.board/events/2026-01.jsonl", "w").write('{"ts": "2026-01-01T00:00:00Z", "card": "kura", "type": "comment", "actor": "o", "agent": "web", "body": "before via"}\n')
    subprocess.run(["git", "-C", d, "init", "-q"], check=True)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    open(d + "/server.py", "w").write(SERVER)
    env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB=d + "/.db/k.db", KANBAN_TAILNET_PORT=str(port), KANBAN_BIND="127.0.0.1", PYTHONDONTWRITEBYTECODE="1",
               KANBAN_AUTH="nogon", KANBAN_AUTH_URL="http://127.0.0.1:%d" % helper.server_address[1], KANBAN_AUTH_SIGNIN_URL="https://login.example.test/signin",
               KANBAN_NOGON_USERS="owner", KANBAN_BOARD_URL=BOARD, KANBAN_TAILNET_USERS="owner@example.com")
    env.update(extra)
    procs.append(subprocess.Popen([sys.executable, d + "/server.py", APP, str(port)], env=env, stdout=subprocess.DEVNULL, stderr=open(d + "/server.log", "w")))
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=1).close(); return port, d
        except OSError: time.sleep(0.05)
    raise SystemExit("board did not start: " + open(d + "/server.log").read()[-500:])


def call(port, method, path, cred, body=None, form=False, **headers):
    h = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json", **cred}
    h.update({k.replace("_", "-"): v for k, v in headers.items()})
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, body=None if body is None else (urlencode(body) if form else json.dumps(body)), headers=h)
    r = c.getresponse(); raw = r.read(); c.close()
    return r.status, (json.loads(raw) if (r.getheader("Content-Type") or "").startswith("application/json") else raw)


def last(port, cred, slug="kura"):
    return call(port, "GET", "/api/cards/%s/events" % slug, cred)[1]["events"][0]


BROWSER, ROBOT, SHIORI = {"Cookie": "__Host-machiya_sso_konbini=" + ROOM}, {"Authorization": "Bearer " + TOKEN}, {"Authorization": "Bearer " + SID}
PAGE = {"Origin": BOARD, "Host": "board.example.test"}
try:
    port, d = start()
    note = lambda cred, **h: call(port, "POST", "/api/cards/kura/events", cred, {"body": "x"}, **h)
    lane = lambda cred, name, **h: call(port, "PATCH", "/api/cards/kura", cred, {"tags_add": ["area/" + name], "confirm_new_tags": True}, **h)
    # a browser: "web", and a new lane
    status, ev = note(BROWSER, **PAGE)
    assert status == 201 and (ev["agent"], ev["via"], ev["actor"]) == ("web", "nogon", "owner@example.com"), ev
    assert lane(BROWSER, "crafts", **PAGE)[0] == 200 and last(port, BROWSER)["via"] == "nogon"
    assert call(port, "PATCH", "/api/cards/kura", BROWSER, {"tags_add": ["topic/ink"], "confirm_new_tags": True}, **PAGE)[0] == 200
    # a token or an app with a browser's headers is still a token or an app
    for cred, name in ((ROBOT, "token"), (SHIORI, "app")):
        for headers in (PAGE, dict(PAGE, X_Agent="web"), {"X_Agent": "web"}, {"X_Agent": " WEB "}, {"X_Agent": "\uff57eb".encode()}, {"X_Agent": "we\u200bb".encode()},
                        {"X_Agent": "api"}, dict(PAGE, Tailscale_User_Login="owner@example.com")):
            status, ev = note(cred, **headers)
            assert status == 201 and (ev["agent"], ev["via"], ev["actor"]) == (name, name, "owner@example.com"), (headers, ev)
            status, out = lane(cred, "evil", **headers)
            assert status == 403, (name, headers, status, out)
        assert call(port, "PATCH", "/api/cards/kura", cred, {"tags_add": ["topic/evil"], "confirm_new_tags": True}, **PAGE)[0] == 403
        # the board's forms, the same
        assert call(port, "POST", "/new", cred, {"title": "Formed", "area": "evil", "confirm_new_tags": "1"}, form=True, **PAGE)[0] == 403
        assert call(port, "POST", "/p/kura/tags", cred, {"add": "area/evil", "confirm": "1"}, form=True, **PAGE)[0] == 403
        assert call(port, "POST", "/move", cred, {"slug": "kura", "board": "ready"}, form=True, **PAGE)[0] == 302
        ev = last(port, cred); assert (ev["type"], ev["agent"], ev["via"]) == ("move", name, name), ev
        assert call(port, "POST", "/move", cred, {"slug": "kura", "board": "wip"}, form=True, **PAGE)[0] == 302
    assert "evil" not in open(d + "/Projects/Kura.md").read()
    # and keeps everything else: its label, cards, moves, notes, claims, an order, new_topics; no label and no Origin is refused as before
    for cred, via in ((ROBOT, "token"), (SHIORI, "app")):
        slug = "made-by-" + via
        status, card = call(port, "POST", "/api/cards", cred, {"title": "Made by " + via, "area": "projects", "topics": ["new" + via], "new_topics": ["new" + via]}, X_Agent="mcp:bot@vm")
        assert status == 201 and card["slug"] == slug and "topic/new" + via in card["tags"], (status, card)
        evs = call(port, "GET", "/api/cards/%s/events" % slug, cred)[1]["events"]
        assert {(e["type"], e["agent"], e["via"]) for e in evs} == {("create", "mcp:bot@vm", via), ("topic_created", "mcp:bot@vm", via)}, evs
        assert "created_by: owner@example.com (mcp:bot@vm)" in open(d + "/Projects/%s.md" % card["title"]).read().replace('"', "")
        assert call(port, "PATCH", "/api/cards/" + slug, cred, {"board": "wip", "next": "go"}, X_Agent="pm@vm")[0] == 200
        assert (last(port, cred, slug)["agent"], last(port, cred, slug)["via"]) == ("pm@vm", via)
        assert call(port, "POST", "/api/cards/%s/claim" % slug, cred, {}, X_Agent="pm@vm")[1]["claimed_by"] == "pm@vm"
        assert call(port, "POST", "/api/order", cred, {"slugs": [slug, "kura"], "board": "wip"}, X_Agent="pm@vm")[0] == 200
        status, out = call(port, "PATCH", "/api/cards/" + slug, cred, {"tags_add": ["topic/unknown"]}, X_Agent="pm@vm")
        assert status == 409 and out["code"] == "unknown_tag" and "new_topics" in out["error"], (status, out)
        assert call(port, "PATCH", "/api/cards/" + slug, cred, {"tags_add": ["area/unknown"]}, X_Agent="pm@vm")[0] == 403
        assert note(cred)[0] == 403
        # the note says who made it: never "web" for a token or an app, named that or not named at all
        for n, headers in enumerate((PAGE, dict(PAGE, X_Agent="web"), {"X_Agent": "WEB"})):
            title = "Unnamed %s %d" % (via, n)
            status, card = call(port, "POST", "/api/cards", cred, {"title": title, "area": "projects"}, **headers)
            assert status == 201, (status, card)
            made_by = [l for l in open(d + "/Projects/%s.md" % title).read().replace('"', "").splitlines() if l.startswith("created_by:")]
            assert made_by == ["created_by: owner@example.com (%s)" % via], made_by
    # an app's id in the old shared cookie is still the app's; a browser's id there is a browser's
    APPCOOKIE, OLDCOOKIE = {"Cookie": "machiya_sso=" + SID}, {"Cookie": "machiya_sso=" + OLD}
    status, out = lane(APPCOOKIE, "evil", **PAGE); assert status == 403, (status, out)
    status, ev = note(APPCOOKIE, **PAGE); assert status == 201 and (ev["agent"], ev["via"]) == ("app", "app"), ev
    status, ev = note(OLDCOOKIE, **PAGE); assert status == 201 and (ev["agent"], ev["via"]) == ("web", "nogon"), ev
    # and a cookie is a cookie, whoever's: another site's page can't write with it
    for cred in (BROWSER, APPCOOKIE, OLDCOOKIE):
        assert note(cred, Origin="https://evil.example.test", X_Agent="pm@vm")[0] == 403
        assert call(port, "POST", "/move", cred, {"slug": "kura", "board": "done"}, form=True, Origin="https://evil.example.test")[0] == 403
        assert call(port, "PUT", "/api/prefs", cred, {"prefs": {"theme": "night"}}, Origin="https://evil.example.test")[0] == 403
        assert call(port, "POST", "/signout", cred, {}, form=True, Origin="https://evil.example.test")[0] == 403
    assert "evil" not in open(d + "/Projects/Kura.md").read()
    # events from before `via` are read, and the roundup names neither a token nor an app without a label
    evs = call(port, "GET", "/api/cards/kura/events", BROWSER)[1]["events"]
    assert "via" not in evs[-1] and evs[-1]["body"] == "before via" and all(e.get("via") for e in evs[:-1]), evs[-2:]
    md = call(port, "GET", "/api/roundup?period=day", BROWSER)[1]["markdown"]
    assert "Kura" in md and "(token)" not in md and "(app)" not in md, md
    assert b"&middot; token &middot;" in call(port, "GET", "/p/kura", BROWSER)[1]                 # the card's history says so

    # sign-in down: the tailnet login stands in for the browser
    s = socket.create_server(("127.0.0.1", 0)); down = s.getsockname()[1]; s.close()
    port, d = start(KANBAN_AUTH_URL="http://127.0.0.1:%d" % down)
    TAIL = {"Tailscale-User-Login": "owner@example.com"}
    assert lane(TAIL, "crafts", **PAGE)[0] == 200
    ev = last(port, TAIL); assert (ev["agent"], ev["via"]) == ("web", "fallback"), ev
    assert lane(TAIL, "more", X_Agent="bot")[0] == 403
    # but not for a token, an app or an id in the old cookie: nobody can check them now, so they're refused, not the owner
    for cred in (ROBOT, SHIORI, APPCOOKIE):
        for headers in (PAGE, {"X_Agent": "pm@vm"}):
            status, out = lane(dict(cred, **TAIL), "evil", **headers); assert status == 503, (cred, headers, status, out)
        assert call(port, "GET", "/api/cards", dict(cred, **TAIL))[0] == 503
    assert lane(dict(BROWSER, **TAIL), "again", **PAGE)[0] == 200                      # this board's own cookie is a browser's
    assert "evil" not in open(d + "/Projects/Kura.md").read()
finally:
    for p in procs: p.kill()
print("nogon power tests: all passed")
