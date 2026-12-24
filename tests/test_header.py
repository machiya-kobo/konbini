"""From 1100px the header is one line (0.34.4): on a page with a name (a period, a month, a stream), with the Rooms menu and
the person button, and at the larger text sizes; the name gives way before anything wraps. A roundup's name is short, a card's
page has none (its title is right below). And the card form's Due field looks like the fields around it, in light and dark.
The short names always run; the rest is measured in Chromium with Playwright for Python, and says so and skips otherwise."""
import datetime, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
work = tempfile.mkdtemp(prefix="konbini-header-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
subprocess.run([os.path.join(ROOT, "tools", "demo-vault"), work + "/vault"], check=True, capture_output=True)
with open(work + "/vault/personal/Projects/Long.md", "w") as f:
    f.write("---\ntitle: A card with a rather long title that says quite a lot about what is to be done here\ncreated: 2026-09-01\ntags:\n"
            "  - type/project\n  - area/projects\nstatus: ready\nstream: A stream with a rather long name of its own\n---\n# Long\n")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith(("KANBAN_", "MACHIYA_"))}
env.update(KANBAN_REPO=work + "/vault", KANBAN_REPO_SUBDIR="personal", KANBAN_DB=work + "/k.db", KANBAN_AUTH="open", TZ="UTC",
           KANBAN_BIND="127.0.0.1", KANBAN_TAILNET_PORT=str(port), PYTHONDONTWRITEBYTECODE="1",
           MACHIYA_ROOMS=",".join("%s=https://%s.example" % (r, r) for r in ("shiori", "konbini", "niwa", "kura", "nogon", "machiya")))
server = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "app.py")], env=env, start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
BASE = "http://127.0.0.1:%d" % port
year = datetime.date.today().year
PAGES = ("/", "/review", "/calendar", "/roundup?period=day", "/roundup?period=week", "/roundup?period=month", "/roundup?period=year",
         "/roundup?period=week&date=%d-12-30" % (year - 1), "/p/long", "/streams/A%20stream%20with%20a%20rather%20long%20name%20of%20its%20own", "/deps", "/settings")
# the header's parts that aren't on its first line, the name's width, and the search field's; with the person button a
# signed-in board has (drawn as the gear's twin, which it is)
MEASURE = """() => {
  const gear = document.querySelector("header.top .gear");
  if (!document.querySelector("header.top .who")) { const who = gear.cloneNode(true); who.className = "iconbtn who"; gear.before(who); }
  const parts = [...document.querySelectorAll("header.top :is(.brand, .subtitle, .nav, .newbtn, .searchrow, .tools .rooms, .who, .gear)")]
    .map((e) => [e.className, e.getBoundingClientRect()]).filter(([, r]) => r.width && r.height);
  const middle = (r) => r.top + r.height / 2, name = document.querySelector("header.top .subtitle");
  return { wrapped: parts.filter(([, r]) => Math.abs(middle(r) - middle(parts[0][1])) > 12).map(([c]) => c),
           name: name ? [name.textContent, Math.round(name.getBoundingClientRect().width), name.scrollWidth] : null,
           search: Math.round(document.querySelector("header.top .searchrow").getBoundingClientRect().width),
           right: Math.round(document.documentElement.clientWidth - gear.getBoundingClientRect().right) };
}"""
LOOK = """(name) => { const c = getComputedStyle(document.querySelector(`main form.editform [name=${name}]`));
  return [c.backgroundColor, c.color, c.borderTopColor, c.borderRadius]; }"""
failed = []


def opened(ctx, **settings):
    """A page with these settings, kept in this browser: the board hands one browser's choice to the next one."""
    ctx.add_cookies([{"name": "machiya_" + k, "value": v, "url": BASE} for k, v in settings.items()])
    ctx.route("**/api/prefs", lambda r: r.abort())
    return ctx.new_page()


def check(what, ok, got=""):
    if not ok:
        failed.append(what)
        print("FAIL", what, got)


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/healthz", timeout=2)
            break
        except OSError:
            time.sleep(0.5)

    def name_on(path):
        html = urllib.request.urlopen(BASE + path, timeout=10).read().decode()
        head, title = html[html.index("<header"):html.index("</header>")], html[html.index("<title>") + 7:html.index("</title>")]
        return (head.split('<span class="subtitle">')[1].split("</span>")[0] if 'class="subtitle"' in head else "", title)

    # -- the names: short, with the year only when it isn't this one; the tab's title has the whole period
    days = datetime.date(year - 1, 12, 24), datetime.date(year, 3, 4)
    monday = datetime.date(year, 3, 4) - datetime.timedelta(days=datetime.date(year, 3, 4).weekday())
    sunday = monday + datetime.timedelta(days=6)
    week = "%s %d – %s%d" % (monday.strftime("%b"), monday.day, "" if monday.month == sunday.month else sunday.strftime("%b "), sunday.day)
    for path, want in (("period=day&date=%s" % days[1], days[1].strftime("%a, Mar 4")), ("period=day&date=%s" % days[0], "Dec 24, %d" % (year - 1)),
                       ("period=week&date=%s" % days[1], week), ("period=week&date=2024-12-21", "Dec 16 – 22, 2024"),
                       ("period=week&date=2020-10-01", "Sep 28 – Oct 4, 2020"), ("period=week&date=2024-12-31", "Dec 30 – Jan 5, 2025"),
                       ("period=month&date=%s" % days[1], "Mar %d" % year), ("period=year&date=%s" % days[1], str(year))):
        got = name_on("/roundup?" + path)
        check("the name of " + path, got[0] == want and "Roundup" in got[1], got)
    check("the tab has the whole period", "<title>Week of 2024-12-16 (ISO 2024-W51) - Roundup - Konbini" in "<title>" + name_on("/roundup?period=week&date=2024-12-21")[1])
    check("a card's page has no name in the header", name_on("/p/long")[0] == "", name_on("/p/long"))

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch()
        for size, widths in (("standard", (1100, 1180, 1279, 1280, 1366, 1440, 1500, 1680)), ("xlarge", (1100, 1280, 1500))):
            ctx = br.new_context(viewport={"width": 1100, "height": 800}, service_workers="block")
            page = opened(ctx, textSize=size)
            for path in PAGES:
                page.goto(BASE + path)
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 800})
                    got = page.evaluate(MEASURE)
                    check("one line: %s %d %s" % (size, width, path), not got["wrapped"] and 0 <= got["right"] <= 60 and got["search"] >= 150, got)
                    if got["name"] and width >= 1280 and size == "standard" and "stream" not in path:
                        check("the whole name: %d %s" % (width, path), got["name"][1] >= got["name"][2] - 1, got)
            ctx.close()
        # -- Due, next to Next
        for scheme in ("light", "dark"):
            for theme in ("system", "day", "night"):
                ctx = br.new_context(color_scheme=scheme, service_workers="block")
                page = opened(ctx, theme=theme)
                page.goto(BASE + "/p/long")
                due, near = page.evaluate(LOOK, "due"), page.evaluate(LOOK, "next")
                check("Due like the other fields: %s, %s" % (scheme, theme), due == near, (due, near))
                ctx.close()
        br.close()
    assert not failed, "%d checks failed" % len(failed)
    print("header tests: all passed")
except ImportError:
    assert not failed, "%d checks failed" % len(failed)
    print("header tests: the browser half skipped (no Playwright for Python)")
finally:
    os.killpg(server.pid, 15)
    server.wait()
    shutil.rmtree(work, ignore_errors=True)
