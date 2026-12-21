"""What a field takes: a due date is YYYY-MM-DD and a day that exists, a rank is a number, a tag or a topic name has no line
break, and a description's code fence closes with the characters that opened it. Anything else is a 422 and changes nothing."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store, note_front
from writer import Writer, WriteError, lead_of, new_topic_tags
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); subprocess.run(["git", "-C", d, "init", "-q"], check=True)
NOTE = "---\ntitle: X\ntags:\n  - type/project\n  - area/projects\nproject: x\nstatus: ready\n---\n# X\n\nOld\n\n## Log\n\ntext\n"
def board(note=NOTE):
    open(d + "/Projects/X.md", "w").write(note); st = Store(d + "/.db/k.db", d); st.rebuild(); return st, Writer(st)
read = lambda: open(d + "/Projects/X.md").read()
st, w = board()
def refused(fields):
    before = read()
    try: w.update("x", fields, "me", "test"); raise SystemExit("accepted %r" % fields)
    except WriteError as err: assert err.status == 422, (fields, err.status)
    assert read() == before, fields
for due in ("20260101", "2026-W01-1", "2026-02-30", "2026-1-1", "\uff12\uff10\uff12\uff16-01-01", "soon"): refused({"due": due})
assert w.update("x", {"due": "2026-02-28"}, "me", "test")["due"] == "2026-02-28" and w.update("x", {"due": ""}, "me", "test")["due"] == ""
for rank in ([1], {"a": 1}, "x", "10", True, float("nan"), float("inf")): refused({"rank": rank})
for rank in (10, 2.5, -3): assert w.update("x", {"rank": rank}, "me", "test")["rank"] == rank
assert w.update("x", {"rank": None}, "me", "test")["rank"] is None
for tag in ("topic/zz\n", "topic/zz\n\n", "topic/"): refused({"tags_add": [tag], "confirm_new_tags": True})
try: new_topic_tags({"new_topics": ["zz\u0085x"]}); raise SystemExit("accepted")
except WriteError as err: assert err.status == 422

# fences: the same characters, at least as many, and nothing after them
for bad in ("```\ncode\n~~~", "~~~\ncode\n```", "````\ncode\n```", "```\ncode\n``` more", "```"): refused({"description": bad})
for good in ("```\n# not a heading\n```", "~~~\n```\n~~~", "````\n```\n````", "```py\nx\n`````", "```inline``` code", "~~~ a`b\nx\n~~~"):
    w.update("x", {"description": good}, "me", "test")
    assert lead_of(read()) == good and read().endswith("\n## Log\n\ntext\n"), (good, read())
st, w = board(NOTE.split("## Log")[0])                       # nothing after it to swallow: an open fence is still refused
for bad in ("```", "```\ncode\n~~~"): refused({"description": bad})
# a heading in a fence isn't where a description ends
st, w = board(NOTE.replace("Old", "```\n~~~\n## in code\n```\nafter")); assert w.description(st.card("x")) == "```\n~~~\n## in code\n```\nafter"
print("input tests: all passed")
