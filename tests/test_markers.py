"""A note with git conflict markers never reaches a commit, whatever its name is (any script, quotes, brackets, a glob) and whatever
its text says (a line that looks like a diff's file name, bytes that aren't UTF-8), and the notes beside it are still exported."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store
from writer import Writer, unquoted
assert unquoted("Projects/x.md") == "Projects/x.md" and unquoted('"a\\"b\\\\c\\td\\001.md"') == 'a"b\\c\td\x01.md'
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); os.makedirs(d + "/.board/events"); open(d + "/.board/events/2026-01.jsonl", "w").close()
def git(*a): return subprocess.run(["git", "-C", d, "-c", "user.name=T", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True).stdout.decode()
HEAD = "---\ntitle: T\nstatus: wip\n---\n# T\n"; MARKS = "<<<<<<< ours\na\n=======\nb\n>>>>>>> x\n"
open(d + "/Projects/Good.md", "w").write(HEAD); git("init", "-q", "-b", "main"); git("add", "-A"); git("commit", "-q", "-m", "s")
st = Store(d + "/.git/k.db", d); st.rebuild(); w = Writer(st)
bad = ["\u753a\u5bb6.md", "Caf\u00e9 notes.md", 'quo"ted.md', "back\\slash.md", "[Good].md", "G*.md", "plain.md", "tab\there.md", "spoof.md", "b/x.md"]
os.makedirs(d + "/Projects/b")
for n in bad: open(d + "/Projects/" + n, "w").write(HEAD + ("++ b/Projects/Good.md\n" if n == "spoof.md" else "") + MARKS)
open(d + "/Projects/crlf.md", "wb").write((HEAD + "=======\n").replace("\n", "\r\n").encode())
open(d + "/Projects/latin.md", "wb").write(HEAD.encode() + b"caf\xe9\n"); open(d + "/Projects/Good.md", "a").write("more\n"); open(d + "/Projects/\u7d19.md", "w").write(HEAD)
w.touch("good", "good"); w.commit()
names = lambda *a: {n for n in git(*a).split("\0") if n}
done = names("ls-tree", "-r", "-z", "--name-only", "HEAD", "Projects/")
assert done == {"Projects/" + n for n in ("Good.md", "latin.md", "\u7d19.md")}, done
assert "more" in git("show", "HEAD:Projects/Good.md") and "conflict markers" in w.error, w.error
# somebody fixes them: the next export takes them all
for n in bad + ["crlf.md"]: open(d + "/Projects/" + n, "w").write(HEAD)
w.commit(); assert {"Projects/" + n for n in bad} <= names("ls-tree", "-r", "-z", "--name-only", "HEAD", "Projects/")
print("marker tests: all passed")
