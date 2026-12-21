"""A note whose frontmatter can't be read, whatever the parser raises, is one skipped note: the board starts, indexes the
rest, shows it in /api/status and the log, and every page answers. And the board never makes one: a value that looks
like a date but isn't is quoted, and a note that wouldn't parse back to what was meant is refused before it reaches the
disk or git."""
import contextlib, datetime, io, json, os, re, socket, subprocess, sys, tempfile, textwrap, time, urllib.error, urllib.request
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import yaml
from store import Store, note_front, read_front, parse_note
import writer as W
from writer import Writer, WriteError, edit_front, yaml_scalar, list_item, tag_item, key_extent

NOTE = "---\ntitle: %s\ncreated: 2026-09-01\ntags:\n  - type/project\n  - area/projects\nproject: %s\nstatus: ready\n%s---\n# %s\n"
BAD = {"month": "due: 2026-13-45\n", "day": "due: 2026-02-30\n", "hour": "at: 2026-01-01 25:00:00\n", "int": "n: !!int abc\n",
       "digits": "n: " + "9" * 5000 + "\n", "deep": "x: " + "[ " * 20000 + "\n", "half": "t: \"\\ud800\"\n", "hex": "n: 0x" + "f" * 9000 + "\n"}

# reading: never an exception, always a reason
for name, line in BAD.items():
    text = NOTE % (name, name, line, name)
    fm, why = read_front(text)
    assert fm is None and why, (name, fm, why)
    assert note_front(text) is None and parse_note(text, "Projects/x.md") is None, name
assert read_front("no frontmatter") == (None, "") and read_front(NOTE % ("a", "a", "", "a"))[1] == ""

# writing a scalar: whatever the text, it reads back as that text
for text in ("2026-13-45", "2026-02-30", "0000-01-01", "2026-01-15", "007", "7", "true", "null", "1e3", "a: b", "# x", "- x", "",
             "a\u2028b", "a\x85b", "a\ufffeb", "\ufeffx", "京都", "２０２６-01-01", "'", '"', "\\", "=", "<<", "~", "x" * 5000, "9" * 5000):
    for source, got in ((yaml_scalar(text), None), (list_item(text), None), (tag_item(text), None)):
        got = yaml.safe_load("k:\n  - " + source)["k"][0]
        assert (got.isoformat() if isinstance(got, datetime.date) else got) == text and isinstance(got, (str, datetime.date)), (text[:20], source[:40], got)
assert yaml_scalar("2026-01-15") == "2026-01-15"                                  # a real date stays bare

# a block scalar's empty lines belong to its key
lines = "a: 1\nsummary: |\n  one\n\n  two\n\nb: 2\nc:\n- x\n\n- y".split("\n")
assert key_extent(lines, "summary") == (1, 5) and key_extent(lines, "c") == (7, 11) and key_extent(lines, "b") == (6, 7)
text = NOTE % ("P", "p", "summary: |\n  one\n\n  two\n", "P")
assert note_front(edit_front(text, {"summary": "NEW"}))["summary"] == "NEW"
# one that ends the frontmatter isn't "changed" by a key added after it
for style in ("|", ">", "|-", ">+"):
    text = "---\ntitle: P\nstatus: ready\nsummary: %s\n  one\n\n  two\n---\n# P\n" % style
    assert note_front(edit_front(text, {"next": "go"}))["next"] == "go", style

# an edit that can't be made without changing something else is refused
for broken in ("next: a\nnext: b\n",):
    try: edit_front(NOTE % ("D", "d", broken, "D"), {"next": "c"}); raise SystemExit("no error")
    except WriteError as err: assert err.status == 422 and "next" in err.message, err.message
try: edit_front("---\n{title: A, status: ready}\n---\n", {"next": "c"}); raise SystemExit("no error")
except WriteError as err: assert err.status == 422, err.status

# the writer: a refused note leaves nothing on disk, and no event
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects")
subprocess.run(["git", "-C", d, "init", "-q"], check=True)
open(d + "/Projects/X.md", "w").write(NOTE % ("X", "x", "", "X"))
st = Store(d + "/.db/k.db", d); st.rebuild(); w = Writer(st)
for title in ("2026-13-45", "2026-02-30", "007", "true", "null", "1.5"):
    c = w.create({"title": title, "area": "projects"}, "me", "test")
    fm = note_front(open(d + "/" + c["path"]).read())
    assert fm["title"] == title and fm["project"] == c["slug"], (title, fm)
