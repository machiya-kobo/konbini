# Changelog

Konbini follows [SemVer](https://semver.org). Before 1.0, a new feature, a changed default or setting, or a changed
API field is a minor bump; a fix, wording or internal change is a patch.

## 0.34.6

Two small faults in changes made offline. 0.34.4 and 0.34.5 were never deployed: this release brings their changes too. Nothing to set.

- **A won't-do reason written offline is no longer lost** when somebody else archives the card before it is sent. It stays in the list of waiting changes, which says that the card is archived already, and you can copy it from there. An archive without a reason has nothing left to do, as before.
- **A new card made offline during an update keeps its changes.** The last version's worker, which can go on running for a while beside the new page, made the card but lost a next step or a comment added to it.

## 0.34.5

Two faults in 0.34.4, which was never deployed: this release brings its changes too. Nothing to set.

- **Archive and Won't Do work on the second press.** When somebody else had moved the card, both were refused with "save again to use yours", and then every time you pressed again. Now you're told once which column the card is in, and the next press works. Without JavaScript, the page that says "Not Saved" has the Archive button on it.
- **Archiving a card that somebody else has just archived** simply shows it. A won't-do reason for such a card says that it is archived already, and keeps your text to copy.
- **Changes made offline on a card's page no longer conflict with each other,** such as a move and then Won't Do, or two edits with the page opened again in between.
- **A change to a new card is never stuck as "Waiting".** If the board refuses a card you made offline, your changes to it stay with it in the list. Send the card again and they go with it; dismiss it and you can still read their text. A list that was stuck already comes right by itself.
- **A card whose name begins with "Tmp"** (its address begins with `tmp-`) was taken for one not on the board yet: its menu had no Archive, Won't Do or Open Card, and a change made offline was never sent. It is a card like any other now.
- **One change that needs a look no longer holds up the others.** Saves on other cards went to the waiting list until you had decided; they go straight to the board now.

## 0.34.4

What you type is kept whole, or you're told why not. Nothing to set.

- **Nothing you type is cut without a word.** A new card's title, summary and stream, a comment and a won't-do reason used to lose their end when they were too long. The board refuses them now and says how long the text is and how long it may be, as it already did for an edit: "comment is too long: 2140 characters, the board keeps 2000". The fields no longer stop at the limit, because that cut the end off a paste.
- **Your text stays when a save is refused.** The Next line on the board closed and showed the old text again. It stays open with what you typed, and the reason is under it. The card form, New Card, comments and won't-do keep their text too, also without JavaScript: the page that says "Not Saved" has the form on it again, filled in.
- **New Card stays open when the card is refused.** It closed, and took the reason and your text out of sight. On a phone, the reason a card's form wasn't saved is right under the form; it was above the title.
- **A page no longer reloads under what you're writing.** Shortly after sending changes that had waited, it reloaded even if you had begun a new card in that moment.
- **When somebody else changed the card first,** the form says so and keeps your text; save again to use yours. A comment that went with such a save is no longer lost.
- **A change the board refused after you were offline** can be corrected and sent again from the list of waiting changes.
- **Sharing a page with a long title keeps all of it.** The card's title is shortened, with "…", and the description has the whole title, text and address.
- **Filtering on a phone no longer opens an empty column** when another has cards. The first one with cards opens. The column you last picked is still remembered.
- **The header stays on one line** in a window 1100 to 1500 pixels wide. A Roundup is named "Dec 21 – 27" there (the browser tab has the whole period), a card's page no longer repeats the title, and a long name ends in "…".
- **Due looks like the other fields.** It was a white box in light mode.
- **Escape in the Rooms menu keeps your place on the keyboard.** It goes back to the button that opened the menu. Before, the next Tab started at the top of the page.
- vaultkit 0.44.3 → 0.44.4.

## 0.34.3

Your text is never shortened by saving it. Nothing to set.

- **Tapping a card's next step no longer cuts it.** A card shows the start of a long next step, and the field you edit it in started from that start: tap the line (or Edit next… in the ⋯ menu), tap away, and the rest was gone. The field holds the whole text now, and closing it unchanged saves nothing.
- **A text over the limit is refused, not cut.** The board keeps 500 characters of a next step or summary, 300 of what a card waits on and 120 of a title, stream or goal. An edit over that was cut without a word; it's a 422 that says how long the text is and how long it may be, and the fields stop at the limit.
- **Saving a card leaves its other long texts alone.** A summary or next step written longer in the note itself stays whole when you change something else.
- The base image is pinned to its current digest.

## 0.34.2

Small fixes on a phone. Nothing to set.

- **A raw file no longer traps you in the installed app.** A card's `json`, the blog kit's files, Roundup's Markdown and the footer's `json` opened as plain text with no way back. The app hands them to the share sheet now, or downloads them. A browser tab opens them as before.
- **Back is a quiet arrow** in the installed app, as in Kura and Niwa. It was a solid blue block.
- **Typing no longer zooms the page.** Every field is 16px on a touch screen, the description box too: iOS zooms in on anything smaller.
- **Easier to tap.** A card's ⋯ and a sheet's × answer to a finger over 44px. They look the same.
- **Roundup's switch is two rows on a phone**: Day to Year, then Previous, Next and Markdown. Next used to wrap away from Previous.
- **Posts** says "mark the card published." in one sentence, on a computer too, and Archive and Won't do… are the same height on a card.
- **The Rooms menu has room for a finger.** Its rows are 44px high, Sign Out stands apart from Settings, and the menu scrolls when the screen is too low for it, as on a phone on its side.
- vaultkit 0.44.2 → 0.44.3. After the update, an open page shows "New Version · Reload" once.

## 0.34.1

Pages you read offline. Nothing to set.

- **A slow connection no longer shows "Offline".** A page you hadn't opened before showed the offline page when it took longer than 2.5 seconds, as when a phone's VPN is waking up. Konbini waits for it now, and says "Offline" only when the connection fails.
- **A deleted card doesn't stay readable offline.** Once its address has answered "Not Found", the copy on that device goes.
- **Try Again** on the offline page opens the page you asked for. It went to the home page.
- vaultkit 0.44.1 → 0.44.2. After the update, an open page shows "New Version · Reload" once.

## 0.34.0

What the board accepts, and what it keeps as it was. A few inputs that used to pass are now refused.

- **Titles in any script.** A new card's title with letters outside a-z gets a slug of its own (part of the title's hash, `trip-1a2b3c4d`) instead of sharing `card` with every other one, and accents fold (`Café` is `cafe`). Very long titles, and titles that look like a sync tool's conflict copy, make a note the board reads. Cards that exist keep their slugs.
- **A note keeps its line endings.** A CRLF note stays CRLF, so an edit changes only its own lines. A note that isn't UTF-8 is refused with a reason (422).
- **Stricter fields** (422 otherwise): `due` is `YYYY-MM-DD` and a real day, `rank` is a number, and a code fence in a description closes with the characters that opened it.
- **An order keeps going.** `POST /api/order` still orders the other cards when one can't be changed. That one is in `skipped`, with the reason in a new `failed` field. A column that isn't one changes nothing (422).
- **The card form can't overwrite a change that lands while it saves:** it compares and saves in one step.
- **A log line can't pass for the board's own event.** `POST /api/cards/<slug>/events` refuses the types the board and the garden write (`create`, `move`, `edit`, `topic_created`, `publish`, `unpublish`, `garden`, `suggest`, `unsuggest`) with 422.
- **A `client_id` used again on another card is a new note.** It counts as a retry only for the same kind of change on the same card.
- **Conflict markers never reach a commit,** whatever the note is called. A note that isn't UTF-8 no longer stops the export.
- **One heavy note can't keep a page waiting.** A note full of unclosed brackets no longer stalls the calendar, the Now page, roundups or the writing kit, and a description that takes too much work to render is shown as it was written.
- **While sign-in is down, only a browser gets in on your Tailscale login.** A room token or an app gets a 503 until it can be checked; it used to pass as you. An app's id sent in the old shared cookie counts as the app, not as you.
- **`AGENTS.override` is refused** as a new card's name, like `AGENTS` (422).
- **Fewer edits are refused.** A key written twice in a note's frontmatter is left once instead of giving a 422, and quoted keys and empty frontmatter work.
- **Links that carry a sign-in stay here.** With `KANBAN_ARCHIVE=wayback`, a link with a `user:pass@` or a parameter named like a token, key, secret, password or signature is never sent to the Wayback Machine.
- **A note's file name stays on one log line,** whatever characters are in it.
- **vaultkit 0.43.1 → 0.44.1.** It needs Python 3.11 or later, as Konbini's docs already say; the image has 3.13. It works with Python-Markdown 3.11 to 3.11.4.

