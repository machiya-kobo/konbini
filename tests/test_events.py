"""POST /api/cards/<slug>/events: a caller's note can't take the type of an event the board (or the garden) writes; a client_id sent
twice for the same note is one note, and one used again on another card, or for another kind of change, is a new one."""
import http.client, json, os, socket, subprocess, sys, tempfile, textwrap, time
from urllib.parse import urlencode
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
SERVER = "import sys\nsys.path.insert(0, sys.argv[1])\nimport app\napp.store.rebuild()\napp.serve(int(sys.argv[2]), 'tailnet')\n"
d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); subprocess.run(["git", "-C", d, "init", "-q"], check=True)
for n in "ab": open(d + "/Projects/%s.md" % n, "w").write("---\ntitle: %s\ntags:\n  - type/project\n  - area/projects\nproject: %s\nstatus: ready\n---\n# %s\n" % (n, n, n))
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); open(d + "/server.py", "w").write(SERVER)
env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB=d + "/.db/k.db", KANBAN_AUTH="open", KANBAN_TAILNET_PORT=str(port), KANBAN_BIND="127.0.0.1", PYTHONDONTWRITEBYTECODE="1")
proc = subprocess.Popen([sys.executable, d + "/server.py", APP, str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def call(method, path, body=None, form=False):
    host = "127.0.0.1:%d" % port; c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Origin": "http://" + host, "Content-Type": "application/x-www-form-urlencoded"} if form else {"X-Agent": "t", "Content-Type": "application/json"}
    c.request(method, path, body=urlencode(body) if form else json.dumps(body) if body else None, headers=h); r = c.getresponse(); out = r.read(); c.close()
    return r.status, (out if form else json.loads(out))
bodies = lambda slug: [e.get("body") for e in call("GET", "/api/cards/%s/events" % slug)[1]["events"] if e.get("body")][::-1]
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
        except OSError: time.sleep(0.05)
    note = lambda slug, **b: call("POST", "/api/cards/%s/events" % slug, b)
    for etype in ("create", "move", "edit", "topic_created", "publish", "suggest", " Create ", "MOVE", "cre\u200bate"):
        assert note("a", body="x", type=etype)[0] == 422, etype
    assert bodies("a") == []
    assert note("a", body="plain")[1]["type"] == "comment" == note("a", body="named", type="comment")[1]["type"] and note("a", body="other", type="status")[1]["type"] == "status"
    first = note("a", body="one", client_id="same-id-1")
    assert note("a", body="one", client_id="same-id-1") == first and bodies("a").count("one") == 1                      # a retry
    status, ev = note("b", body="two", client_id="same-id-1"); assert status == 201 and (ev["card"], ev["body"]) == ("b", "two"), ev     # another card
    for _ in range(2): assert call("POST", "/p/a", {"comment": "three", "client_id": "same-id-2"}, form=True)[0] == 302
    assert call("POST", "/p/b", {"comment": "four", "client_id": "same-id-2"}, form=True)[0] == 302
    assert bodies("a") == ["plain", "named", "other", "one", "three"] and bodies("b") == ["two", "four"], (bodies("a"), bodies("b"))
    # a create's id, then the same id for a note: both happen; the create again is the same card
    new = lambda: call("POST", "/api/cards", {"title": "New", "area": "projects", "client_id": "same-id-3"})
    assert new()[0] == 201 and note("new", body="five", client_id="same-id-3")[1]["body"] == "five" and new()[1]["slug"] == "new"
finally:
    proc.kill()
print("event tests: all passed")
