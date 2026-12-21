"""Link checker defaults: no Wayback unless asked, Nogon is read-only unless KANBAN_NOGON_SAVE, and the kit's related
notes come out in a fixed order (they were built from sets, so the order and the cut changed per process)."""
import json, os, socket, subprocess, sys, tempfile, textwrap
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import links

# KANBAN_ARCHIVE: none by default; only the exact `wayback` turns the lookup on; anything else is none with a warning
for v in (None, "", " none ", "none"):
    assert links.archive_mode(v) == ("none", ""), v
assert links.archive_mode("wayback") == links.archive_mode(" wayback ") == ("wayback", "")
for v in ("WayBack", "archive.org", "1"):
    mode, warn = links.archive_mode(v)
    assert mode == "none" and "stay off" in warn and repr(v) in warn, (v, mode, warn)

# Nogon: the lookup always, the save only with nogon_save
class Backend:
    def __init__(self, held=None): self.held, self.saved = held, []
    def lookup(self, url): return self.held
    def save(self, url): self.saved.append(url); return ("http://hister/p", "2026-09-30")
class Store:
    def __init__(self): self.fields = {}
    def link_set(self, url, **f): self.fields.update(f)
rec = {"url": "https://example.org/a", "status": "live"}
for flag, calls in ((False, []), (True, ["https://example.org/a"])):
    b, st = Backend(), Store()
    out = links.Links(st, None, nogon=b, nogon_save=flag).private_copy(rec)
    assert b.saved == calls and (out is not None) == flag, (flag, b.saved, out)
b, st = Backend(("http://hister/copy", "2026-09-01")), Store()          # a copy Nogon already holds is shown either way
assert links.Links(st, None, nogon=b).private_copy(rec) == "http://hister/copy" and b.saved == [] and st.fields["private_backend"] == "hister"    # the stored value stays
assert links.Links(Store(), None).nogon_save is False
# a non-ASCII URL (a "…" a note cut a link short with, an international host) is percent-encoded / IDNA'd once, before
# any request: urllib can't send it ("'ascii' codec can't encode"), so the link never got checked
cut = "https://abc.plex.direct:32400/library/a…b?name=caf\u00e9&x=%E2%80%A6#fr\u00e4g"
assert links.ascii_url(cut) == "https://abc.plex.direct:32400/library/a%E2%80%A6b?name=caf%C3%A9&x=%E2%80%A6#fr%C3%A4g", links.ascii_url(cut)
assert links.ascii_url("https://b\u00fccher.example/p\u00e4th") == "https://xn--bcher-kva.example/p%C3%A4th"
assert links.ascii_url("https://us\u00e9r:pw@b\u00fccher.example:8443/a") == "https://us\u00e9r:pw@xn--bcher-kva.example:8443/a"
plain = "https://example.org/a%20b?q=1&r=(2)~#x"
assert links.ascii_url(plain) is plain
assert links.ascii_url("https://example.org/\u2026") == "https://example.org/%E2%80%A6"
seen = []
class Resp:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False
class Opener:
    def open(self, req, timeout=None):
        seen.append(req.full_url)
        req.full_url.encode("ascii")
        return Resp()
saved = links.OPENER
links.OPENER = Opener()
try:
    for u in (cut, "https://b\u00fccher.example/\u2026"):
        assert links.Links(None, None).probe(u) == 200
    assert seen == [links.ascii_url(cut), "https://xn--bcher-kva.example/%E2%80%A6"], seen
finally:
    links.OPENER = saved
urls = []
class WbResp(Resp):
    headers = {"Content-Location": "/web/20260101000000/x"}
    def geturl(self): return ""
orig = links.urllib.request.urlopen
links.urllib.request.urlopen = lambda req, timeout=None: (urls.append(req.full_url), WbResp())[1]
try:
    assert links.WaybackBackend().save("https://b\u00fccher.example/\u2026")[0].endswith("/web/20260101000000/x")
finally:
    links.urllib.request.urlopen = orig
assert urls == ["https://web.archive.org/save/https://xn--bcher-kva.example/%E2%80%A6"], urls
# a link that carries a sign-in never reaches an outside archive, by lookup or by save, and doesn't use up a run's batch
secret = ["https://u:p@example.org/a", "https://u@example.org/a"] + ["https://example.org/a?x=1&%s=v" % k for k in (
    "token", "access_token", "accessToken", "X-Amz-Signature", "X-Amz-Credential", "sig", "key", "api_key", "apikey", "API-Key",
    "client_secret", "password", "passwd", "pwd", "auth", "auth%5Ftoken", "to%6Ben", "data[token]")] + [
    "https://example.org/a?token=v", "https://example.org/a?x=1;sig=v", "https://example.org/a#access_token=v", "https://example.org/a;jsessionid=1?token=v",
    "https://example.org/go?to=https%3A%2F%2Fother.example%2F%3Ftoken%3Dv", "https://example.org/go?to=https%3A%2F%2Fu%3Ap%40other.example%2F"]
plain = ["https://example.org/a", "https://example.org/@me/post", "https://example.org/a?q=token", "https://example.org/a?keyword=x&author=y&design=z&monkey=1",
         "https://example.org/token/key", "https://example.org/a?to=me@example.org", "https://example.org/a?id=3#part"]
assert [u for u in secret if not links.carries_secret(u)] == [] and [u for u in plain if links.carries_secret(u)] == []
class LinkStore(Store):
    def links(self, where="", args=(), limit=100000):
        return [{"url": u, "status": "live"} for u in secret + plain][:limit] if where.startswith("archive_url") else []