## 0.33.2

Security fixes for what the board writes. Update if anyone but you can write to your vault or your board.

- **One bad note can't stop the board.** A note whose frontmatter can't be read, whatever is wrong with it, is skipped, logged and listed in `/api/status` (`sync.broken`). The rest is indexed and every page answers. A card whose frontmatter uses YAML aliases is skipped the same way.
- **The board never writes a note it can't read.** Every new or edited note is parsed before it is saved, and refused (422) if it wouldn't read back as meant. A title that looks like a date but isn't one is quoted. Replacing a summary of several paragraphs replaces all of it.
- **No card is named after an AI agent's instructions.** `CLAUDE`, `CLAUDE.local`, `AGENTS` and `GEMINI` are refused as a new card's name (422).
- **Agent names in any language.** `X-Agent` is read as UTF-8, and characters a note can't hold are dropped, so a create that answers 201 always has its card.
- **No write follows a symbolic link**, in the event log, `.gitattributes` or a replay. Konbini sets `core.symlinks=false` in its clone when it starts; clone with `git clone -c core.symlinks=false`. If the event log is a link, changes are refused (503) until it's a file again.
- **With Nogon sign-in, only a signed-in browser is you.** A new `area/*` lane, or a tag created by confirming it, takes a browser sign-in, or your Tailscale login while sign-in is down. A room token or an app keeps everything else, `new_topics` included. One that names no agent, or calls itself `web`, is recorded as `token` or `app`.
- **Events say how the caller got in:** a new `via` field (`nogon`, `token`, `app`, `tailscale`, …). Older events don't have it.

## 0.33.1

- The example address in `KANBAN_TRUSTED_PROXIES` errors and in the settings docs is a documentation address (`192.0.2.10/32`).
- vaultkit 0.43.0 → 0.43.1: the same in its own address errors.

## 0.33.0

Copy about your task, and nothing on the page that doesn't carry something (the owner's picks from a UI review, 2026-12-06).

