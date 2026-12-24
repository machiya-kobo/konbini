# CLAUDE.md: working on Konbini

Konbini is a project board built from a git repository of Markdown notes with YAML frontmatter: a note whose `status:` is
a column (backlog, ready, wip, blocked, done, archived) is a card, SQLite is a cache, and the board rebuilds from the notes
plus `.board/` at any time. It runs on its own; Kura, Niwa and Shiori are optional neighbours. `README.md` is the
overview, `docs/` the install, access, settings, vault layout and `pm` guides, `CONTRIBUTING.md` the workflow; frontmatter,
API contracts and the style guide live in the [Machiya repository](https://github.com/machiya-kobo/machiya).

## Set up, run, test

```sh
python3 -m venv .venv && .venv/bin/pip install 'markdown>=3.11' pyyaml    # Python 3.11 or later; git, sqlite3 and openssl too
tools/demo-vault demo-vault && mkdir demo-data                              # the sample vault as a git repository
KANBAN_REPO="$PWD/demo-vault" KANBAN_REPO_SUBDIR=personal KANBAN_DB="$PWD/demo-data/konbini.sqlite3" \
  KANBAN_AUTH=open KANBAN_BIND=127.0.0.1 .venv/bin/python app/app.py       # http://127.0.0.1:8081/
KONBINI_TEST_PYTHON=.venv/bin/python tests/run.sh                          # every tests/test_*.py, each on its own throwaway vault
```

`tests/test_outbox.py` and `tests/test_contrast.py` need Playwright with Chromium and skip without it. `tests/rig.py` runs a
test in Chromium and WebKit (`KONBINI_TEST_BROWSERS`); `KONBINI_TEST_BROWSER=webkit` does the same for `test_outbox.py` and
`test_keeptext.py`. `tools/quickstart-test`
runs the marked blocks in `README.md` and `docs/install.md`, and `tools/screenshots` remakes the README's pictures. There is
no linter: match the surrounding code. Test against a throwaway vault, never a real one, because the board commits to it.

## Layout

- `app/app.py` routes and listener; `store.py` import, index, events, claims; `writer.py` frontmatter edits and the git
  export; `modern.py` the pages and `/settings`; `common.py` filters and helpers (the one home of `NOW_DAYS`); the other
  modules are one feature each. `urlnorm.py` has an identical copy in Niwa: change both together.
- `app/static/` (`board.css`, `board.js`, `outbox.js`, icons); `tools/` (`pm`, the HTTP API's command line, plus
  `demo-vault`, `vendor-vaultkit`, `quickstart-test`, `screenshots`, `Dockerfile.dev`, `tsproxy.py`).

## Rules

- **Never edit `app/vaultkit/`**: it is vendored from Machiya and the build fails on drift; change it upstream, then
  `VAULTKIT_REPO=<machiya checkout> tools/vendor-vaultkit <tag>`.
- **Writes are line edits of frontmatter**, never a YAML load and dump, because a dump reorders keys and conflicts with the
  next export.
- **The only body text the board writes is the description** (under the title, up to the next heading: `writer.lead_of`,
  `set_lead`); one holding a heading or an open code fence is refused (422), so the rest of the note stays untouched.
- **The garden's fields (`publish`, `growth`, `confidence`, `garden_pin`) belong to Niwa**, so the board refuses `publish` (403).
- **New `topic/*` and `area/*` tags are the maintainer's**, so an agent write that adds one is refused (409, or 403 without
  the `areas` grant), except a `topic/` the caller lists in `new_topics`, which is made and logged as `topic_created`.
- **`/api/cards` and `/api/digest` are a contract** that Niwa and Shiori read, so a card keeps `board`, `blocked_by`, an
  integer `priority` and an old-style `status` whatever the notes use; old field names in notes are not read, only listed
  under `legacy_names` on `/api/status`.
- **`.board/events/*.jsonl` are append-only**, because they are the board's history.
- **The git export pulls between batches without a stash, replays its edits when upstream moved and never commits
  conflict markers** (`CONFLICT_RE`), because people and other services write to the same vault.
- **Header-trusting auth (`KANBAN_AUTH=tailscale`, the default) binds `127.0.0.1` or names its proxies in
  `KANBAN_TRUSTED_PROXIES`**, because anyone else who reaches the port could forge the login header (`docs/access.md`).
- **`open` mode answers only allowed `Host`s, form posts must be same-origin, and API writes need `X-Agent` and no
  `Origin`/`Referer`**, against DNS rebinding and CSRF; `tests/test_auth.py`, `test_identity.py` and `test_signin.py` cover it.
- **A note is data, never code**: descriptions and writing kits go through `vaultkit.sanitize.clean`, and every page's CSP
  is `script-src 'self'`, so no inline `<script>` or `on…=` attribute (behaviour goes in `board.js`).
- **Nogon is optional**: every call sends `Origin: nogon://` (Nogon refuses a write without it), and never
  `nogon index --force` a URL it already has, because that replaces the page's saved tags and archive link.
- **Stack mode** (`KANBAN_REPO_REFERENCE` borrows another clone's objects, `KANBAN_REPO_SPARSE` checks out only what the
  board reads and writes) stays optional, so a plain install needs neither.
- **Parse each note once per change** (`Store.load`, `Timeline.read_changed`): no loop over `store.cards()` or
  `store.events()` inside a loop over cards and no `git log` per note, because big vaults get slow (`tests/test_perf.py`).
- **The outbox** (`static/outbox.js`) keeps offline writes in IndexedDB and sends them in order with what they were based
  on, so the board's 409 rule still applies (`tests/test_outbox.py`). A change to a card made offline goes with that card or
  is refused with its text, never left waiting (`settle()`, `tests/test_newcardwaits.py`).
  Ask `isNew()` whether a slug is such a card's stand-in, never its prefix: a real slug can begin with `tmp-`.
- **Follow the Machiya style guide** (`.segmented`, `.pills`, `.chip`, `.tag`, the shared `.card`, Title Case) and keep
  every text at 4.5:1, because `tests/test_contrast.py` measures every page (`KONBINI_CONTRAST_PALETTES=all` for all ten palettes).
- **Modern HTML, no front-end build step, and a board page of about 100 KB** for the sample vault, so it stays fast on phones.
- **A new setting gets a `KANBAN_*` name, a default safe for a public install, and a row in `docs/settings.md`.**
- **American English** in docs and UI text (Machiya's `docs/voice.md`).
- **Never commit personal details or settings** (hostnames, tailnet names, people's and device names, logins, emails,
  vault and folder names, tokens, `.env`, `identity.toml`, `prefs.sqlite3`, data), because public history can't take them
  back: use `example.com`, `example.ts.net`, "the user" and the sample vault, and check your diff before you push.
- Commit messages start with `konbini: `; run the tests before you send a change.