sent = []
def urlopen(req, timeout=None):
    sent.append(req.full_url)
    if "/available?" in req.full_url: raise OSError("no")
    return WbResp()
links.urllib.request.urlopen, sleep, links.time.sleep = urlopen, links.time.sleep, lambda s: None
try:
    for u in secret: assert links.WaybackBackend().lookup(u) is None and links.WaybackBackend().save(u) is None, u
    assert sent == [], sent
    lk = links.Links(LinkStore(), None, backends=[links.WaybackBackend()]); lk.collect = lambda: 0; lk.run_once()
finally:
    links.urllib.request.urlopen, links.time.sleep = orig, sleep
assert len(sent) == len(plain) and all("v" not in u.split("=")[-1:] for u in sent), sent       # each plain link was looked up, no other
# a dead non-ASCII link is dead, not an exception: the answer for it counts like any other
assert links.Links(None, None).probe("https://example.invalid/\u2026") is None

# KANBAN_NOGON_SAVE parsing: off unless 1, on or true
assert [links.setting_on(v) for v in (None, "", "0", "off", "no", "yes", "1", "on", "true", " TRUE ")] == [False] * 6 + [True] * 4
assert 'links_mod.setting_on(nogon_setting("KANBAN_NOGON_SAVE"))' in open(os.path.join(APP, "app.py")).read()

# commit subjects left out of the calendar and kits: built in `board: ` and merges, plus comma-separated prefixes from the settings
import store
os.environ.pop("KANBAN_SKIP_COMMITS", None); os.environ.pop("KANBAN_CALENDAR_SKIP_COMMITS", None)
f = store.commit_filter("KANBAN_SKIP_COMMITS", "KANBAN_CALENDAR_SKIP_COMMITS")
assert f.match("board: 1 change") and f.match("Merge branch x") and not f.match("nightly backup") and not f.match("wip(a): b")
os.environ["KANBAN_SKIP_COMMITS"] = "Nightly Backup, chore "
os.environ["KANBAN_CALENDAR_SKIP_COMMITS"] = "wip(,docs("
f = store.commit_filter("KANBAN_SKIP_COMMITS", "KANBAN_CALENDAR_SKIP_COMMITS")
assert f.match("nightly backup 2026") and f.match("Chore: tidy") and f.match("wip(a): b") and f.match("docs(x)") and not f.match("fix: wip")
assert not store.commit_filter("KANBAN_SKIP_COMMITS").match("wip(a): b")          # the calendar-only setting stays out of the kits

# a blog's categories and tags the kit ignores (kit.json): the most common category wins unless ignored
from blog import Blog
b = tempfile.mkdtemp(); os.makedirs(b + "/_posts/2026")
for i, cat in enumerate(("imported", "imported", "tech")):
    open("%s/_posts/2026/2026-01-0%d-post.md" % (b, i + 1), "w").write("---\ntitle: P%d\ncategory: %s\ntags: shell\n---\nbody\n" % (i, cat))
blog = Blog(b, "https://blog.example")
assert blog.category_for(["shell"]) == "imported" and blog.category_for(["shell"], ["imported"]) == "tech"
# a post's address: KANBAN_BLOG_URL + KANBAN_BLOG_PERMALINK ({year}, {slug}); default /{year}/{slug}/; a bad pattern falls back
assert {p.url for p in blog.posts()} == {"https://blog.example/2026/post/"}
assert {p.url for p in Blog(b, "https://blog.example/", "/writing/{year}/{slug}.html").posts()} == {"https://blog.example/writing/2026/post.html"}
assert {p.url for p in Blog(b, "https://blog.example", "/{nope}/").posts()} == {"https://blog.example/2026/post/"}

# the kit's related notes: the same under different hash seeds, in sorted order
HARNESS = textwrap.dedent('''
    import json, sys
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    kit = app.kits.build(app.store.card("main"))
    print("RESULT " + json.dumps([r["rel"] for r in kit["related"]]))
''')
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects")
names = ["Zulu", "Alpha", "Mike", "Echo", "Kilo", "Bravo", "Hotel", "Delta", "Lima", "Gamma", "Oscar", "Juliet", "Papa", "India", "Quebec", "Foxtrot"]
body = " ".join("[[%s]]" % n for n in names)
open(d + "/Projects/Main.md", "w").write("---\ntitle: Main\ncreated: 2026-09-01\ntags:\n  - type/project\n  - area/projects\n  - area/tools\nproject: main\nstatus: wip\n---\n# Main\n\n" + body + "\n")
for n in names:
    open("%s/%s.md" % (d, n), "w").write("---\ntitle: %s\ncreated: 2026-09-01\ntags:\n  - type/reference\n  - area/tools\n---\n# %s\n" % (n, n))
h = os.path.join(d, "harness.py"); open(h, "w").write(HARNESS)
seen = []
for seed in ("1", "2", "3"):
    env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB="%s/db%s/k.db" % (d, seed), KANBAN_AUTH="open", KANBAN_BIND="127.0.0.1",
               KANBAN_TAILNET_PORT="0", PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, h, APP], env=env, capture_output=True, text=True, timeout=120)
    lines = [l for l in r.stdout.splitlines() if l.startswith("RESULT ")]
    assert lines, (r.stdout[-400:], r.stderr[-600:])
    seen.append(json.loads(lines[-1][7:]))
assert seen[0] == seen[1] == seen[2], seen
assert seen[0] == sorted(seen[0]) and len(seen[0]) == 14 and seen[0][0] == "Alpha.md", seen[0]
print("links tests: all passed")
