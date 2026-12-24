"""Text a person or an agent typed is never cut or lost (0.34.4). What is longer than the board keeps is refused with one
sentence that has both numbers, for a new card, an edit, a comment and a won't-do reason; a refusal saves nothing by halves;
a retry of something already saved still gets its answer; /share, which nobody can correct from a phone's share sheet, takes
everything and keeps all of it in the description; and a form that is refused comes back with what was typed, so a browser
without JavaScript loses nothing. Over HTTP, against a throwaway vault."""
import html, json, os, re, shutil, socket, subprocess, sys, tempfile, textwrap, time, urllib.error, urllib.request
from urllib.parse import urlencode

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
SERVER = textwrap.dedent('''
    import sys
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    update = app.writer.update
    def broken(slug, fields, *a, **k):
        if fields.get("next") == "break the board":
            raise RuntimeError("a fault in the board")
        return update(slug, fields, *a, **k)
    app.writer.update = broken
    app.serve(int(sys.argv[2]), "tailnet")
''')
NOTE = "---\ntitle: %s\ncreated: 2026-09-01\ntags:\n  - type/project\n  - area/projects\n  - area/garden\nstatus: ready\nnext: water it\n---\n# %s\n\n## Log\n"

work = tempfile.mkdtemp(prefix="konbini-refusals-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
os.makedirs(work + "/vault/Projects")
for name in ("Fern", "Moss", "Ivy"):
    open(work + "/vault/Projects/%s.md" % name, "w").write(NOTE % (name, name))
subprocess.run(["git", "-C", work + "/vault", "init", "-q"], check=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith(("KANBAN_", "MACHIYA_"))}
env.update(KANBAN_REPO=work + "/vault", KANBAN_DB=work + "/k.db", KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1", TZ="UTC",
           KANBAN_TAILNET_PORT=str(port), PYTHONDONTWRITEBYTECODE="1")
open(work + "/server.py", "w").write(SERVER)
server = subprocess.Popen([sys.executable, work + "/server.py", APP, str(port)], env=env, stdout=subprocess.DEVNULL,
                          stderr=open(work + "/server.log", "w"))
BASE = "http://127.0.0.1:%d" % port


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, body=None, ctype="application/json"):
    req = urllib.request.Request(BASE + path, data=body, method=method, headers={"Origin": BASE, "Content-Type": ctype})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=10) as r:
            return r.status, r.headers.get("Location") or "", r.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get("Location") or "", err.read().decode()


def api(method, path, body=None):
    st, _, out = call(method, path, None if body is None else json.dumps(body).encode())
    return st, json.loads(out)


def post(path, fields):
    return call("POST", path, urlencode(fields).encode(), "application/x-www-form-urlencoded")


card = lambda slug: api("GET", "/api/cards/" + slug)[1]
def events(slug):
    out = api("GET", "/api/cards/%s/events" % slug)[1]
    return out if isinstance(out, list) else out["events"]
comments = lambda slug: [e.get("body") for e in events(slug) if e["type"] == "comment"]
count = lambda: len(api("GET", "/api/cards")[1]["cards"])
said = lambda key, n, keeps: "%s is too long: %d characters, the board keeps %d" % (key, n, keeps)
WHY = re.compile(r'<main class="msg">[\s\S]*?<p>([\s\S]*?)</p>')            # as board.js and outbox.js read it
why = lambda page: html.unescape(WHY.search(page).group(1)) if WHY.search(page) else ""
def typed(page):
    """What the fields of the refusal page's own form hold: {name: value} (the header's New Card dialog is not in <main>)."""
    page = page[page.index("<main"):page.index("</main>")] if "<main" in page else ""
    out = {}
    for tag in re.findall(r"<input [^>]*>", page):
        name, value = re.search(r' name="([^"]*)"', tag), re.search(r' value="([^"]*)"', tag)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    for name, value in re.findall(r'<textarea name="([^"]*)"[^>]*>([\s\S]*?)</textarea>', page):
        out[name] = html.unescape(value).replace("\r\n", "\n")           # as a browser reads the page
    for name, options in re.findall(r'<select name="([^"]*)"[^>]*>([\s\S]*?)</select>', page):
        on = re.search(r'<option value="([^"]*)" selected', options)
        out[name] = html.unescape(on.group(1)) if on else ""
    return out


