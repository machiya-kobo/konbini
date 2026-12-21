"""Text from a caller that YAML can't hold: an X-Agent in UTF-8 is read as UTF-8 (one that isn't stays as it came), control
characters and what isn't a character are dropped from it and from titles, summaries, descriptions, reasons and notes, and
a create that answers 201 always has a card, now and after a rebuild."""
import http.client, json, os, socket, subprocess, sys, tempfile, textwrap, time
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
from store import Store, note_front
from writer import agent_label

wire = lambda text: text.encode("utf-8").decode("latin-1")          # how http.server hands a UTF-8 header over
assert agent_label(wire("Tech\u014d")) == "Tech\u014d" and agent_label(wire("\u753a\u5bb6@vm")) == "\u753a\u5bb6@vm"
assert agent_label("pm@host") == "pm@host" and agent_label("caf\xe9") == "caf\xe9"       # plain ASCII, and real Latin-1
assert agent_label("a\x85b\x01c") == "a b c" and agent_label(wire("x\ufffey")) == "xy" and agent_label("\x85") == "" == agent_label(None)
assert len(agent_label("x" * 500)) == 80

SERVER = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    import app
    app.store.rebuild()
    app.serve(int(sys.argv[2]), "tailnet")
""")
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects")
open(d + "/Projects/Kura.md", "w").write("---\ntitle: Kura\ntags:\n  - type/project\n  - area/projects\nproject: kura\nstatus: wip\n---\n# Kura\n")
subprocess.run(["git", "-C", d, "init", "-q"], check=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
open(d + "/server.py", "w").write(SERVER)
env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB=d + "/.db/k.db", KANBAN_AUTH="open", KANBAN_TAILNET_PORT=str(port), KANBAN_BIND="127.0.0.1", PYTHONDONTWRITEBYTECODE="1")
proc = subprocess.Popen([sys.executable, d + "/server.py", APP, str(port)], env=env, stdout=subprocess.DEVNULL, stderr=open(d + "/server.log", "w"))
def call(method, path, body=None, agent="bot"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, body=None if body is None else json.dumps(body), headers={"Content-Type": "application/json", "X-Agent": agent.encode("utf-8")})
    r = c.getresponse(); out = (r.status, json.loads(r.read())); c.close()
    return out
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
        except OSError: time.sleep(0.05)
    made = []
    for body, agent in (({"title": "By a name"}, "Tech\u014d"), ({"title": "Odd\ufffe summary", "summary": "x\ufffey\ud800z", "description": "a\ufffeb\ud800"}, "bot"),
                        ({"title": "Odd agent"}, "a\u0085b\ufffe")):
        status, card = call("POST", "/api/cards", dict(body, area="projects"), agent)
        assert status == 201 and card and card["slug"], (body, status, card)
        status, got = call("GET", "/api/cards/" + card["slug"])
        assert status == 200 and got["title"] == card["title"], (status, got)
        made.append(got)
    assert made[1]["title"] == "Odd summary" and made[1]["summary"] == "xyz" and made[1]["description"] == "ab", made[1]
    assert call("GET", "/api/cards/by-a-name/events")[1]["events"][0]["agent"] == "Tech\u014d"
    assert note_front(open(d + "/Projects/By a name.md", encoding="utf-8").read())["created_by"] == "local (Tech\u014d)"
    assert call("POST", "/api/cards/kura/events", {"body": "x"}, "\u0085")[0] == 403         # an X-Agent with nothing in it names nobody
    status, ev = call("POST", "/api/cards/kura/events", {"body": "one\ud800\ntwo\ufffe"})
    assert status == 201 and ev["body"] == "one\ntwo", (status, ev)
    status, card = call("PATCH", "/api/cards/kura", {"board": "archived", "outcome": "wontdo", "reason": "a\ud800b"})
    ev = call("GET", "/api/cards/kura/events")[1]["events"][0]
    assert status == 200 and card["board"] == "archived" and ev["type"] == "move" and ev["reason"] == "ab", (status, card, ev)
finally:
    proc.kill()
st = Store(d + "/.db2/k.db", d); st.rebuild()
assert {c["slug"] for c in made} <= {c["slug"] for c in st.cards()} and not st.broken
print("label tests: all passed")
