"""A new card never takes the name of a file AI agents read as their instructions (CLAUDE.md, CLAUDE.local.md, AGENTS.md,
AGENTS.override.md, GEMINI.md), however it is spelled: 422, and nothing is written. Names that only contain one are fine."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from store import Store
from writer import Writer, WriteError
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects")
st = Store(d + "/.db/k.db", d); w = Writer(st); st.known_tags = lambda: {"area/projects"}
for title in ("CLAUDE", "claude", "Claude", "CLAUDE.local", "claude.LOCAL", "AGENTS", "Agents", "AGENTS.override", "agents.Override", "GEMINI", "  CLAUDE  ", "/CLAUDE", "CLA:UDE", "..CLAUDE",
              "[AGENTS]", "CLAUDE\u200b", "\uff23LAUDE", "AGENT\u017f"):
    try: w.create({"title": title, "area": "projects", "project": "x"}, "me", "test"); raise SystemExit("created %r" % title)
    except WriteError as err: assert err.status == 422, (title, err.status)
try: w.create({"title": "???", "project": "claude", "area": "projects"}, "me", "test"); raise SystemExit("the slug named it")
except WriteError as err: assert err.status == 422
assert os.listdir(d + "/Projects") == [] and not st.events(), os.listdir(d + "/Projects")
for title in ("Claude notes", "CLAUDE.md docs", "Agents Now", "AGENTS.overrides", "The Gemini program"):
    assert w.create({"title": title, "area": "projects"}, "me", "test")["title"] == title
print("agent files tests: all passed")