failed = []
def check(what, ok, got=""):
    if not ok:
        failed.append(what)
        print("FAIL %s: %s" % (what, str(got)[:300]))


try:
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.05)

    # -- 1. a new card ---------------------------------------------------------------------------------------------------
    new = {"title": "Bird bath", "area": "garden"}
    for key, keeps in (("title", 120), ("summary", 500), ("stream", 120), ("project", 120)):
        before = count()
        st, out = api("POST", "/api/cards", dict(new, **{key: "w" * (keeps + 7)}))
        check("new card, long " + key, st == 422 and out.get("error") == said(key, keeps + 7, keeps), (st, out))
        check("new card, long %s, nothing made" % key, count() == before)
    st, out = api("POST", "/api/cards", dict(new, description="w" * 20003))
    check("new card, long description", st == 422 and out.get("error") == said("description", 20003, 20000), (st, out))
    st, out = api("POST", "/api/cards", dict(new, title="b" * 120, summary="c" * 500, stream="d" * 120))
    check("exactly what the board keeps is taken", st == 201 and (len(out["title"]), len(out["summary"]), len(out["stream"])) == (120, 500, 120), (st, out))
    # a retry of a new card that was made is answered with that card, whatever its text is now
    cid = "c0ffee00-0000-4000-8000-000000000011"
    st, made = api("POST", "/api/cards", dict(new, title="Rain barrel", client_id=cid))
    st2, again = api("POST", "/api/cards", dict(new, title="Rain barrel " + "x" * 200, client_id=cid))
    check("a retry of a new card", (st, st2) == (201, 201) and made["slug"] == again.get("slug"), (st, st2, again))

    # -- 2. comments -----------------------------------------------------------------------------------------------------
    st, out = api("POST", "/api/cards/fern/events", {"type": "comment", "body": "k" * 2001})
    check("a long comment", st == 422 and out.get("error") == said("comment", 2001, 2000), (st, out))
    check("a long comment, nothing written", comments("fern") == [], len(comments("fern")))
    st, out = api("POST", "/api/cards/fern/events", {"type": "comment", "body": "k" * 2000})
    check("a comment of 2000", st == 201 and out["body"] == "k" * 2000, st)
    st, out = api("POST", "/api/cards/fern/events", {"type": "a type nobody would ever use", "body": "x"})
    check("a long event type", st == 422 and out.get("error") == said("type", 28, 20), (st, out))
    for path, body in (("/api/cards/fern/events", None), ("/p/fern", "form")):      # saved, the answer lost, sent again
        cid = "c0ffee00-0000-4000-8000-0000000000%d" % (21 if body else 22)
        send = (lambda text: post(path, {"comment": text, "client_id": cid})[0]) if body else \
            (lambda text: api("POST", path, {"body": text, "client_id": cid})[0])
        want = 302 if body else 201
        got = (send("once " + path), send("once " + path), send("once " + path + "z" * 2100))      # an older board had cut this one
        check("a retry of a comment, " + path, got == (want, want, want) and comments("fern").count("once " + path) == 1, got)
    # the card form saves the fields and the comment, or neither
    st, _, page = post("/p/moss", {"next": "trim it", "o_next": "water it", "comment": "m" * 2400})
    check("the form's long comment", st == 422 and why(page) == said("comment", 2400, 2000), (st, why(page)))
    check("and nothing saved by halves", card("moss")["next"] == "water it" and comments("moss") == [], (card("moss")["next"], len(comments("moss"))))

    # -- 3. a won't-do reason --------------------------------------------------------------------------------------------
    st, out = api("PATCH", "/api/cards/ivy", {"board": "archived", "outcome": "wontdo", "reason": "r" * 301})
    check("a long reason", st == 422 and out.get("error") == said("reason", 301, 300) and card("ivy")["board"] == "ready", (st, out.get("error")))
    st, _, page = post("/p/ivy", {"board": "archived", "o_board": "ready", "outcome": "wontdo", "reason": "r" * 333})
    check("a long reason in the form", st == 422 and why(page) == said("reason", 333, 300) and card("ivy")["board"] == "ready", (st, why(page)))
    check("the reason comes back", typed(page).get("reason") == "r" * 333 and typed(page).get("outcome") == "wontdo"
          and typed(page).get("board") == "archived", typed(page))

    # -- 4. a share ------------------------------------------------------------------------------------------------------
    title, text, url = "A long headline about ponds " * 12, "Read this. " * 90, "https://example.org/" + "p" * 200
    st, where, page = post("/share", {"title": title, "text": text, "url": url, "area": "garden"})
    check("a long share is taken", st == 302, (st, why(page)))
    if st == 302:
        got = card(where.split("/")[-1])
        check("the whole title, text and address are in the description",
              all(x.strip() in got["description"] for x in (title, text, url)), got["description"][:200])
        check("the shortened title and summary say so", len(got["title"]) <= 120 and got["title"].endswith("…")
              and len(got["summary"]) <= 300 and got["summary"].endswith("…"), (got["title"], got["summary"][-20:]))
    st, where, _ = post("/share", {"title": "A short one", "url": "https://example.org/x", "area": "garden"})
    check("a short title isn't said twice", st == 302 and card("a-short-one")["description"] == "https://example.org/x", (st, where))
    sent = "# What we planted\n\n```\nbeans\n# not a heading\n"
    st, where, page = post("/share", {"title": "Shared Markdown", "text": sent, "url": "https://example.org/y", "area": "garden"})
    check("a share with a heading and an open code fence is taken", st == 302, (st, why(page)))
    if st == 302:
        got = card("shared-markdown")["description"]
        check("and is all there", all(x in got for x in ("# What we planted", "beans", "\n# not a heading", "https://example.org/y")), got)
    st, where, page = post("/share", {"title": "A whole chapter", "text": "word " * 6000, "area": "garden"})
    check("a share longer than a description may be typed", st == 302 and len(card("a-whole-chapter")["description"]) == 29999, (st, why(page)))
    st, where, page = post("/share", {"text": "just some words, no title " * 20, "area": "garden"})
    check("a share without a title", st == 302 and card(where.split("/")[-1])["description"] == ("just some words, no title " * 20).strip(), (st, why(page)))
    # sent again after a lost answer (the outbox): the card it made
    cid = {"client_id": "c0ffee00-0000-4000-8000-000000000031"}
    first, again = post("/share", dict(title="Sent twice", **cid)), post("/share", dict(title="Sent twice", **cid))
    check("a retry of a share", first[0] == again[0] == 302 and first[1] == again[1], (first[:2], again[:2]))

    # -- 5. a refused form comes back with what was typed ----------------------------------------------------------------
    mine = {"title": "Moss <b>", "summary": "s" * 501, "description": "First\r\nsecond \"line\"", "next": "trim it", "priority": "2",
            "due": "2026-12-31", "blocked_by": "rain", "goal": "green", "stream": "Yard", "area": "garden", "comment": "a remark"}
    st, _, page = post("/p/moss", dict(mine, o_title="Moss", o_next="water it", o_summary=""))
    got = typed(page)
    check("the card form, refused", st == 422 and why(page) == said("summary", 501, 500), (st, why(page)))
    check("the card form keeps every field", all(got.get(k) == v.replace("\r\n", "\n") for k, v in mine.items()), {k: got.get(k) for k in mine})
    check("and can be sent again", got.get("o_next") == "water it" and 'action="/p/moss"' in page, got.get("o_next"))
    st, _, page = post("/p/moss", dict(got, summary="shorter"))
    now = card("moss")
    check("which saves it", st == 302 and (now["title"], now["summary"], now["next"], now["due"]) == ("Moss <b>", "shorter", "trim it", "2026-12-31")
          and comments("moss") == ["a remark"], (st, why(page), now["title"], now["next"]))
    # closed by somebody else meanwhile: the reason typed is there to copy (the form would have nothing left to close)
    post("/p/ivy", {"board": "archived", "o_board": "ready"})
    st, _, page = post("/p/ivy", {"board": "archived", "o_board": "ready", "outcome": "wontdo", "reason": "too shady here"})
    check("a reason for a card closed meanwhile", st == 409 and "too shady here" in page and 'name="outcome"' not in page, (st, why(page)))
    post("/move", {"slug": "ivy", "board": "ready"})
    # changed meanwhile: the reason, yours still in the field, what you didn't touch as the board has it now
    api("PATCH", "/api/cards/fern", {"next": "their step", "summary": "their summary"})
    st, _, page = post("/p/fern", {"next": "my step", "o_next": "water it", "summary": "", "o_summary": "", "comment": "why I did"})
    got = typed(page)
    check("a conflict", st == 409 and "next changed since you opened this page" in why(page) and "their step" in why(page), (st, why(page)))
    check("a conflict keeps yours", (got.get("next"), got.get("comment"), got.get("summary")) == ("my step", "why I did", "their summary"), got)
    st, _, page = post("/p/fern", got)
    check("and saving again takes yours, and only yours", st == 302 and (card("fern")["next"], card("fern")["summary"]) == ("my step", "their summary"), (st, why(page)))
    # a fault in the board
    st, _, page = post("/p/ivy", {"next": "break the board", "o_next": "water it", "comment": "still here"})
    check("a fault", st == 500 and why(page) != "" and typed(page).get("comment") == "still here" and typed(page).get("next") == "break the board", (st, page[:200]))
    # a card that is gone, and a new card, a share, a tag and a repo that can't be saved
    st, _, page = post("/p/no-such-card", {"next": "a step for <nobody>", "comment": "and a remark"})
    check("a card that is gone", st == 404 and "a step for &lt;nobody&gt;" in page and "and a remark" in page, (st, why(page)))
    mine = {"title": "Fern", "area": "garden", "summary": "another fern", "stream": "Yard", "priority": "1", "description": "One\r\ntwo"}
    st, _, page = post("/new", mine)
    check("a new card that exists", st == 409 and all(typed(page).get(k) == v.replace("\r\n", "\n") for k, v in mine.items()) and 'action="/new"' in page, (st, typed(page)))
    mine = {"title": "Fern", "text": "seen on a walk", "url": "https://example.org/fern", "area": "garden"}
    st, _, page = post("/share", mine)
    check("a share that exists", st == 409 and all(typed(page).get(k) == v for k, v in mine.items()), (st, typed(page)))
    st, _, page = post("/p/fern/tags", {"add": "topic/!!"})
    check("a tag that can't be", st == 422 and typed(page).get("add") == "topic/!!", (st, typed(page)))
    st, _, page = post("/p/fern/repos", {"add": "not a/repo/name!"})
    check("a repo that can't be", st == 422 and "not a/repo/name!" in typed(page).get("add", ""), (st, typed(page)))
    # no field cuts a paste without a word: the board's answer says it
    pages = "".join(call("GET", p)[2] for p in ("/", "/p/fern", "/p/ivy", "/share"))
    check("no maxlength", "maxlength" not in pages, re.findall(r"<input[^>]*maxlength[^>]*>", pages)[:3])
    assert not failed, "%d checks failed" % len(failed)
    print("refusal tests: all passed")
finally:
    server.kill()
    server.wait()
    shutil.rmtree(work, ignore_errors=True)
