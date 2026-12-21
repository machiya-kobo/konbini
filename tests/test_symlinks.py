"""No write follows a symbolic link: the event log, .gitattributes and the files a replay puts back. A link there, on disk
or only in git (core.symlinks=false checks one out as a plain file), is left alone with what it points at; a change whose
event can't be written is refused before the note is touched; the board's clone gets core.symlinks=false; and a line in the
event log that isn't an event doesn't stop an import."""
import datetime, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store
from writer import Writer, WriteError

NOTE = "---\ntitle: X\ncreated: 2026-02-03\ntags:\n  - type/project\n  - area/projects\nproject: x\nstatus: ready\nnext: a\n---\n# X\n"
MONTH = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m") + ".jsonl"
def git(repo, *a):
    return subprocess.run(["git", "-C", repo, "-c", "user.name=T", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, text=True).stdout
def world():
    """A bare upstream, the board's clone of it (one event written and pushed), and another clone to push links from."""
    root = tempfile.mkdtemp(prefix="konbini-links-")
    seed, up, clone, other = (root + "/" + n for n in ("seed", "up.git", "clone", "other"))
    os.makedirs(seed + "/Projects"); open(seed + "/Projects/X.md", "w").write(NOTE)
    git(root, "init", "-q", "-b", "main", seed); git(seed, "add", "-A"); git(seed, "commit", "-q", "-m", "start")
    git(root, "clone", "-q", "--bare", seed, up); git(root, "clone", "-q", up, clone)
    open(root + "/outside", "w").write("outside\n")
    st = Store(root + "/k.db", clone); st.rebuild(); w = Writer(st)
    w.event("x", "comment", "me", "test", body="first"); w.touch("x", "x"); w.commit(); assert w.pull(); w.push()
    git(root, "clone", "-q", up, other)
    return root, clone, other, st, w
def push(other, msg):
    git(other, "add", "-A"); git(other, "commit", "-q", "-m", msg); git(other, "push", "-q")
def link(other, rel, target):
    if os.path.lexists(other + "/" + rel): os.unlink(other + "/" + rel)
    os.symlink(target, other + "/" + rel)
def refused(call, status):
    try: call()
    except WriteError as err: assert err.status == status, (err.status, err.message); return
    raise SystemExit("not refused")

for plain in (False, True):                 # links checked out as links, and as plain files
    root, clone, other, st, w = world(); outside = root + "/outside"
    if plain:
        w.plain_links(); w.plain_links()
        assert git(clone, "config", "--local", "core.symlinks").strip() == "false"
    link(other, ".board/events/" + MONTH, outside); link(other, ".gitattributes", outside); link(other, "Projects/L.md", outside)
    push(other, "links"); assert w.pull()
    assert os.path.islink(clone + "/.board/events/" + MONTH) is not plain
    was = open(clone + "/Projects/X.md").read()
    refused(lambda: w.event("x", "comment", "me", "test", body="through"), 503)
    refused(lambda: w.update("x", {"next": "b"}, "me", "test"), 503)
    st.known_tags = lambda: {"area/projects"}
    refused(lambda: w.create({"title": "New", "area": "projects"}, "me", "test"), 503)
    refused(lambda: w.write_file("Projects/L.md", "x"), 422)
    assert open(clone + "/Projects/X.md").read() == was and not os.path.exists(clone + "/Projects/New.md")
    open(clone + "/Projects/Y.md", "w").write(NOTE); w.commit(force=True)      # a commit looks after .gitattributes
    assert open(outside).read() == "outside\n", open(outside).read()
    assert git(clone, "show", "HEAD:.gitattributes") == outside == git(clone, "show", "HEAD:.board/events/" + MONTH)

# a folder on the way
root, clone, other, st, w = world(); os.makedirs(root + "/away")
os.rename(clone + "/.board/events", clone + "/.board/was"); os.symlink(root + "/away", clone + "/.board/events")
refused(lambda: w.event("x", "comment", "me", "test", body="through"), 503); assert os.listdir(root + "/away") == []

# a replay: the board and upstream both changed the note (a conflict), and upstream made other files links
root, clone, other, st, w = world(); outside = root + "/outside"
os.makedirs(other + "/Projects", exist_ok=True)
w.update("x", {"next": "mine"}, "me", "test"); open(clone + "/.gitattributes", "a").write("# mine\n"); w.commit()
link(other, "Projects/X.md", outside); link(other, ".gitattributes", outside); push(other, "links")
assert w.pull() and any("symbolic link upstream" in text for _, text in w.dropped), w.dropped
assert open(outside).read() == "outside\n" and git(clone, "show", "HEAD:Projects/X.md") == outside
assert '"mine"' in git(clone, "show", "HEAD:.board/events/" + MONTH)                # its history is kept
# the event log itself a link upstream: nothing is replayed, and nothing the board wrote is lost
root, clone, other, st, w = world(); outside = root + "/outside"
w.event("x", "comment", "me", "test", body="kept"); w.touch("x", "x"); w.commit(); head = git(clone, "rev-parse", "HEAD")
link(other, ".board/events/" + MONTH, outside); push(other, "links")
assert not w.pull() and git(clone, "rev-parse", "HEAD") == head and "kept" in open(clone + "/.board/events/" + MONTH).read()
assert open(outside).read() == "outside\n" and w.error

# a replay keeps an event whose text holds a Unicode line separator in one piece
root, clone, other, st, w = world()
w.update("x", {"next": "mine"}, "me", "test"); w.event("x", "comment", "me", "test", body="a\u2028b"); w.touch("x", "x"); w.commit()
open(other + "/Projects/X.md", "w").write(NOTE.replace("next: a", "next: theirs")); push(other, "edit")
assert w.pull(); assert [e["body"] for e in st.load_events() if e.get("body")] == ["first", "a\u2028b"], st.load_events()

# lines that aren't events
with open(clone + "/.board/events/2026-01.jsonl", "w") as f:
    f.write('5\n[]\n{"ts": 5}\n{"ts": null, "card": "x", "type": "comment"}\n{"ts": "2026-01-01T00:00:00Z", "card": {}, "type": "x"}\nnot json\n'
            '{"ts": "2026-01-01T00:00:00Z", "card": "x", "type": "comment", "actor": "me", "body": "old"}\n')
st.rebuild(); assert "old" in [e.get("body") for e in st.events()], st.events()
print("symlink tests: all passed")
