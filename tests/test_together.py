"""Changes that arrive together. An order with a card whose note is broken or gone still orders the others and says which it left
(POST /api/order: skipped, failed); a column that isn't one changes nothing. The card form compares with what somebody else
wrote and saves under one lock, so a change can't land between the two and be overwritten."""
import http.client, json, os, socket, subprocess, sys, tempfile, textwrap, time
from urllib.parse import urlencode
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
SERVER = textwrap.dedent("""
    import sys, threading
    sys.path.insert(0, sys.argv[1])
    import app
    real = app.modern.form_values
    def slow(card, *a):                 # an agent's change, just after the form read the card
        t = threading.Thread(target=app.writer.update, args=(card["slug"], {"next": "agent"}, "me", "bot"))
        t.start(); t.join(0.5)
        print("landed between" if not t.is_alive() else "waited", flush=True)
        return real(card, *a)
    app.store.rebuild()
    if len(sys.argv) > 3: app.modern.form_values = slow
    app.serve(int(sys.argv[2]), "tailnet")
""")
NOTE = "---\ntitle: %s\ntags:\n  - type/project\n  - area/projects\nproject: %s\nstatus: ready\nnext: old\n---\n# %s\n"
procs = []
def start(*more):
    d = tempfile.mkdtemp(); os.makedirs(d + "/Projects"); subprocess.run(["git", "-C", d, "init", "-q"], check=True)
    for n in "abcd": open(d + "/Projects/%s.md" % n, "w").write(NOTE % (n, n, n))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); open(d + "/server.py", "w").write(SERVER)
    env = dict(os.environ, KANBAN_REPO=d, KANBAN_DB=d + "/.db/k.db", KANBAN_AUTH="open", KANBAN_TAILNET_PORT=str(port), KANBAN_BIND="127.0.0.1", PYTHONDONTWRITEBYTECODE="1")
    procs.append(subprocess.Popen([sys.executable, d + "/server.py", APP, str(port), *more], env=env, stdout=open(d + "/out.log", "w"), stderr=subprocess.DEVNULL))
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=1).close(); return port, d
        except OSError: time.sleep(0.05)
    raise SystemExit("board did not start")
def call(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request(method, path, body=body, headers=headers or {"X-Agent": "t", "Content-Type": "application/json"}); r = c.getresponse(); out = r.read(); c.close()
    return r.status, (json.loads(out) if path.startswith("/api/") else out)
try:
    port, d = start()
    column = lambda: {c["slug"]: (c["board"], c["rank"]) for c in call(port, "GET", "/api/cards")[1]["cards"]}
    before = column()
    assert call(port, "POST", "/api/order", json.dumps({"slugs": ["a", "b"], "board": "nowhere"}))[0] == 422 and column() == before
    open(d + "/Projects/b.md", "w").write("---\ntitle: [\nstatus: ready\n---\n"); os.unlink(d + "/Projects/c.md")
    status, out = call(port, "POST", "/api/order", json.dumps({"slugs": ["a", "b", "c", "d"], "board": "wip"}))
    assert status == 200 and out["skipped"] == ["b", "c"] and set(out["failed"]) == {"b", "c"}, (status, out)
    now = column(); assert now["a"] == ("wip", 10) and now["d"] == ("wip", 40) and now["b"] == before["b"], now
    status, out = call(port, "POST", "/api/order", json.dumps({"slugs": ["d", "a"], "board": "wip"})); assert out == {"ok": True, "skipped": []}, out

    port, d = start("slow")
    form = {"Host": "127.0.0.1:%d" % port, "Origin": "http://127.0.0.1:%d" % port, "Content-Type": "application/x-www-form-urlencoded"}
    status, _ = call(port, "POST", "/p/a", urlencode({"next": "mine", "o_next": "old"}), form)
    assert status == 302 and "waited" in open(d + "/out.log").read(), (status, open(d + "/out.log").read())
    for _ in range(100):
        evs = call(port, "GET", "/api/cards/a/events")[1]["events"]
        if len(evs) == 2: break
        time.sleep(0.05)
    assert [e["changes"]["next"] for e in evs] == [["mine", "agent"], ["old", "mine"]], evs     # one after the other, nothing lost unseen
finally:
    for p in procs: p.kill()
print("together tests: all passed")