- **Empty columns are quiet.** An empty column no longer says "No cards" (8 or more per board); it's drawn dashed and keeps its status stripe. A lane with no cards at all says "No cards in this lane" once.
- **No hint repeats its control.** The search page's "type in the field above" and Capture's "saves a link as a Backlog card" are gone, and "A stream is a project" is said once, on Streams. Capture's button reads Add to Backlog.
- **Plain words.** "Depends on" instead of `dependsOn`, "your saved pages" instead of Nogon on a card page, "changes that aren't on a card" on Now, a live agent's badge names the agent and what it's doing, the writing kit's buttons read Write Post, and Settings says you stay signed in.
- **Example placeholders.** The card forms show example values ("Fix the porch light") instead of instructions; Description has none.
- **Chips that say something.** A Done card hides its priority, and a topic tag that repeats its lane (or the area chip beside it) is left out.
- **The calendar's weekdays** read Mon, Tue, with no uppercase or letter-spacing.
- **The weekly review's hints** say what puts a card in each section ("In WIP or Ready without a next step"), not what to do. `/api/review`'s `hint` carries the new text.
- **vaultkit 0.43.0:** the footer's status dot shows only when the board is stale or down, and "Part of Machiya" links to the project's site. From 0.42: Settings opens at its top, and the old `histerauth` module is gone (Konbini didn't use it).
- The dev image's Python base re-pinned to today's digest.

## 0.32.1

The card page on a desktop browser (the owner, 2026-12-04: "doesn't look great").

- **Two columns from 1100px.** The card, its moves, the description and the edit form on the left; the facts (Waits for, Updated, Writing kit, Note…), tags, repos and history on the right. The right column stays under the header while you scroll the form.
- **Uses the window.** The page takes the header's width (up to 1680px) instead of 900px, and the blocks in each column line up: the form is as wide as its column, not 640px.
- **Fields fit.** The Summary shows the whole line where there's room, the Description box is wider and taller, and Area, Priority and Due are one size.
- Under 1100px it's one column as before, and the form now spans it. Phones are unchanged. Same fields, same order, same conflict check.
- The Python base re-pinned to today's digest.

## 0.32.0

Stage 3 of the Now page: who is working right now, live from the workshop bus (the owner, 2026-11-21).

- **Agents Now** at the top of the Now page: each agent that is working or waiting on you, its state, its card (or "no card" when it names none, or one this board doesn't have), its note and for how long. Waiting on you comes first.
- **`GET /api/now` fills `live`**: `{agent, state, since, note, card, card_known}` per live agent. A working card's `live` lists the agents on it, and a live agent makes its card working like a claim ("Working now (agent)").
- **A live card wears the claim badge** ("agent now") on the board, the Now page, the review, search, streams and the card page. `/api/cards` keeps the stored claims.
- **Settings:** `KANBAN_BUS_URL` turns it on (unset: no strip, `live: []`, nothing else changes). `KANBAN_BUS_IDENTITY` (default `konbini`) and `KANBAN_BUS_NKEY_FILE` name the read-only identity and its seed; `KANBAN_BUS_AGENTS_FILE` (default `/repos/workshop/agents.yaml`) names the agents to ask for: agents.yaml's agent and lead identities.
- **Read-only and never in the way:** every 5 seconds, in a background thread with short timeouts, one DIRECT.GET (`last_by_subj`) on `KV_presence` per agent, replies on `_INBOX.<identity>`. Konbini publishes nothing and needs no consumer. Pages and the API read the last good snapshot; after 20 seconds without one, the strip says it can't reach the bus.
- **No session links:** a presence value's `session_url` is dropped as it is read, never kept, logged, shown or returned.
- The image adds nats-py 2.17.0 and nkeys 0.2.1 (with PyNaCl, cffi and pycparser; about 7 MB).

## 0.31.0

Stage 2 of the Now page: set a card's repos (the owner, 2026-11-21).

- **`PATCH /api/cards/<slug>` takes `repos`**: a list of names, or one string of names separated by commas. Each is 1-100 letters, digits, `.`, `_` or `-`; a URL counts as its last part with `.git` dropped. Names are deduplicated without regard to case, keeping the first spelling. A bad name refuses the write (422, the names in `repos`). The board writes the `repos:` block list as a frontmatter line edit and removes a legacy `repo:` line in the same write; `[]` or `""` removes both. Logged as an edit with `changes.repos: [old, new]`. Saving the list the note already has is no write; saving the list a `repo:` line gave moves it to `repos:`.
- **The card page has Repos**: a chip per repo with a remove button, a box to add names or URLs, and Confirm when the list only comes from `repo:`. They post to `/p/<slug>/repos` (same-origin, like the tag chips) and apply to the card as it is now.
- **`pm repos <slug> a,b`** sets them, `pm repos <slug> -` clears them, and `pm repos <slug>` lists them.
- The merge after a pull treats `repos:` as a list the board writes, like `dependsOn`.

## 0.30.0

Hister is now Nogon: the rename's stage 3 (the owner, 2026-11-19: rename everything Machiya calls Hister). Konbini reads only the new names now.

- **Old settings stop the board at start.** `KANBAN_HISTER_URL`, `KANBAN_HISTER_PUBLIC`, `KANBAN_HISTER_SAVE`, `KANBAN_HISTER_TOKEN_FILE` and `KANBAN_HISTER_USERS` are no longer read. Set on its own, an old name stops the board with a message naming the new one. Set beside its `KANBAN_NOGON_*` twin, it is ignored and noted once in the log. `KANBAN_AUTH=hister` stops the board too: use `KANBAN_AUTH=nogon`.
- **Status:** `/api/status` and the link stats report `nogon` only. The `hister` twin is gone.
- **Calls to Nogon** send `Origin: nogon://` (Nogon v0.22 and later). The bundled CLI is installed as `nogon` and gets the owner's token as `NOGON__APP__ACCESS_TOKEN` only. Its error texts say "nogon unreachable", "nogon index", "nogon token file".
- **Settings:** signed in by the Nogon cookie, Account still shows who you are and the Sign Out row.
- **Kept:** the link store's stored `private_backend` value stays `hister`, and its column names stay (stored names stay); a stored `nogon` reads the same.
- vaultkit 0.40.0 → 0.41.0: the sign-in is `nogonauth`, the room id is `nogon` (a saved `hister` still reads as `nogon`), and the old names refuse to start.

## 0.29.1

- **No Card Yet leaves out the triage agent's rows.** A change-log row whose change text starts with the robot emoji (🤖, after any leading whitespace) no longer shows on the Now page or in `uncarded` on `GET /api/now`, since incidents already track those rows; the per-host counts follow. Working on is unchanged: such a row that links a card still counts as that card's activity.

## 0.29.0

- **Now shows real work.** Working on lists the cards with something in the last 7 days, newest first, each with the latest thing that happened and when: commits on the card's repos, board moves and notes, claims, change-log rows (`Systems/Change Logs/`) that link the card, and the card's Log rows. The line comes from the latest day, and on that day from the first of those that has one. Any column counts, so a card in Ready that got work shows too.
- **Quiet WIP** folds under Working on: WIP cards with nothing in the 7 days, oldest first, with when they last saw activity.
- **No Card Yet** lists the change-log rows from the 7 days that link no card, by host. Read-only: the page never proposes a card.
- **`GET /api/now`**: `days`, `since`, `working`, `quiet`, `uncarded` and `live` (empty until the bus's presence comes in). The rule is `NOW_DAYS = 7` in `app/common.py`, counted in the board's days (`TZ`); the weekly review's `STALE_DAYS` stays 14.
- A card's repos are read from `repos:` (a list, or names separated by commas), else `repo:`. `/api/cards` rows carry the merged list as `repos`. A repo's commits come from its checkout under `KANBAN_REPOS` when there is one, else from the "Recent commits" lines of its note in the vault (`<name>.git.md`).

## 0.28.1

- vaultkit 0.38.0 → 0.40.0: an extra room in the Rooms menu can say what it is (`MACHIYA_EXTRA_ROOMS`' sixth field, e.g. "agents", owner 2026-11-20).

## 0.28.0

- **Hister is now Nogon** (the owner, 2026-11-19: rename everything Machiya calls Hister; this first stage was made by the Machiya lead this once). What a person reads says Nogon: "Pages I've read … From Nogon", "search Nogon for …", a link's "Nogon's copy", and the writing kit's "from Nogon".
- **Both names work.** `KANBAN_NOGON_URL`, `KANBAN_NOGON_PUBLIC`, `KANBAN_NOGON_SAVE`, `KANBAN_NOGON_TOKEN_FILE` and `KANBAN_NOGON_USERS` are read first. The `KANBAN_HISTER_*` names still work, each logged once, until the rename's last stage; a `KANBAN_NOGON_*` that is set wins, even when empty. `KANBAN_AUTH=nogon` is the same as `hister`. A link's stored copy named `nogon` is read like `hister` (still written as `hister`).
- `/api/status` and the link stats report Nogon as `nogon`, and as `hister` too until the last stage.
- The image's `hister` command is now Nogon v0.22.0's CLI (`ghcr.io/asciimoo/nogon`, `NOGON_VERSION` in app/Dockerfile), matching the Nogon server. Same flags (`-u`, `index --label`). It gets the token as `NOGON__APP__ACCESS_TOKEN` and `HISTER__APP__ACCESS_TOKEN`.
- vaultkit 0.35.3 → 0.38.0; the Python base re-pinned to today's digest.

## 0.27.4

- The link checker handles a link with a non-ASCII character in it (a "…" where a note cut the address short, or an international host name): the address is percent-encoded, and the host converted to punycode, once before any request. It used to fail with "'ascii' codec can't encode character" and the link was never checked; now it is checked, and shows dead if it is dead.

## 0.27.3

- The Now page and the weekly review match the board's dimensions: each section is a box like a lane (the same padding, heading size and count pill), so a card is as wide as on the board; card titles are 14 px/600 on both; and "Weekly Review" is a button the size of Filters, still a link to the review.

## 0.27.2

- The header stays on one row at laptop widths on pages with a subtitle (Weekly review, a month, a roundup's period) now that it holds the New Card button: the subtitle is cut with an ellipsis sooner, and the search field gives up to 30 px between 1280 and 1320 px.

## 0.27.1

- vaultkit 0.35.3. The phone tab bar wears the header's frost, and the app's icon artwork is the same size in it as in the other Machiya apps, kept a rounded tile.

## 0.27.0

- vaultkit 0.35.1: one search field (44 px, 16 px text, on the card color) and one tab bar across the Machiya apps. The first tab is the app itself, its icon and name, linking to the board.
- Phone tabs: Konbini, Now, New, Roundup, Rooms. New opens the same New Card dialog as the button on wide screens, which the header no longer shows on phones. Review left the tab bar: the Now page links it (Weekly Review, at the top); Now stays lit on the review.

## 0.26.3

- vaultkit 0.34.1. On an iPhone, the installed app's header drops its name row: the search box starts below the status bar's blur, and New Card sits beside it. On an inner page the Back button stays, at the left of the box.

## 0.26.2

- vaultkit 0.33.1. On iOS the installed app's header contents start 12 px lower, not 24.

## 0.26.1

- vaultkit 0.33.0. The see-through status bar is back: pages carry `apple-mobile-web-app-status-bar-style` (black-translucent, or default for the Day theme). In the installed app the header is plain frost to the top edge with no fade, and on iOS its contents start 24 px lower so iOS 26's edge blur stays off the names. The theme color is the page's background.

## 0.26.0

- vaultkit 0.32.2. Every link to Settings, the gear and the "(Done Cards)" link included, opens Settings as a sheet over the page: ✕ Cancel, the title, ✓ Save. Changes show at once and are kept only on Save; Cancel, Esc and the backdrop put things back, and a board option the server draws (Card Style, Done Cards, Group By) reloads the page after Save. On phones the sheet is full screen, and the header and tab bar hide while any dialog is open, New Card included.
- The board's own keys (n, j, k, 1 to 5) and its live reload leave an open dialog alone.
- In the installed app the header is frosted again, its top fading out of the status bar's color; the 24 px drop under the status bar is gone.

## 0.25.1

- vaultkit 0.31.5. On phones only one tab of the bar is lit at a time: while the Rooms sheet is open, only Rooms is lit and the page's own tab goes plain.

## 0.25.0

- New Card is a button in the top bar, right after the last tab, in the room's color. It opens a small dialog (a sheet over the bottom on phones) with a title and an area; "More" holds the summary, stream, priority and description. The press of `n` opens it too. It starts on the board's Area filter, else the area you used last. The form no longer takes room on the board page, and every page has the button.

## 0.24.3

- vaultkit 0.31.4. From 1100 px wide the header's search field is narrower, 38 px tall with 15 px text, and has one focus ring; on a page too short to fill the window, the footer sits at the window's bottom.

## 0.24.2

- vaultkit 0.31.1. Refreshing a page, plain or hard, now applies a waiting new version, as the "New Version · Reload" button does; before, the notice came back after every refresh. 0.24.1 (the one-row header) was tagged but never deployed; 0.24.2 includes it.

## 0.24.1

- vaultkit 0.31.0. From 1100 px wide the header is one row: the brand and tabs on the left, then the search field, then the Rooms menu, your name and the settings gear. The field's width depends only on the window, so it and the icons sit at the same place in every Machiya app. Below 1100 px and on phones nothing changes.

## 0.24.0

- vaultkit 0.30.1. From 1100 px wide the search field sits in the top bar between the tabs and the icons; below that, and on phones, it stays a row under the bar. The page's stats and alert row is passed to the header (`below=`) instead of being spliced into its markup, and the header's height comes from the shared `--hdr-h`, so the sticky Backlog to Done row sits right under it at every width.

## 0.23.2

- The New Card form is the first thing on the board page, above the Group By and Area menus and the filters. The Backlog to Done row stays just above the lanes.

## 0.23.1

- On a phone, swiping a row of pills sideways (the column tabs, the Area pills) to see the rest of it no longer also switches the column. The swipe that changes the column now counts only when it starts over the lanes, not on a control (a row of pills, the Group By switch, the New Card form, the filters).

## 0.23.0

- Each area has its own color on the board: its Area pill and its lane heading, where every one was the room's pink. A lane group by stream or family gets colors the same way. A name's color is its place in the sorted list of all the names, so none share one until the palette (nine colors, the column colors last) is used up.
- The Backlog, Ready, WIP, Blocked and Done totals are a row under the New Card form, over the lanes, instead of in the header. The row still sticks under the header while the lanes scroll.

## 0.22.0

- An agent that can write may create a new `topic/*` tag by naming it in a new `new_topics` field (names without the `topic/` prefix) on `POST /api/cards` or `PATCH /api/cards/<slug>`: no `confirm_new_tags` and no `areas` grant needed. The caller passes it only after the owner said yes, so each tag made this way is logged on the card as a `topic_created` event (tag, actor, agent) and shows in its history. A name the card doesn't use makes nothing, a name that already exists is a no-op, a malformed name or list is a 422, and everything else is as before: a new `area/*` and a new topic that isn't listed are still refused. An older Konbini ignores the field.

## 0.21.0

- A swimlane's heading counts its cards by state, one small number per state in the column's colour (Backlog, Ready, WIP, Blocked, Done; a state with no cards is left out), instead of one total. Hover or screen readers give the number with the state's name.
- Swimlanes can be dragged by their heading (a long press on a touch screen) to put the ones you want to see first at the top. The order is saved in the browser, like which lanes are collapsed; a lane it doesn't know yet follows the others.
- The collapse/expand arrow is larger, with a 32 px target.

## 0.20.6

- The board page's sticky header lines its Backlog, Ready, WIP, Blocked and Done totals up over their columns, so the column you are looking at is named while you scroll through the lanes. The headings inside the lanes are hidden on wide screens (phones keep theirs and the column tabs).

## 0.20.5

- Base images re-pinned to the current digests (security fixes in the base layers).

## 0.20.4

- A note is written through a temporary file made for that write (created exclusively, beside the note, with the note's permissions) and renamed over it. Before, the temporary name was fixed (`<note>.md.kanban-tmp`), so a symlink planted at that name in the vault would have sent a board write outside it. A failed write leaves no temporary file, and the export never commits a leftover one.

## 0.20.3

- vaultkit 0.29.0, the sign-in hardening: with `KANBAN_AUTH=hister` and its Tailscale fallback, the Tailscale login header is believed only from a peer in `KANBAN_TRUSTED_PROXIES` (the board passes the connection's address to vaultkit; it already dropped the header from other peers). A note's HTML keeps a `class` attribute only when every class is on vaultkit's allow-list (fenced code's `language-*` is, so diagrams and code render as before).

## 0.20.2

- vaultkit 0.28.0: frontmatter is parsed with LibYAML, the vault index is built aside and swapped in whole, and notes are read incrementally. Importing a 600-card, 3,000-note vault takes 1.1 s instead of 2.0 s; pages answer as fast as before.
- The importer keeps what it made of each note that hasn't changed and, like vaultkit, reads again a file that changed within the last two seconds (the clock that stamps files ticks in milliseconds), and the board's own cache of parsed notes is gone now that vaultkit has one.

## 0.20.1

- Each release is built for amd64 and arm64 by a GitHub Actions workflow and published as `ghcr.io/machiya-kobo/konbini:<version>`, signed with cosign (keyless); the workflow builds only a tag signed by a release key. The install guide says how to use and verify it.
- The images' base images (`python:3.13-slim` and the Hister CLI stage) are pinned by digest, so a rebuild gets the image that was tested.

## 0.20.0

- **Cards are tinted by their column** instead of carrying a stripe: a fill and an outline in the status colour (Backlog slate, Ready blue, WIP orange, Blocked red, Done green). The column headings keep their colour.
- **Settings → Card Style:** Tint (the default), Solid, Left Bar (the old stripe) and None, as Shiori's Result Style. It follows you to your other devices when signed in.
- vaultkit 0.27.5: every accent can tint; the tint is mixed so that every text on it stays readable.

## 0.19.1

- A pill under the pointer fills with 24% of its colour, its text and outline in a darker shade of it that stays readable on that fill in every theme (vaultkit 0.27.4).

## 0.19.0

Round two of Shiori's look (vaultkit 0.27.3):
- **Cards.** A card is the shared result card: a step above the page, 14px corners, the small shadow, with the status stripe on its left edge. Now, Review, Search and the stream pages list them in `.cards`.
- **View switches are neutral.** Group By, the Plan pages (Streams, Goals, Timeline), the Timeline's range and Group By, Posts' Show, the review's section jumps and the calendar and roundup rows are a `.segmented` control: a sunken track with the chosen option raised, never coloured. Area and the phone's column tabs are what the board shows, so they stay coloured filter pills.
- **Headings in Title Case,** as written: lanes, columns, the sections of Now and Review. The header's current page is a raised pill, without an underline.
- A pill under the pointer lifts onto a raised surface (vaultkit 0.27.3).

Faster, on a vault of 600 cards, 3,000 notes and 30,000 events (median, before → after): Posts 16.4 s → 0.27 s, Review 2.8 s → 93 ms, Timeline 1.5 s → 84 ms, Calendar 1.5 s → 121 ms, Archived 0.40 s → 24 ms, the first page after a start 1.6 s → 41 ms, the first change after one 2.0 s → 0.13 s, start-up 2.8 s → 1.8 s. On a 107-card vault: Posts 4.3 s → 72 ms, a writing kit 106 → 13 ms. Why:
- Events had no index, so each card's events scanned the whole table: Review, Timeline, Calendar, Archived and Posts asked for them once per card. Indexed (the table is migrated when the board starts), and Review asks only for blocked and done cards.
- A note is read and parsed once per change of the file, not once per page: the importer, the timeline, the vault index, the kits and the link checker share it, so a change re-reads the notes that changed, not the vault, and the importer no longer parses every note's YAML twice.
- Posts built a kit per finished card, each running a `git log` for its note, re-reading every change log and loading every card: one `git log` per commit, the logs parsed once, the cards loaded once. The vault index no longer runs a `git log` over the whole history that only Niwa reads.
- Pages are gzipped for a client that accepts it (the 600-card board: 624 KB → 55 KB; `/api/cards` 539 KB → 50 KB), a cached file once. The vault index is built at start-up, once at a time.
- Memory: 360 requests and 60 writes grew the process by 25 MB before and by none now.

## 0.18.2

- Hovering a pill or link chip thickens its outline instead of filling it (vaultkit 0.26.3: the light fill pulled some themes' text under 4.5:1).
- The README and install guide are tighter: one link row (Machiya, Quickstart, Install, Settings, then Access, Vault layout, pm, License), the Quickstart pins `markdown` 3.11+, "More ways to run it" and "Docs" are gone (the install guide and the link row cover them), and the License section has the wording the Machiya apps share.
- The image runs as `USER 1000:1000` by itself, not only when the compose file says so.

## 0.18.1

- The room's icons (`/static/icons/*` and `/favicon.ico`) answer before the gate in every access mode, so a browser has its tab icon on the sign-in page and before anyone has signed in. They hold no board data.
- Hister calls (which carry the access token) no longer follow a redirect: it is an error, so the token goes to Hister and nowhere else.
- The board's log lines no longer include a request's query string (search terms and filters).
- A test (`tests/test_private_names.py`, from the Machiya repository) keeps private host, account and people's names out of the repository; it reads its list from outside the repository and skips without it.

## 0.18.0

Shiori's look, shared with every Machiya app (the style guide, vaultkit 0.26.2):
- **Filter pills.** Group By (Area, Stream (Project), Family) and Area are pills above the board, with counts, always visible (also on a phone); the current one is filled. The phone's column tabs, the Plan nav, the review's section jumps, Posts' Show row, the Timeline's range and Group By, and the calendar's and roundup's month and period rows are the same pills. Topic, machine, claimed, effort and stream stay selects in the filter form: they have too many values for a row.
- **Chips.** Priorities, statuses, due dates, claims and counts are the shared state chips, outlined in their colour; a stream, a goal, an active filter, and the card page's Kura, Obsidian and Niwa links are link chips; topics are neutral tags.
- **Icons.** The browser tab uses `konbini-small.svg` (the icon with the fine detail dropped, so it reads at 16 px) and `konbini.ico` (16, 32 and 48 px from it); `/favicon.ico` answers with it too. The home-screen, manifest and header icons are the full drawing, as before.

## 0.17.0

- **`KANBAN_TRUSTED_PROXIES`** (addresses or CIDRs, comma-separated): an identity header (`Tailscale-User-Login` and Tailscale's others, `Remote-User`, `KANBAN_AUTH_HEADER`) counts only on a connection from one of them. From any other peer it is dropped before the board reads it, so the request is anonymous. Without it a peer on the same network as the board could claim to be anyone.
- **Breaking:** a mode that believes the header (`KANBAN_AUTH=tailscale` or `header`, or `hister` with its `tailscale` fallback) on a bind that isn't loopback now refuses to start without `KANBAN_TRUSTED_PROXIES`. Bind `127.0.0.1` behind `tailscale serve`, name the proxy (a sidecar's address, like `192.0.2.10/32`), or set `KANBAN_AUTH_FALLBACK=none` in hister mode. `0.0.0.0/0` trusts every peer, which is what an unset setting meant before.

## 0.16.0

Adding, editing and closing cards:
- **Descriptions.** A card has a description: the text under its note's title, up to the next heading. The card page shows it, and the New Card form, the card form, the API (`description`) and `pm` write it. Kits use it as the overview. This is the one part of a note's body the board writes (it can't contain headings, and everything below it is left alone); if you and the board both change it between two pulls, the board keeps yours.
- **One card page.** The read-only table and the form that repeated it are one page. Title, Summary, Description, Stream, Area, Priority, Next and Due are up front; Waiting on, Depends on, Goal (and Post and Post URL, once a card is finished) sit under More. "Add note" is Comment. Area changes a card's swimlane to one that exists.
- **Closing out.** Archive and Won't do (with an optional reason) are on the card page and in the phone sheet, offline too. A closed card shows how it was closed and can be moved back to a column. Cards closed as won't do stay out of Posts. `pm archive` and `pm drop`.
- **New Card details.** Summary, Stream, Priority and Description when you add a card, right on the board.
- **Projects.** A stream is a project, and the pages say so: Group By offers Stream (Project) in Settings and the filter bar, and a stream's chip links to its page.
- API, all additive: `GET /api/cards/<slug>` has `description`; `PATCH` takes `description`, `area`, and `outcome: "wontdo"` with `reason` when archiving; `POST /api/cards` takes `description` and `stream`. `pm describe`, `pm area` and `--description` and `--stream` on `pm new`.
- Fixes: a multi-line field no longer looks "changed since you opened this page" when a browser posts its line breaks as CRLF.

## 0.15.5

- Machine change logs kept as monthly notes (`Systems/Change Logs/<host> YYYY-MM.md`, with `host:` in the frontmatter) are named after the machine, not the month note, in roundups, the calendar, the digest (one entry per host per day) and a writing kit's machine changes. The older one-note-per-host tables work as before, and a host note's list of links to its months adds nothing.
- A writing kit no longer lists a whole machine's change log for a card whose repository is named after that machine.

## 0.15.4

- vaultkit 0.25.2: code in a writing kit and the search page's field use the readable text colour for raised backgrounds, from the shared stylesheet (Konbini's own override is gone).

## 0.15.3

- Readable in every theme: all text on the board's pages now has at least 4.5:1 contrast in all ten palettes, light and dark (vaultkit 0.25's panel shades on lanes, chips, forms, the action sheet and the calendar). The Backlog column, P3 and "stale" use the muted text colour; stream, goal and dependency chips keep their colour in the text and border; finished cards' titles and out-of-month calendar days are no longer faded.
- About says "License".

## 0.15.2

- vaultkit 0.24: the footer's status line, the phone tab bar's labels and the Settings groups' text are easier to read (at least 4.5:1 contrast in every theme and mode).

## 0.15.1

- A note or a new card sent from the offline queue carries its own id (`client_id`), and the board keeps it with the event: a retry after an answer that got lost (the change reached the board, the phone never heard back) no longer adds the note or the card twice. The card form, `POST /api/cards` and `POST /api/cards/<slug>/events` accept the optional `client_id`; the event it makes carries it.
- A name clash on a new card made offline is shown instead of being taken for your own card.
- A send from the queue that never finishes gives up after 20 seconds and is tried again later, instead of holding up the rest.
- The queue also sends as soon as the board answers its regular check, in case the browser misses going online.
- A new card in the projects area no longer gets its `area/projects` tag twice.

## 0.15.0

Changes made offline wait on the device and are sent when the board can be reached again, in the installed app and the browser:
- Moves (the sheet, the keys, drag and drop, the column buttons), field edits, notes and new cards that can't reach the board are kept on this device (IndexedDB), shown on the page at once and marked "waiting"; a badge says how many wait.
- They are sent in order on the next load, when the browser goes online, when the tab comes back, and from the service worker where Background Sync exists. A new card shows as a stand-in until the board has it; changes to it follow under its real name.
- Each carries what it was based on, so a card somebody changed meanwhile isn't overwritten: the badge's sheet shows yours and the board's, with Keep Mine or Use the Board's. A deleted card or a refused change is shown until dismissed. A signed-out browser keeps them until you sign in again. Nothing about your sign-in is stored with them.
- Tag changes still need the board (a new tag asks first).
- The card form now refuses a column move based on a column the card has left (`o_board`), like its other fields.
- Fix: pressing Enter in a card's inline Next field saved it twice.

## 0.14.0

Settings in the same order as every Machiya app (vaultkit 0.23):
- Appearance first (Theme, Mode, Text Size, with Use This Device's Size right under it), then Board, Rooms, Account, About.
- Offline Copies moved into Board (it was the only row left in This Device, which is gone); it stays on this device. Group By and Done Cards are unchanged.
- No setting, key or cookie changed; only placement and names (Shared is now Appearance, Appearance is now Mode).
- vaultkit 0.23 also shortens the shared Settings, offline and About copy.

## 0.13.2

- Shorter page copy: the Settings notes (Board, This Device, Account), the Posts, Capture, Archived and Dependencies intros, the Streams and Goals empty states, and a few tooltips say only what you need. No change in behaviour. The `/share?url=…&title=…` link for an iOS Shortcut is in the README now.

## 0.13.1

- Pull to refresh in the installed app moves the page content with your finger (it springs back when let go early, holds with a spinner while it reloads); the header and tab bar stay put, and dragging a card still just drags the card (vaultkit 0.22.1).

## 0.13.0

vaultkit 0.22 (the sweep's shared fixes):

- Sign-in with `KANBAN_AUTH=hister` keeps a cookie of its own for this board: `__Host-machiya_sso_konbini`, host-only, set by the board from a one-time code the helper sends back to `/machiya/callback` (so no other site on the domain can plant or read it, and a session copied to another room is refused). Headless callers (`pm`, scripts) send a room token (`Authorization: Bearer mht_…`) that opens only the rooms it names. `KANBAN_AUTH_ACCEPT_ORIGINS` lists other origins whose room sessions this board also accepts (the hosted Shiori pages).
- `pm`: `KANBAN_TOKEN_FILE` holds a room token, sent to Konbini and to Niwa's API (never to another host, never over plain http except to this machine, no redirect followed while it is sent).
- No script from a note can run through the shared code any more (symlinks are skipped and never written through; notes are written only through `safe_path`); every answer carries `nosniff`, framing and referrer rules; the link checker vets the address of each connection when it opens, redirects included.
- Needs Python-Markdown 3.11 or later (older ones can be driven out of memory by one note). The image pins `markdown==3.11` and `pyyaml==6.0.3`.
- Menus close on the back button and pull-to-refresh works in the installed app.

## 0.12.1

Fixes from the stack's security sweep (October 2026):

- A link such as `/garden/x%0D%0ASet-Cookie:…` could inject a response header (a cookie planted for the whole tailnet domain): a control character in an address is now a 400, no response header can carry one, and the garden redirect encodes its path.
- One card's text could stop the board's git export for good: a newline in a title or summary could write a bare `=======` line. Titles and summaries are one line of plain text now, a card always gets a usable file name, and a note that still has a conflict marker is held out of a commit while everything else is exported.
- The card form saves only the fields you changed and refuses one that somebody else changed meanwhile (it used to write back every field it was drawn with, undoing an agent's edits); the note is written after the update was accepted, and only on a card that exists. Drag and drop leaves a card alone that was moved meanwhile.
- Bad input (a non-numeric `limit`, years like 9999, a list of the wrong type, a title over 255 bytes, `minutes: 1e999`) is an answer, and anything unexpected is a JSON 500, instead of a dropped connection.
- The link checker only calls public addresses (it resolves every name and checks each redirect, IPv6 included), and the private network is never reached from a link in a note.
- SVG answers are sandboxed and every answer carries `nosniff`; `repo:` and `post_url:` are links only when they are http(s).
- A merge a replay had to drop is shown on the board, comments are written under the writer lock.
- `pm` (and the dotfiles wrapper) send the Hister token only to the board, never over plain http (except to this machine), never follow a redirect while sending it, and default to https.

## 0.12.0

- Settings follow the signed-in person (vaultkit 0.21): with `KANBAN_AUTH=hister` and the helper, Theme, Appearance, Text Size, which apps the Rooms menu shows, and Konbini's own Group By and Done Cards are kept in your account and follow you to every app and device. A fresh browser is drawn in your theme from its first page. `/settings` starts with a Shared section (where they are kept now), then Board, This Device (Use This Device's Size, Offline Copies), Account and About.
- `/api/prefs` answers `{"v", "rev", "prefs", "updated"}` and accepts only the schema's keys (docs/contracts/prefs.md).
- OpenBSD starts: vaultkit no longer needs `hashlib.scrypt` at import (only the built-in password sign-in does).

## 0.11.12

- Hister queries leave out code documents (`-metadata.source:code`, from the coming code search): a repo, README or issue is never shown as a page you read or a saved copy.

## 0.11.11

- `MACHIYA_SSO_COOKIE` names the Hister sign-in cookie (default `machiya_sso`, unchanged), so a second stack on the same domain (the dev stack) can use its own (vaultkit 0.20.0).

## 0.11.10

- The Rooms menu's Machiya row reads "Machiya · home": the stack's front door; its status page moved to /status (vaultkit 0.19.1).

## 0.11.9

- `KANBAN_AUTH=hister`: Hister's sign-in (through the hister-login helper) as the board's gate; when sign-in is unavailable the owner's tailnet login still gets in, with a banner; the owner's events keep their actor; `pm` sends `KANBAN_TOKEN_FILE` as a Bearer token (vaultkit 0.19.0). Off by default; `tailscale` is unchanged.

## 0.11.8

- `KANBAN_HISTER_TOKEN_FILE`: the owner's Hister token, sent as `X-Access-Token` on every call to Hister (and to the `hister` command's environment, never its arguments), for the coming Hister sign-in. Unset sends nothing, as before.

## 0.11.7

- A "Machiya · status" row in the Rooms menu and a link from the footer's "Part of Machiya" to the stack's status page; `GET /api/changelog` serves this changelog for its recent deploys, and `/api/health` names the vendored vaultkit (vaultkit 0.18.0).

## 0.11.6

- A search pill under the header on every page, at every width, as Shiori's: results appear as you type, Escape or the X puts the page back, and on a phone a magnifier submits (vaultkit 0.17.2). The Search tab and nav link are gone; the tab bar has its old tabs again.

## 0.11.5

- In the installed app on an iPhone the header's logo and title sit lower, clear of the band under the status bar that iOS draws soft; the phone header is pinned again (vaultkit 0.16.8).

## 0.11.4

- On a phone the header scrolls with the page instead of staying pinned (vaultkit 0.16.7): the installed app on iOS drew a pinned header soft. The Rooms menu's text meets AA contrast in every theme.

## 0.11.3

- On a phone the tabs are Board, Now, Search and Roundup (then Rooms): Search is third, as in every room; Review is a button at the top of Now. On a wide screen Search is the third nav link.
- No search field in the header at any width, and the header is solid on a phone (vaultkit 0.16.4): the installed app on iOS drew the header's blur over its own title.

## 0.11.2

- The phone tab bar is more see-through, frosted glass like Shiori's (vaultkit 0.16.1). 0.11.1 was tagged but never deployed.

## 0.11.1

- On a phone the tab bar is a floating pill like Shiori's (vaultkit 0.16.0): it fits five tabs on any phone, the current tab sits on a raised pill, and it follows the light or dark variant as Shiori does.

## 0.11.0

### Security

- `KANBAN_AUTH=open` answers only requests whose `Host` is an IP address, `localhost`, `KANBAN_BOARD_URL`'s host or a
  name in the new `KANBAN_ALLOWED_HOSTS` (case, port and a trailing dot don't matter); others get 403. A web page that
  pointed its own name at the board's machine (DNS rebinding) could read and change the board, since its `Origin`
  and `Host` agree. If other rooms call Konbini by a name (`http://konbini:8081` in the reference compose), list it in
  `KANBAN_ALLOWED_HOSTS`.
- After a form post and from the `/theme` fallback, the board redirects back to the `Referer`'s path only when it is
  on this site: `//host`, `/\host` and paths with control characters (a tab between the slashes, for example) used to
  send the browser to another site; they now go to the card or to `/`.
- API writes (`/api/…`) from anything but the board's own pages must send `X-Agent` and no `Origin` or `Referer`, as
  machiya-mcp, Niwa and `tools/pm` already do. Before, another site's page could post a form or plain text to the API
  while the owner browsed it, and the write went through under the owner's login (CSRF). A cross-site `Origin` or
  `Referer` (including `Origin: null`), or a write naming no caller, now gets 403.
- No GET changes the board: `/p/<slug>/tags?remove=` removed a tag on a plain link, so an `<img>` on any page could
  do it while the owner browsed. The card page's form already posts; the GET route is gone.
- **Identity** (Machiya's identity plan, phase 4; vaultkit v0.10.0): with `MACHIYA_IDENTITY_FILE`, Konbini asks the
  identity file who is calling (a token, a Tailscale login or tagged node, a trusted proxy header, a session) instead
  of `KANBAN_TAILNET_USERS`, and what they may do: the `konbini` grant `read` for pages and read APIs, `write` for
  card edits, comments, claims and the board's forms, `areas` for new `area/*` lanes and new tags. `areas` replaces
  the old test for the owner's powers (a same-origin request without `X-Agent`), which any client the gate admitted
  could pass by sending the right headers. No proof or a bad one is 401, a missing grant 403. An event's `actor` is
  the principal's name; `X-Agent` stays a label. New settings: `KANBAN_AUTH=header` with `KANBAN_AUTH_HEADER`,
  `KANBAN_BIND_BEHIND_PROXY`, `KANBAN_ACCEPT_APP_CAPS`. Without the file nothing changes.
- **A note's HTML never runs** (vaultkit 0.13): the writing kit's page quoted the note (its overview, code, Log rows
  and links) as python-markdown rendered it, so a `<script>`, an `onerror` or a `javascript:` link in a note ran on
  the kit page. It goes through vaultkit's sanitizer now. Every page also carries vaultkit's security headers (a
  Content-Security-Policy allowing only the board's own scripts, `nosniff`, a same-origin `Referer`); the board's
  markup has no inline handler left.

### Added

- **Sign-in, pairing and preferences** (the identity plan's phase 6; vaultkit v0.11.0): with the identity file,
  `KANBAN_SIGNIN=1` turns on the built-in sign-in (`GET/POST /signin`, a session cookie; a browser's 401 page links
  to it) and `POST /signout` (Settings → Account → Sign Out). `POST /api/pair` trades a pairing code from the CLI
  for a Shiori device token. `GET/PUT /api/prefs` keeps each principal's preferences in `prefs.sqlite3` next to
  `KANBAN_DB`. The sign-in, sign-out and preference checks accept `KANBAN_BOARD_URL`'s origin; over plain http, set
  it to the board's `http://` address. Pairing and token-made preference changes need no `X-Agent`. Without the
  identity file sign-in and pairing are 404; preferences (vaultkit 0.12) are the person the old gate let in.
- The header shows who is signed in (identity file), and Settings has an Account section for them.
- The installed app: shortcuts (Board, Now, Review, New Card), a category, and sharing a page to Konbini opens the
  Capture form prefilled (the share target is a GET; the POST one was refused by the same-origin rule).
- An empty column says "No cards"; on a phone the column tabs fade at the right edge, a hint that they scroll.

### Changed

- vaultkit 0.13: the shared 401, 404 and offline pages, "Title - Konbini" titles, the status bar follows the theme.
- The icon files are `konbini-*`; the old `kanban-*` addresses answer 301. The browser keeps the board's own choices
  under `konbini.*` (the old `kanban.*` values move over once).
- A write made offline (a card move, an edit, a new card) stays on the page and says it wasn't saved, instead of the
  browser's error page or an alert. The card sheet links Niwa only when it is configured and the note is published,
  adds View in Kura, and says Open in Obsidian like the card page.

### Fixed

- With the identity file, `/api/status` and `/api/health` give their details (Hister's address, sync and Hister
  error texts) to the owner only; others with `read` get `ok`, `version`, `head`, `cards`, `auth` and `error`.
- A write with an unreadable `Content-Length` answers 400, one with a body over 1 MiB 413 (the body is read and
  dropped first, so the client sees the answer), and an API write whose JSON body is not an object 400; each used to
  drop the connection or wait for bytes that never came.
- A claim with a `minutes` that is not a whole number, and an edit to a card whose note's frontmatter stopped being
  valid YAML since the board indexed it (a phone edit, say), answer 422 instead of dropping the connection.
- The listener drops a client that stalls for 30 seconds mid-request (or doesn't read the answer), so stalled
  connections no longer hold a thread each for good.
- The card page's tag form (`POST /p/<slug>/tags`) adds and removes tags again: it reached the card's own form
  handler, which saw no fields and changed nothing.

## 0.10.2

### Added

- A Quickstart in the README: Konbini on its own with a sample vault (podman or docker; natively on Debian, Ubuntu,
  OpenBSD, FreeBSD and NetBSD) and as part of the Machiya stack, with what you should see at each step.
- `sample-vault/` and `tools/demo-vault`: a small invented vault (ten cards across every column, three streams, two
  goals) and the script that turns it into a git repository.
- `tools/quickstart-test` runs the README's Quickstart commands from a fresh checkout and checks their output;
  `tools/screenshots` makes the pictures in the README from the sample vault.

### Fixed

- A table alias written `[[Note\|alias]]` now links to the note (it used to stay plain text), so a card's and a note's
  link and backlink counts can rise slightly.
- A callout without a title no longer swallows the line after it.

## 0.10.1

### Fixed

- `pm` explains an HTTP 405 from the board as "no such write endpoint" and points at `KANBAN_URL`; `pm --help` shows
  the command list and the settings it reads.
- Documentation and comments describe what the code does: the card rule, the cold-archive map format, the pm
  commands and the settings.

## 0.10.0

### Added

- **`tools/pm`**: a one-file command line for a board (Python 3, standard library only): list and show cards, create
  them, move, set the next action, block, log, tag, set dependencies, workstream, goal and due date, claim, the weekly
  review, roundups and writing kits. It reads `KANBAN_URL` (default `http://127.0.0.1:8081`) and `KANBAN_AGENT`;
  `pm suggest` needs `NIWA_URL` and is off without it. See "The pm command line" in the README.

## 0.9.0

### Defaults (set these for the other behaviour)

- `KANBAN_REPO_SUBDIR` is empty, so the notes are read from the repository root. If your notes live in a folder, set
  `KANBAN_REPO_SUBDIR` to it (and, in stack mode, name the same folder in `KANBAN_REPO_SPARSE`).
- `KANBAN_BLOG_PERMALINK` is `/{year}/{slug}/`: the path of a post's page under `KANBAN_BLOG_URL`, which the writing
  kits link to. Set it to your blog's pattern (for example `/blog/{year}/{slug}/`).

### Added

- `KANBAN_BLOG_PERMALINK`. The README documents the blog layout the kits expect (`_posts/` files, optional
  `tag/<tag>.md` pages), the file format behind `KANBAN_LIVESYNC_STATUS`, the `MACHIYA_SOURCE_URL` and
  `MACHIYA_COOKIE_DOMAIN` settings, the dated-table and status-block formats the calendar, roundups and kits read,
  and an introduction to the Machiya services.

## 0.8.0

The first numbered release. Konbini is a project board built from a git repository of Markdown notes with YAML
frontmatter (an Obsidian vault works as it is): a kanban board, a weekly review, dependencies, workstreams, goals and
due dates, a timeline and calendar, search, and writing kits.

### Defaults (set these for the other behaviour)

- `KANBAN_ARCHIVE` is `none`: the link checker visits the links in cards' notes to see if they are alive, and never
  contacts the Wayback Machine. Set `KANBAN_ARCHIVE=wayback` to also ask it for snapshots and save them (any other
  value counts as `none` and logs a warning).
- `KANBAN_HISTER_SAVE` is off: with `KANBAN_HISTER_URL` set, Konbini shows Hister's existing copy of a link
  (a read-only lookup). Set `KANBAN_HISTER_SAVE=1` (or `on`, `true`) to index live links Hister does not have yet.
- The calendar, roundups and writing kits leave out the board's own `board: ` commits and merges. Add more commit
  subject prefixes with `KANBAN_SKIP_COMMITS` (everywhere) and `KANBAN_CALENDAR_SKIP_COMMITS` (calendar and roundups
  only), comma-separated and case-insensitive.
- The writing kits map a card's topics and area onto a blog's tags and categories through `.board/kit.json` in the
  repository: `tag_synonyms`, `area_category`, `default_category`, `ignore_tags` and `ignore_categories`. Without the
  file the kit uses the blog's own tags and categories.
- The New-card form offers the repository's `area/*` tags; a repository with none yet gets a text box for its first
  lane (confirmed on submit).

### Added

- `GET /healthz`: open, answers `ok`, independent of `KANBAN_AUTH`; the container image has a `HEALTHCHECK` that uses
  it. `/api/status` stays behind the identity check and reports `version`; Settings → About shows it.
- `KANBAN_REPO_SUBDIR`, `KANBAN_EXPORT_IDLE`, `KANBAN_EXPORT_MAX`, `KANBAN_PULL_SECONDS`, `KANBAN_VERIFY_SECONDS`,
  `KANBAN_WIP_LIMITS`, `KANBAN_SKIP_COMMITS`, `KANBAN_CALENDAR_SKIP_COMMITS`, `KANBAN_ARCHIVE`, `KANBAN_HISTER_SAVE`;
  the README table lists every setting. `MACHIYA_SOURCE_URL` (from the shared vaultkit) adds a "Source code" link to
  the footer and About; it is unset by default.
- A repository with no commits or no `origin` starts quietly and keeps its commits local, with one plain line in the
  log.
- README sections for a standalone install, the vault layout and every setting; `CONTRIBUTING.md`, `SECURITY.md`.

### Behaviour

- The board writes the field names `status`, `waiting` and a `priority` word, and no `status/*` tags. Notes that
  still use the old names (`board`, `blocked_by`, `date`, integer `priority`, `status/*` tags) are not read; they are
  listed under `legacy_names` in `/api/status`. The API keeps `board`, `blocked_by`, an integer `priority` and an
  old-style `status` on cards and accepts the old names as input, so `/api/cards` consumers are unaffected.
- The writing kit's related notes are sorted, so their order is stable.

### Also in this line

Board with drag and drop, claims and an event history; frontmatter-line edits batched into git commits with a pull,
rebase and replay that never stashes; weekly review with per-area WIP limits; dependencies, workstreams, goals and due
dates, with a timeline, calendar and roundups; one search field; link-rot checking; writing kits; an installable web
app with an offline page; `tailscale` or `open` access modes; native installs with `--env-file`.
