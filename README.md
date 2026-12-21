# Konbini

Konbini (コンビニ, convenience store) turns your [Obsidian](https://obsidian.md) notes into a fully featured kanban board. It's also a writing kit that lays out a finished project for its blog post.

Konbini is one of [Machiya](https://github.com/machiya-kobo/machiya)'s small self-hosted apps, which share one vault of notes: [Kura](https://github.com/machiya-kobo/kura) to read them, [Niwa](https://github.com/machiya-kobo/niwa) for your digital garden and [Shiori](https://github.com/machiya-kobo/shiori) to search everything you've read.

Agentically coded with [Claude Code](https://docs.anthropic.com/en/docs/claude-code).

<p align="center">
<a href="https://machiya-kobo.github.io/">Machiya</a> · <a href="#quickstart">Quickstart</a> · <a href="docs/install.md">Install</a> · <a href="docs/settings.md">Settings</a> · <a href="docs/access.md">Access</a> · <a href="docs/vault-layout.md">Vault layout</a> · <a href="docs/pm.md">pm</a> · <a href="#license">License</a>
</p>

<p align="center"><a href="docs/screenshots/konbini-board-dark.png"><img src="docs/screenshots/konbini-board-dark.png" alt="The board in the dark theme: the New Card button and search in the top bar, then swimlanes for Crafts and Home, each with Backlog, Ready, WIP, Blocked and Done columns of sample cards" width="100%"></a><br>Manage your projects</p>
<table>
  <tr>
    <td align="center" width="33%"><a href="docs/screenshots/konbini-card-light.png"><img src="docs/screenshots/konbini-card-light.png" alt="A card's page in the light theme: column buttons, Archive and Won't do, its description and the editable fields" width="100%"></a><br>Open a card</td>
    <td align="center" width="33%"><a href="docs/screenshots/konbini-review-dark.png"><img src="docs/screenshots/konbini-review-dark.png" alt="The weekly review in the dark theme: WIP by area, cards blocked a week or more, and stale cards" width="100%"></a><br>Review your week</td>
    <td align="center" width="33%"><a href="docs/screenshots/konbini-kit-light.png"><img src="docs/screenshots/konbini-kit-light.png" alt="The writing kit for a finished sample project in the light theme: dates, facts and the post's front matter" width="100%"></a><br>Write up a finished project</td>
  </tr>
</table>
<p align="center"><a href="docs/screenshots/konbini-board-phone-light.png"><img src="docs/screenshots/konbini-board-phone-light.png" alt="The board on a phone in the light theme, one column at a time with a tab bar" width="24%"></a><br>Take the board with you</p>

- **Your notes are the board.** A note whose `status:` is a column (backlog, ready, wip, blocked, done, archived) is
  a card.
- **Git keeps the history.** Konbini commits its edits to your vault. Its database is only a cache.
- **Describe it on the card.** The description is the text under your note's title; edit it in Konbini or Obsidian.
- **Close it out.** Archive a card, or mark it won't do with a reason.
- **Installs on your phone** from the browser's menu, like an app.
- **Offline support.** Changes wait on your device and go out when you're back on The Internet. If someone changed the
  card meanwhile, you pick which version stays.
- **Capture a link** from the Android or Chrome share sheet, or an iOS Shortcut that opens `/share?url=…&title=…`.
- **Scripts and AI agents welcome**, over a small HTTP API or `pm`, the command line.

Konbini runs on its own. With the other [Machiya](https://github.com/machiya-kobo/machiya) apps, a card links to its
note in Kura and Niwa, and Shiori, the search app, reads your cards.

## Quickstart

Run Konbini on the sample vault: a paper-lantern workshop and a trip to Kyoto. You need Python 3.11 or later, `git` and
`curl`. On Debian or Ubuntu:

<!-- quickstart: packages-debian -->
```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv git curl
```

**1. Get the code**

```sh
git clone https://github.com/machiya-kobo/konbini.git && cd konbini
```

**2. Install `markdown` 3.11+ and `pyyaml`** in a virtual environment:

<!-- quickstart: native-install-debian -->
```bash
python3 -m venv .venv
.venv/bin/pip install -q 'markdown>=3.11' pyyaml
```

**3. Make the sample vault a git repository.** Konbini commits its edits, so the copy has to be one.

<!-- quickstart: vault -->
```bash
tools/demo-vault demo-vault
mkdir -p demo-data
```

**4. Start it.** `KANBAN_AUTH=open` turns the login off, so keep it to your own machine.

<!-- quickstart: native-run-debian background -->
```bash
KANBAN_REPO="$PWD/demo-vault" KANBAN_DB="$PWD/demo-data/konbini.sqlite3" \
  KANBAN_AUTH=open KANBAN_BIND=127.0.0.1 KANBAN_REPO_SUBDIR=personal .venv/bin/python app/app.py
```

| App | Address |
|---|---|
| Konbini | http://127.0.0.1:8081/ |

You should see ten cards across the columns. Ctrl-C stops it; `rm -rf demo-vault demo-data .venv` cleans up.

### Next

- **Script it:** [`pm`, the command line](docs/pm.md), and [a quick check](docs/install.md#check-it-and-drive-it-with-pm).
- **Use your own vault:** point `KANBAN_REPO` at a clone of it, made with
  `git clone -c core.symlinks=false` ([what Konbini reads and writes](docs/vault-layout.md)).
- **Let more people in:** Tailscale, sign-in or Nogon accounts ([access](docs/access.md)).
- **Run it in a container or on the BSDs:** [install guide](docs/install.md).
- **Run the whole stack:** [Machiya's Quickstart](https://github.com/machiya-kobo/machiya#quickstart).

## License

Copyright (C) 2026 Micheal Waltz and Machiya contributors.

Konbini is free software under the GNU Affero General Public License, version 3 or (at your option) any later version:
see [LICENSE](LICENSE). What it ships from other projects (SortableJS, Mermaid, the Nogon CLI in the image) is listed
with their licenses in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES). `app/urlnorm.py`, the URL normalization rule shared
with Niwa, is Konbini's own code under the same license. Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md);
report a vulnerability privately: [SECURITY.md](SECURITY.md). [Changelog](app/CHANGELOG.md).
