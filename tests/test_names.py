"""A new card's slug and file name: a title in any script gets a slug of its own (the same title always the same one), accents
fold, a plain title's slug is as it always was, and no title makes a file the board then doesn't read. A card that exists
keeps its slug."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store, slugify
from writer import Writer, WriteError, file_name, new_slug

for title in ("Lantern", "LED insert", "Kura: 2.0 (beta)", "a--b", "007", "Card"):
    assert new_slug(title) == slugify(title), title
assert new_slug("Caf\u00e9 cr\u00e8me") == "cafe-creme" == new_slug("Cafe\u0301 cre\u0300me")
names = ["\u4eac\u90fd\u306e\u753a\u5bb6", "\u5948\u826f", "\u4eac\u90fd trip", "\u5948\u826f trip", "\u041c\u043e\u0441\u043a\u0432\u0430", "\u0648\u0631\u0634\u0629", "\u304b", "\u304c", "???", "!!!"]
slugs = [new_slug(n) for n in names]
assert len(set(slugs)) == len(slugs) and all(s.isascii() and s == slugify(s) for s in slugs), slugs
assert slugs[0] == "card-" + __import__("hashlib").sha256(names[0].encode()).hexdigest()[:8] and slugs[2].startswith("trip-"), slugs    # stable
assert file_name("x (phone conflict y)") == "x phone conflict y)" and " (phone conflict " not in file_name("a (phone conflict (phone conflict b")
assert len(file_name("\u3042" * 120).encode()) <= 200

d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); subprocess.run(["git", "-C", d, "init", "-q"], check=True)
note = lambda more: "---\ntitle: T\ntags:\n  - type/project\n  - area/projects\n%sstatus: ready\n---\n# T\n" % more
open(d + "/Projects/\u7d19.md", "w").write(note("")); open(d + "/Projects/\u7af9.md", "w").write(note("")); open(d + "/Projects/Z.md", "w").write(note("project: caf\n"))
st = Store(d + "/.db/k.db", d); st.rebuild(); w = Writer(st)
had = {c["path"]: c["slug"] for c in st.cards()}
assert sorted(had.values()) == ["caf", "card", "card-2"], had                         # as before
made = {}
for title in names + ["x (phone conflict y)", "\u3042" * 90, "Caf\u00e9"]:
    c = w.create({"title": title, "area": "projects"}, "me", "test"); made[c["slug"]] = title
    assert w.update(c["slug"], {"next": "go"}, "me", "test")["title"] == title
assert len(made) == len(names) + 3
try: w.create({"title": names[0], "area": "projects"}, "me", "test"); raise SystemExit("made twice")
except WriteError as err: assert err.status == 409
st.rebuild(); after = {c["path"]: c["slug"] for c in st.cards()}
assert {p: s for p, s in after.items() if p in had} == had and {s: st.card(s)["title"] for s in made} == made, after
print("names tests: all passed")
