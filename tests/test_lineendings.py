"""A note's line endings are its own: a CRLF note stays CRLF through a move, a new description, a tag and a replay, with only the
lines that changed different; an LF note stays LF. A note that isn't UTF-8 is refused (422) and one that is gone is a 409."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store, note_front
from writer import Writer, WriteError
LF = b"---\ntitle: X\ntags:\n  - type/project\n  - area/projects\nproject: x\nstatus: ready\nsummary: |\n  one\n\n  two\n---\n\n# X\n\nOld words\n\n## Log\n\ntext\n"
def git(repo, *a): return subprocess.run(["git", "-C", repo, "-c", "user.name=T", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True).stdout
for eol in (b"\r\n", b"\n"):
    root = tempfile.mkdtemp(); seed, up, d, other = (root + "/" + n for n in ("seed", "up.git", "clone", "other"))
    os.makedirs(seed + "/Projects"); note = LF.replace(b"\n", eol); path = "/Projects/X.md"
    open(seed + path, "wb").write(note); open(seed + "/Projects/Latin.md", "wb").write(LF.replace(b"X", b"L").replace(b"project: x", b"project: l").replace(b"Old", b"\xe9"))
    git(root, "init", "-q", "-b", "main", seed); git(seed, "add", "-A"); git(seed, "commit", "-q", "-m", "s")
    git(root, "clone", "-q", "--bare", seed, up); git(root, "clone", "-q", up, d); git(root, "clone", "-q", up, other)
    st = Store(root + "/k.db", d); st.rebuild(); w = Writer(st); st.known_tags = lambda: {"topic/a"}
    ends = lambda data: data.count(b"\n") == data.count(eol) and (eol == b"\r\n" or b"\r" not in data)
    read = lambda: open(d + path, "rb").read()
    w.update("x", {"board": "wip", "next": "go", "tags_add": ["topic/a"]}, "me", "test")
    was, now = set(note.split(eol)), read(); assert ends(now), now
    assert set(now.split(eol)) - was == {b"status: wip", b"next: go", b"  - topic/a"} | {l for l in now.split(eol) if l.startswith((b"started:", b"updated:"))}, now
    w.update("x", {"summary": "short"}, "me", "test"); assert ends(read()) and b"two" not in read() and note_front(read().decode())["summary"] == "short"
    c = w.update("x", {"description": "New words\n\nand more"}, "me", "test"); now = read()
    assert ends(now) and b"Old words" not in now and now.endswith(eol.join([b"## Log", b"", b"text", b""])) and w.description(c) == "New words\n\nand more", now
    w.commit(); assert read() == git(d, "show", "HEAD:Projects/X.md")
    # a conflicting edit upstream: the replay keeps the endings too
    theirs = note.replace(b"status: ready", b"status: blocked").replace(b"text", b"their text"); open(other + path, "wb").write(theirs)
    git(other, "commit", "-qam", "t"); git(other, "push", "-q"); assert w.pull()
    now = read(); assert ends(now) and b"their text" in now and b"status: wip" in now and b"New words" in now, now
    try: w.update("l", {"next": "x"}, "me", "test"); raise SystemExit("no error")
    except WriteError as err: assert err.status == 422, err.status
    assert w.description(st.card("l")) == ""
    os.unlink(d + path)
    try: w.update("x", {"next": "x"}, "me", "test"); raise SystemExit("no error")
    except WriteError as err: assert err.status == 409, err.status
print("line ending tests: all passed")