made = {c["slug"] for c in st.cards()}
st.rebuild(); assert {c["slug"] for c in st.cards()} == made and not st.broken + st.unreadable, st.broken     # the same after a restart
for value in ("2026-13-45", "2026-02-30"):
    assert w.update("x", {"next": value, "stream": value, "goal": value, "blocked_by": value}, "me", "test")["next"] == value
before, events = open(d + "/Projects/X.md").read(), len(st.events())
real, W.yaml_scalar = W.yaml_scalar, lambda v: "2026-13-45" if v == "boom" else real(v)     # a scalar rule that got it wrong
try:
    for call in (lambda: w.update("x", {"next": "boom"}, "me", "test"),
                 lambda: w.create({"title": "Boom", "area": "projects", "summary": "boom"}, "me", "test")):
        try: call(); raise SystemExit("no error")
        except WriteError as err: assert err.status == 422, err.status
finally:
    W.yaml_scalar = real
assert open(d + "/Projects/X.md").read() == before and not os.path.exists(d + "/Projects/Boom.md") and len(st.events()) == events
# the note stopped being a card since it was indexed: no 200 with nothing in it
open(d + "/Projects/X.md", "w").write("---\ntitle: X\n---\n# X\n")
try: w.update("x", {"next": "y"}, "me", "test"); raise SystemExit("no error")
except WriteError as err: assert err.status == 409, err.status

# a whole board: it starts with every kind of bad note in the vault, says which, and its pages answer
SERVER = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    import app
    print("startup: %d cards indexed" % app.store.rebuild(), flush=True)
    app.serve(int(sys.argv[2]), "tailnet")
""")
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); os.makedirs(d + "/Notes")
open(d + "/Projects/Good.md", "w").write(NOTE % ("Good", "good", "", "Good"))
for name, line in BAD.items():
    open(d + "/Projects/%s.md" % name, "w").write(NOTE % (name, name, line, name))
open(d + "/Notes/Plain.md", "w").write("---\ntitle: Plain\nseen: 2026-02-30\n---\ntext\n")
open(d + "/Notes/Year.md", "w").write("---\ntitle: Year\ntags: 2025\nrank: .nan\nstatus: ready\n---\ntext\n")
subprocess.run(["git", "-C", d, "init", "-q"], check=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
open(d + "/server.py", "w").write(SERVER)
env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB=d + "/.db/k.db", KANBAN_AUTH="open", KANBAN_TAILNET_PORT=str(port), KANBAN_BIND="127.0.0.1",
           PYTHONDONTWRITEBYTECODE="1")
proc = subprocess.Popen([sys.executable, d + "/server.py", APP, str(port)], env=env, stdout=open(d + "/server.log", "w"), stderr=subprocess.STDOUT)
def get(path):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=20) as r: return r.status, r.read()
    except urllib.error.HTTPError as err: return err.code, err.read()
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
        except OSError: time.sleep(0.05)
    log = open(d + "/server.log").read()
    assert "startup: 2 cards indexed" in log, log[-800:]
    broken = {b["path"]: b["reason"] for b in json.loads(get("/api/status")[1])["sync"]["broken"]}
    assert set(broken) == {"Projects/%s.md" % n for n in BAD} | {"Notes/Plain.md"}, broken
    assert all("import: %s: %s" % kv in log for kv in broken.items()), log[-800:]
    for path in ("/", "/calendar", "/timeline", "/roundup", "/now", "/api/now", "/api/digest", "/review", "/deps", "/plan", "/goals", "/archived",
                 "/p/good", "/p/good/kit", "/api/links", "/posts"):
        status = get(path)[0]
        assert status == 200, (path, status, open(d + "/server.log").read()[-400:])
    json.loads(get("/api/cards")[1], parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))      # no NaN in the JSON
    assert b"Notes/Plain.md" not in get("/")[1] and b"day.md" in get("/")[1]          # the header's alert is about cards
finally:
    proc.kill()
print("unreadable tests: all passed")
