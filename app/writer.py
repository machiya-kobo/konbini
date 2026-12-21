"""Board writes: edit note frontmatter in the board's clone, log events,
and export to git in batches.

Every write changes only frontmatter lines of the card's note (never the
body) in the board's own clone of the vault repo, appends one JSON line
to .board/events/YYYY-MM.jsonl, and refreshes that card in the SQLite
index. The worker commits pending changes as the configured author (KANBAN_GIT_AUTHOR_NAME) once
writes have been idle for EXPORT_IDLE seconds (or EXPORT_MAX after the
first), then fetches, rebases its commits onto origin and pushes. It never
stashes: pulls wait until pending writes are committed. When the rebase
conflicts (someone edited the same frontmatter lines), the board replays its
own changes key by key onto the fresh upstream text (see replay), and it
refuses to commit a file with git conflict markers. Everything the board
knows is in the notes and .board/, so `app.py rebuild` recreates it from a
fresh clone.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata

import yaml

from vaultkit.notes import read_file, safe_path
from store import (note_front, read_front, tags_of, COLUMNS, CONFLICT_RE, FRONT_RE, GIT_SCOPE, PHONE_CONFLICT, PRIORITY_NAMES,
                   PRIORITY_WORDS, VAULT, parse_note, rank_of, repo_name)

EXPORT_IDLE = int(os.environ.get("KANBAN_EXPORT_IDLE", "120"))
EXPORT_MAX = int(os.environ.get("KANBAN_EXPORT_MAX", "900"))
PULL_SECONDS = int(os.environ.get("KANBAN_PULL_SECONDS", "60"))
VERIFY_SECONDS = int(os.environ.get("KANBAN_VERIFY_SECONDS", "3600"))
# Who the board's git commits are by (KANBAN_GIT_AUTHOR_NAME / _EMAIL).
AUTHOR = (os.environ.get("KANBAN_GIT_AUTHOR_NAME", "").strip() or "konbini",
          os.environ.get("KANBAN_GIT_AUTHOR_EMAIL", "").strip() or "konbini@localhost")

SCALARS = ("board", "next", "blocked_by", "priority", "summary", "title", "rank", "updated", "post", "post_url")
POST_STATES = ("none", "idea", "outlined", "drafting", "published", "skipped")
TAG_RE = re.compile(r"^[a-z]+/[A-Za-z0-9][A-Za-z0-9._-]*\Z")
TOPIC_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}\Z")


NAMED = "named"     # check_tags' `areas` for a caller that may create only what it names in new_topics


def new_topic_tags(fields):
    """The topic/* tags a write may create (the `new_topics` field: names without the prefix) -> a set of tags."""
    names = fields.get("new_topics")
    if names is None:
        return set()
    if not isinstance(names, list) or len(names) > 20 or not all(isinstance(n, str) for n in names):
        raise WriteError(422, "new_topics must be a list of topic names (without topic/)")
    names = [n.strip().replace("topic/", "", 1) for n in names]
    bad = [n for n in names if not TOPIC_NAME_RE.match(n)]
    if bad:
        raise WriteError(422, "malformed topic name(s): lower-case letters, digits, . _ -, up to 40", tags=bad)
    return {"topic/" + n for n in names}
LISTS = ("dependsOn", "repos")  # list fields the board writes (block lists: quoted links, repo names)
MAX_REPOS = 50


def repo_list(value):
    """`repos` from the API or the card page (a list, or one string of names separated by commas) -> the names to write:
    each a repo name or URL as store.repo_name reads it (1-100 of [A-Za-z0-9._-], a URL's last segment, .git dropped),
    deduplicated case-insensitively with the first spelling kept. 422 for anything else."""
    if value is None:
        value = []
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, list) and all(isinstance(x, str) for x in value):
        items = value
    else:
        raise WriteError(422, "repos must be a list of repo names, or names separated by commas")
    out, seen, bad = [], set(), []
    for item in items:
        if not item.strip():
            continue
        name = repo_name(item)
        if name in ("", ".", ".."):
            bad.append(item.strip()[:120])
        elif name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    if bad:
        raise WriteError(422, "a repo name is 1-100 letters, digits, . _ or - (or a URL ending in one)", repos=bad[:20])
    if len(out) > MAX_REPOS:
        raise WriteError(422, "at most %d repos" % MAX_REPOS)
    return out


# Event types only the board writes (Niwa reads the garden's from the same log): a caller's note can't claim one, or the
# history, the calendar and the roundups would show something that never happened.
BOARD_EVENTS = ("create", "move", "edit", "topic_created", "publish", "unpublish", "garden", "suggest", "unsuggest")


def note_type(value):
    """The type of a caller's own event: "comment" unless it names another that isn't the board's."""
    etype = one_line(value, 20) or "comment"
    if plain_name(etype) in BOARD_EVENTS:
        raise WriteError(422, "the board writes %s events itself; send a comment" % etype)
    return etype


CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}\Z")


def client_id(value):
    """A change's own id from a client that may send it twice (the outbox, retrying after a lost answer), or ""."""
    value = str(value or "").strip()
    return value if CLIENT_ID_RE.match(value) else ""


CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


NOT_TEXT = re.compile("[\ud800-\udfff\ufffe\uffff]")      # no characters: neither YAML nor UTF-8 can hold them


def one_line(value, limit):
    """Text for a title or a summary: control characters and every kind of line break collapse to single spaces, what
    isn't a character is dropped, then the first `limit` characters."""
    return " ".join(CONTROL_CHARS.sub(" ", NOT_TEXT.sub("", str(value or ""))).split())[:limit].strip()


def plain_name(text):
    """A name to compare by: no case, no compatibility forms, nothing invisible."""
    text = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) not in ("Cf", "Mn"))
    return text.strip().casefold()


def nameless(label):
    """Whether a label names nobody: none, or the board's own words for its pages and for a script ("web", "api"),
    however they are typed. A caller with a token can't take them."""
    return plain_name(label) in ("", "web", "api")


def agent_label(header):
    """X-Agent as the board records it: one line, at most 80 characters. A header arrives as bytes read as Latin-1; one
    that is valid UTF-8 (a name in any language) is read as that, and anything else stays as it came."""
    header = header or ""
    try:
        header = header.encode("latin-1").decode("utf-8")
    except UnicodeError:
        pass
    return one_line(header, 80)


def new_slug(name):
    """A new card's slug. Accents fold (é is e); a name with other letters or digits outside a-z and 0-9, which the slug
    has no room for, gets eight characters of the name's hash, so two such names never share a slug and the same name
    always gives the same one. Only for new cards: one that exists keeps the slug slugify() or its `project:` gives it."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if unicodedata.category(c) != "Mn")
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    if slug and not any(c.isalnum() and not c.isascii() for c in plain):
        return slug
    return "%s-%s" % (slug or "card", hashlib.sha256(unicodedata.normalize("NFC", name).encode("utf-8")).hexdigest()[:8])


def file_name(title):
    """A title as a note's file name (without .md), or "": no character a file system or a wikilink trips over, not the
    name a sync tool gives a conflict copy (which is never read as a note), and at most 200 bytes, since a name can be
    255 and most scripts take three a letter."""
    name = re.sub(r'[\\/:*?"<>|#^\[\]]', "", title).strip().lstrip(".")[:100]
    while PHONE_CONFLICT in name:
        name = name.replace(PHONE_CONFLICT, " " + PHONE_CONFLICT.strip(" (") + " ")
    return name.encode("utf-8")[:200].decode("utf-8", "ignore").strip()


# Files AI agents read as their instructions wherever they lie: never a card's note, or its text would be orders to them.
AGENT_FILES = ("claude", "claude.local", "agents", "gemini")


def agent_file(name):
    """Whether <name>.md is one of those, on any file system: some ignore case, or characters nobody sees."""
    return plain_name(name) in AGENT_FILES


class WriteError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


# -- the description: the lead of a note's body ------------------------------------------------------------------
# A card's description is the text under the note's title heading, up to the next heading of any level (or, in a
# note with no title heading, the text before the first heading). It is the one part of the body the board writes;
# everything below it is the note's, and stays as it is. A leading "> Stub created by Konbini" line (the old stubs)
# is not part of it.

HEADING_RE = re.compile(r"^#{1,6}[ \t]+\S")
FENCE_RE = re.compile(r"^(`{3,}(?=[^`]*$)|~{3,})(.*)$")      # a run of ` with another later in the line is inline code


def in_fence(fence, line):
    """The code fence that is open after this line ("" for none), given the one open before it. Only the same characters,
    at least as many and nothing after them, close a fence."""
    m = FENCE_RE.match(line)
    if not m:
        return fence
    if not fence:
        return m.group(1)
    return "" if m.group(1).startswith(fence) and not m.group(2).strip() else fence


STUB_RE = re.compile(r"^>[ \t]*Stub created by Konbini\.[^\n]*$", re.M)
DESCRIPTION_MAX = 20000


def lead_span(text):
    """(start, end, titled) character offsets of the description in a whole note: `start` just after the title
    heading's line (or at the body's start when there is none), `end` where the next heading starts (or the end of
    the text); `titled` is whether a title heading precedes it."""
    m = FRONT_RE.match(text)
    pos = m.end() if m else 0
    start, titled, fence = pos, False, ""
    first = True
    for line in text[pos:].splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        was, fence = fence, in_fence(fence, bare)
        if not was and not fence and HEADING_RE.match(bare):
            if first and bare.startswith("# ") and not titled:
                titled, start = True, pos + len(line)
                pos += len(line)
                first = False
                continue
            return start, pos, titled
        if bare.strip():
            first = False
        pos += len(line)
    return start, pos, titled


def lead_of(text):
    """The description in a whole note, trimmed: "" when there isn't one."""
    start, end, _ = lead_span(text)
    return STUB_RE.sub("", text[start:end].replace("\r\n", "\n")).strip()


def clean_description(value):
    """A description as the board will write it: text, bounded. A line git would read as a merge conflict (a bare
    =======, or one starting <<<<<<< or >>>>>>>) is indented one space, so pasted text always saves."""
    if value is not None and not isinstance(value, str):
        raise WriteError(422, "description must be text")
    text = CONTROL_CHARS.sub(lambda m: m.group(0) if m.group(0) in "\n\t" else " ", NOT_TEXT.sub("", value or "").replace("\r\n", "\n").replace("\r", "\n")).strip()
    if len(text) > DESCRIPTION_MAX:
        raise WriteError(422, "the description is too long (%d characters at most)" % DESCRIPTION_MAX)
    return CONFLICT_RE.sub(lambda m: " " + m.group(0), text)


def set_lead(text, description):
    """The whole note with its description replaced (inserted under the title heading when there is none). Raises
    a 422 when the text can't be read back as written: a heading would start a new section, an open code fence would
    swallow the rest of the note."""
    start, end, titled = lead_span(text)
    tail = text[end:]
    block = ("\n" if titled else "") + description + "\n" if description else ("\n" if titled and tail.strip() else "")
    if tail.strip() and description:
        block += "\n"
    out = text[:start] + block.replace("\n", line_ending(text)) + tail
    fence = ""
    for line in description.split("\n"):
        fence = in_fence(fence, line)
    if fence or lead_of(out) != description:
        raise WriteError(422, "a description can't have headings (a line starting with #) or an unclosed code fence")
    return out


# -- frontmatter line editing ---------------------------------------------

# What a double-quoted YAML string can't hold as it is (or folds, for the exotic line breaks): written as an escape.
YAML_ESCAPE = re.compile("[\x7f-\x9f\u2028\u2029\ud800-\udfff\ufeff\ufffe\uffff]")


def quoted(text):
    """Text as a double-quoted YAML scalar (a JSON string is one)."""
    return YAML_ESCAPE.sub(lambda m: "\\u%04x" % ord(m.group(0)), json.dumps(text, ensure_ascii=False))


def reads_as(source, want):
    """Whether a line of YAML loads as exactly `want`; whatever the parser raises is a no."""
    try:
        got = yaml.safe_load(source)
        return type(got) is type(want) and got == want
    except Exception:       # not only YAMLError: a day that doesn't exist is a ValueError
        return False


def is_date(text):
    """YYYY-MM-DD, and a day the calendar has."""
    try:
        return bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text)) and bool(datetime.date.fromisoformat(text))
    except ValueError:
        return False


def scalar_text(value):
    return value.isoformat() if isinstance(value, datetime.date) else str(value)


def yaml_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    text = scalar_text(value)
    if is_date(text):
        return text  # YAML date, like every note's date: field
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _./()+-]*", text) and not text.endswith(" ") and reads_as("k: " + text, {"k": text}):
        return text
    return quoted(text)


def list_item(value):
    """One block-list entry: a plain name (a repo) as it is when YAML reads it back as that same text, else quoted
    (dependsOn's links, and names YAML would read as a number, a date or a boolean)."""
    text = str(value)
    if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", text) and reads_as("- " + text, [text]):
        return text
    return quoted(text)


def tag_item(tag):
    """A tag's line in the tags: list: as it is when it reads back the same, else quoted."""
    return tag if reads_as("- " + tag, [tag]) else quoted(tag)


def same(value, got):
    """Whether what a note's frontmatter holds (got) is what the board meant to write (value)."""
    if isinstance(value, list):
        return isinstance(got, list) and [str(x) for x in got] == [str(x) for x in value]
    if isinstance(value, (bool, int, float)):
        return type(got) is type(value) and got == value
    return isinstance(got, (str, datetime.date)) and scalar_text(got) == scalar_text(value)


def check_front(text, want, tags=None, before=None):
    """The last look at a note before it is written: its frontmatter parses, holds every value in `want` (None or "":
    the key is gone) and these tags, and, when `before` is the frontmatter it had, nothing else changed. A note that
    fails is refused (422), so it reaches neither the disk nor git. Returns the frontmatter."""
    fm, why = read_front(text)
    if fm is None:
        raise WriteError(422, "not saved: the note's %s" % (why or "frontmatter would be lost"))
    bad = [k for k, v in want.items() if not (k not in fm if v in (None, "", []) else same(v, fm.get(k)))]
    if tags is not None and tags_of(fm) != tags:
        bad.append("tags")
    if before is not None:
        mine = set(want) | ({"tags"} if tags is not None else set())
        bad += [str(k) for k in set(before) | set(fm)
                if k not in mine and (k not in fm or k not in before or repr(fm[k]) != repr(before[k]))]
    if bad:
        raise WriteError(422, "not saved: the note's frontmatter wouldn't read back as written (%s)" % ", ".join(sorted(bad)[:5]))
    return fm


def key_extent(lines, key):
    """(start, end) of a top-level key and its continuation lines: indented ones, list items, and the empty lines
    between them (a block scalar's paragraphs)."""
    for i, line in enumerate(lines):
        if re.match(r"^%s:(\s|$)" % re.escape(key), line):
            end = i + 1
            for j in range(i + 1, len(lines)):
                if lines[j].startswith((" ", "\t", "- ")) and lines[j].strip():
                    end = j + 1
                elif lines[j].strip():
                    break
            return i, end
    return None


def line_ending(text):
    """What ends the lines of a note: CRLF when every one does, else LF."""
    n = text.count("\n")
    return "\r\n" if n and text.count("\r\n") == n else "\n"


def edit_front(text, scalars=None, tags=None):
    m = FRONT_RE.match(text)
    if not m:
        raise WriteError(422, "note has no frontmatter")
    before = note_front(text)
    if before is None:
        raise WriteError(422, "the note's frontmatter is not valid YAML")
    eol = line_ending(m.group(0))
    lines = m.group(1).split(eol)
    for key, value in (scalars or {}).items():
        ext = key_extent(lines, key)
        if isinstance(value, list):
            new = ["%s:" % key] + ["  - %s" % list_item(v) for v in value] if value else []
        else:
            new = [] if value in (None, "") else ["%s: %s" % (key, yaml_scalar(value))]
        if ext:
            lines[ext[0]:ext[1]] = new
        elif new:
            lines.extend(new)
    if tags is not None:
        ext = key_extent(lines, "tags")
        block = ["tags:"] + ["  - %s" % tag_item(t) for t in tags]
        if ext:
            lines[ext[0]:ext[1]] = block
        else:
            lines[1:1] = block
    inner = eol.join(lines)
    start = m.start(1)
    out = text[:start] + inner + text[m.end(1):]
    check_front(out, scalars or {}, tags, before)
    return out


def note_tags(text):
    return [t for t in tags_of(note_front(text)) if t]


def merge_note(base, ours, theirs):
    """Three-way merge of a note the board edited (ours) with an upstream edit
    (theirs). The board writes frontmatter and the description (the lead of the body), so the rest of the body is
    always theirs; a key the board changed takes the board's value, every other key keeps upstream's, tags merge as
    add/remove sets, and the board's description edit is kept unless upstream changed the description too.
    Returns the merged text, or None if it can't be merged safely."""
    fb, fo, ft = note_front(base) or {}, note_front(ours), note_front(theirs)
    if fo is None or ft is None:
        return None
    scalars = {}
    for key in set(fb) | set(fo):
        if key == "tags" or fo.get(key) == fb.get(key) or fo.get(key) == ft.get(key):
            continue
        if key not in LISTS and (isinstance(fo.get(key), (list, dict)) or isinstance(ft.get(key), (list, dict))):
            return None  # the board writes no other lists; don't guess
        scalars[key] = fo.get(key)
    tb, to, tt = tags_of(fb), tags_of(fo), tags_of(ft)
    added = [t for t in to if t not in tb]
    removed = set(tb) - set(to)
    tags = [t for t in tt if t not in removed]
    tags += [t for t in added if t not in tags]
    try:
        merged = edit_front(theirs, scalars, tags if tags != tt else None)
        db, do, dt = lead_of(base), lead_of(ours), lead_of(theirs)
        if do != db and do != dt:
            if dt != db:
                return None             # both sides wrote the description: don't guess
            merged = set_lead(merged, do)
        return merged
    except WriteError:
        return None


def version_of(text):
    m = FRONT_RE.match(text)
    return hashlib.sha1((m.group(1) if m else "").encode()).hexdigest()[:12]


# -- symbolic links ---------------------------------------------------------
# Whoever can push to the vault can commit a link; the board never writes to one or through one.

def tree_links(listing):
    """The symbolic links (mode 120000) in `git ls-files -s -z` or `git ls-tree -r -z` output -> a set of paths."""
    return {entry.partition("\t")[2] for entry in listing.split("\0") if entry.startswith("120000 ")}


def under(rel, links):
    """Whether rel is one of the links, or lies below one."""
    parts = rel.split("/")
    return any("/".join(parts[:i]) in links for i in range(1, len(parts) + 1)) if links else False


def unquoted(name):
    """A path as `git diff` prints it: in double quotes, with C escapes, when it holds a quote, a backslash or a control
    character (core.quotePath=false leaves other scripts as they are)."""
    if len(name) < 2 or not (name.startswith('"') and name.endswith('"')):
        return name
    plain = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
    return re.sub(r"\\([0-7]{3}|.)", lambda m: chr(int(m.group(1), 8)) if len(m.group(1)) == 3 else plain.get(m.group(1), m.group(1)),
                  name[1:-1])


def events_file(now):
    return ".board/events/%s.jsonl" % now.strftime("%Y-%m")


# -- writer ---------------------------------------------------------------

class Writer:
    def __init__(self, store):
        self.store = store
        self.repo = store.repo
        self.lock = threading.RLock()
        self.pending = []           # [(slug, summary)] since the last commit
        self.first = self.last = 0.0
        self.last_pull = 0.0
        self.last_verify = time.time()
        self.error = ""
        self.drift = ""
        self._links = None          # the paths git has as symbolic links: see links()
        self.dropped = []           # [(time, text)]: board edits a replay couldn't merge (shown on the board for a day)

    # paths

    def full(self, rel):
        """The path of a note under the vault folder: relative, no `..`, and no symlink on the way (vaultkit.notes.safe_path),
        so a write never lands outside the vault or on a file a link points at."""
        try:
            path = safe_path(os.path.join(self.repo, VAULT), rel)
        except ValueError:
            raise WriteError(422, "that note path isn't allowed")
        if under(os.path.join(VAULT, rel), self.links()):
            raise WriteError(422, "that note is a symbolic link in git; the board doesn't write to it")
        return path

    def links(self):
        """The paths git has as symbolic links. With core.symlinks=false (plain_links) one is checked out as a small plain
        file, so asking the file system isn't enough: writing to it would commit a changed link."""
        if self._links is None:
            code, out = self.store._probe("ls-files", "-s", "-z")
            self._links = tree_links(out) if code == 0 else set()
        return self._links

    def plain_links(self):
        """core.symlinks=false for the board's clone: git checks a committed link out as a plain file from now on, so
        nothing the board reads or writes can lead outside it. Links already checked out stay, and are never followed."""
        if self.store._probe("config", "--get", "core.symlinks")[1].strip() != "false":
            self.store.git("config", "core.symlinks", "false")

    def repo_path(self, rel):
        """The path of one of the board's own files (.board/..., .gitattributes), or of a file a replay puts back: inside
        the clone, with no symbolic link on the way. 503 for one: somebody has to look at the repository."""
        path = os.path.realpath(self.repo)
        for part in rel.split("/"):
            path = os.path.join(path, part)
            if part in ("", ".", "..") or os.path.islink(path):
                raise WriteError(503, "%s is a symbolic link; the board doesn't write through it" % rel)
        if under(rel, self.links()):
            raise WriteError(503, "%s is a symbolic link; the board doesn't write through it" % rel)
        return path

    def append(self, rel, text):
        """Add text at the end of one of the board's own files, making it if need be."""
        path = self.repo_path(rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o666)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(text)

    def read(self, rel):
        """The note's text as it is on disk: its line endings too, so a note written on Windows stays that way."""
        try:
            with open(self.full(rel), encoding="utf-8", newline="") as f:
                return f.read()
        except UnicodeDecodeError:
            raise WriteError(422, "the note isn't UTF-8 text, so the board can't edit it")
        except FileNotFoundError:
            raise WriteError(409, "the note is gone", code="version_conflict")

    def write_file(self, rel, text):
        """Write a note by making a new file beside it and renaming it over the note. The new file's name is made for
        this write and created exclusively (O_EXCL), so a link planted at a predictable name can't send the write
        elsewhere; it keeps the note's permissions; a failed write leaves no stray file."""
        self.replace_file(self.full(rel), text)

    def replace_file(self, path, text, errors="strict"):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path)[:40] + ".", suffix=".kanban-tmp")
        try:
            try:
                shutil.copymode(path, tmp)
            except OSError:                             # a new note: the umask's default, not mkstemp's 0600
                umask = os.umask(0)
                os.umask(umask)
                os.chmod(tmp, 0o666 & ~umask)
            with os.fdopen(fd, "w", encoding="utf-8", errors=errors, newline="") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # events

    def check_events(self):
        """Before a change: its event can be written, so a note never changes without its history."""
        self.repo_path(events_file(datetime.datetime.now(datetime.timezone.utc)))

    def event(self, slug, etype, actor, agent, via="", **data):
        """One line in the log. `via` is how the caller proved who it is (token, app, nogon, tailscale, …): `agent` is
        only what it calls itself. Older events have none."""
        with self.lock:             # a line appended while a pull rebases or resets could be thrown away with the tree
            now = datetime.datetime.now(datetime.timezone.utc)
            ev = {"ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "card": slug, "type": etype,
                  "actor": actor, "agent": agent}
            ev.update({k: v for k, v in dict(via=via, **data).items() if v not in (None, "", [], {})})
            line = NOT_TEXT.sub("", json.dumps(ev, ensure_ascii=False))
            ev = json.loads(line)
            self.append(events_file(now), line + "\n")
            self.store.add_event(ev)
            return ev

    def touch(self, slug, summary):
        with self.lock:
            now = time.time()
            if not self.pending:
                self.first = now
            self.last = now
            self.pending.append((slug, summary))
            self.store.bump()

    # tags

    def check_tags(self, tags, confirm, agent, areas=None, new_topics=()):
        """New tags: a new area/* tag adds a swimlane and is the maintainer's. `areas` is the caller's konbini areas
        grant (Machiya's identity file): without it no new tag at all is created, confirmed or not. None (no identity
        file): the maintainer is the board's own web UI (`agent == "web"`), as before. NAMED (a Nogon sign-in board, a
        caller with a token): no new lane and no confirming a new tag, whatever its headers say; `new_topics` works.
        `new_topics` (new_topic_tags) is the one exception: a new topic/* the caller names there is created for any
        caller that can write, as the caller's statement that the owner said yes. Returns those tags that are new."""
        known = self.store.known_tags()
        bad = [t for t in tags if not TAG_RE.match(t)]
        if bad:
            raise WriteError(422, "malformed tag(s)", tags=bad)
        made = [t for t in dict.fromkeys(tags) if t not in known and t in new_topics]
        new = [t for t in tags if t not in known and t not in new_topics]
        new_areas = [t for t in new if t.startswith("area/")]
        if areas is False and new:
            raise WriteError(403, "new tags (and area/* swimlanes) need the konbini areas grant", tags=new)
        if new_areas and (areas == NAMED or areas is None and agent != "web"):
            raise WriteError(403, "new area/* tags add a swimlane; only a maintainer can create them in the web UI",
                             tags=new_areas)
        if areas == NAMED and new and confirm:
            raise WriteError(403, "a new tag needs you signed in to the board in a browser; an agent names a new topic/* in "
                             "new_topics", tags=new)
        if new and not confirm:
            raise WriteError(409, "unknown tag(s); ask the user, then " + ("name a new topic/* in new_topics" if areas == NAMED
                                                                           else "resend with confirm_new_tags: true"),
                             code="unknown_tag", tags=new)
        return made

    def topics_made(self, slug, made, actor, agent, via=""):
        """One topic_created event for each topic/* tag a write created through new_topics."""
        for tag in made:
            self.event(slug, "topic_created", actor, agent, via, tag=tag)

    # card updates

    def update(self, slug, fields, actor, agent, if_match=None, areas=None, via=""):
        with self.lock:
            card = self.store.card(slug)
            if not card:
                raise WriteError(404, "not found")
            self.check_events()
            text = self.read(card["path"])
            if note_front(text) is None:    # broken since it was indexed (a phone edit, say): yaml would raise below
                raise WriteError(422, "the note's frontmatter is not valid YAML")
            if if_match and if_match != version_of(text):
                raise WriteError(409, "card changed since you read it", code="version_conflict",
                                 version=version_of(text))
            if "publish" in fields:
                raise WriteError(403, "only a maintainer publishes to the garden, from the web UI")

            fields = dict(fields)
            for key in ("tags_add", "tags_remove"):
                value = fields.get(key)
                if value is not None and (not isinstance(value, list) or not all(isinstance(x, str) for x in value)):
                    raise WriteError(422, "%s must be a list of text" % key)
            if "waiting" in fields and "blocked_by" not in fields:      # API input aliases for the old names
                fields["blocked_by"] = fields.pop("waiting")
            if "status" in fields and "board" not in fields:
                fields["board"] = fields.pop("status")
            scalars, changes = {}, {}
            for key in ("next", "blocked_by", "summary", "title", "stream", "goal"):
                if key in fields:
                    scalars[key] = one_line(fields[key], {"title": 120, "summary": 500, "next": 500, "blocked_by": 300}.get(key, 120))
            if "title" in scalars and not scalars["title"]:
                raise WriteError(422, "title is required")
            area_change = None
            if "area" in fields:         # the swimlane: swap the card's area/* tag (an existing one, unless allowed to make lanes)
                want = str(fields.pop("area") or "").strip().replace("area/", "")
                have = card.get("area") or ""
                if want and want != have:
                    area_change = [have, want]
                    fields["tags_add"] = list(fields.get("tags_add") or []) + ["area/" + want]
                    if have and have != "projects" and "area/" + have in note_tags(text):
                        fields["tags_remove"] = list(fields.get("tags_remove") or []) + ["area/" + have]
            description = None
            if "description" in fields:
                description = clean_description(fields["description"])
            outcome, reason = "", ""
            if "outcome" in fields:      # how a card was closed: "wontdo" (archived without doing it), with an optional reason
                outcome = str(fields["outcome"] or "").strip().lower()
                if outcome not in ("", "wontdo"):
                    raise WriteError(422, "outcome must be wontdo")
                reason = one_line(fields.get("reason"), 300)
            if "due" in fields:
                due = str(fields["due"] or "").strip()
                if due and not is_date(due):
                    raise WriteError(422, "due must be a date, YYYY-MM-DD")
                scalars["due"] = due
            if "priority" in fields:
                pr = fields["priority"]
                pr = PRIORITY_WORDS.get(pr.strip().lower(), pr) if isinstance(pr, str) else pr
                if pr not in (None, "", 1, 2, 3, "1", "2", "3"):
                    raise WriteError(422, "priority must be high, normal or low (or 1, 2, 3)")
                scalars["priority"] = int(pr) if pr not in (None, "") else None
            if "rank" in fields:
                rank = fields["rank"]
                if rank not in (None, "") and rank_of(rank) is None:
                    raise WriteError(422, "rank must be a number")
                scalars["rank"] = rank
            if "dependsOn" in fields:
                links = self.dependency_links(fields["dependsOn"], card)
                old = card.get("dependsOn") or []
                new = [l[2:-2] for l in links]
                # compared by the card each name points to, so re-saving the form doesn't rewrite
                # [[Projects/X|x]] as [[X]]
                if [self.dep_key(n) for n in new] != [self.dep_key(n) for n in old]:
                    changes["dependsOn"] = [old, new]
                    scalars["dependsOn"] = links
            if "repos" in fields:
                # The note's repos, written as the `repos:` block list (the frontmatter schema), replacing a legacy
                # `repo:` in the same write; [] removes both. Written when the note would change, so confirming the
                # mapping a `repo:` line gave is a write (it moves to `repos:`), and saving the same list again isn't.
                repos = repo_list(fields["repos"])
                fm = note_front(text) or {}
                written = fm.get("repos")
                same = (isinstance(written, list) and [str(x) for x in written] == repos) if repos \
                    else written in (None, "", [])
                if not same or fm.get("repo") not in (None, ""):
                    changes["repos"] = [card.get("repos") or [], repos]
                    scalars["repos"] = repos or None
                    if "repo" in fm:
                        scalars["repo"] = None
            if "post" in fields:
                state = str(fields["post"] or "").strip().lower()
                if state not in POST_STATES:
                    raise WriteError(422, "post must be one of " + ", ".join(POST_STATES))
                scalars["post"] = None if state == "none" else state
            if "post_url" in fields:
                url = str(fields["post_url"] or "").strip()
                if url and not url.startswith(("http://", "https://")):
                    raise WriteError(422, "post_url must be an http(s) URL")
                scalars["post_url"] = url or None

            tags = note_tags(text)
            new_tags = list(tags)
            if area_change:
                changes["area"] = area_change
            if "board" in fields:
                col = str(fields["board"]).lower()
                if col not in COLUMNS:
                    raise WriteError(422, "board must be one of " + ", ".join(COLUMNS))
                if col != card["board"]:
                    changes["board"] = [card["board"], col]
                scalars["board"] = col
                today = datetime.date.today().isoformat()
                if col != card["board"]:
                    if col == "wip" and not card.get("started"):
                        scalars["started"] = today                    # first move to WIP
                    if col == "done":
                        scalars["completedDate"] = today
                    elif card.get("completedDate") and col not in ("done", "archived"):
                        scalars["completedDate"] = None               # reopened
                if col != "blocked" and "blocked_by" not in fields and card.get("blocked_by"):
                    scalars["blocked_by"] = None
            if outcome and not (changes.get("board") and changes["board"][1] == "archived"):
                raise WriteError(422, "wontdo applies when a card is archived")
            old_description = lead_of(text)
            if description is not None and description != old_description:
                changes["description"] = [old_description[:120], description[:120]]
            add = [t for t in fields.get("tags_add") or [] if t not in new_tags]
            remove = set(fields.get("tags_remove") or [])
            made = []
            if add:
                made = self.check_tags(add, fields.get("confirm_new_tags"), agent, areas, new_topic_tags(fields))
            new_tags = [t for t in new_tags if t not in remove] + add

            for key, value in scalars.items():
                old = card.get(key)
                if key in ("next", "blocked_by", "summary", "title", "priority", "post", "post_url", "stream", "goal", "due") \
                        and (old or None) != (value or None):
                    changes[key] = [old, value]
            if new_tags == tags and all(card.get(k) == v for k, v in scalars.items()
                                        if k in ("board", "rank")) and not (set(scalars) - {"board", "rank"}) \
                    and "description" not in changes:
                return card
            scalars["updated"] = datetime.date.today().isoformat()
            # Written under the new names (the Machiya frontmatter schema): status, waiting, priority as
            # a word. The card dict, the API and the events keep the old keys (board, blocked_by,
            # priority 1-3).
            out = dict(scalars)
            if "board" in out:
                out["status"] = out.pop("board")
            if "blocked_by" in out:
                out["waiting"] = out.pop("blocked_by")
            if out.get("priority"):
                out["priority"] = PRIORITY_NAMES[out["priority"]]
            text2 = edit_front(text, out, new_tags if new_tags != tags else None)
            if "description" in changes:
                text2 = set_lead(text2, description)
            if parse_note(text2, card["path"]) is None:     # its status: or type/project went meanwhile (an edit not indexed yet)
                raise WriteError(409, "this note isn't a card any more", code="version_conflict")
            self.write_file(card["path"], text2)
            card2 = self.reindex(card["path"], slug)

            etype = "move" if "board" in changes else "edit"
            ev_changes = dict(changes)
            if add or remove:
                ev_changes["tags"] = {"add": add, "remove": sorted(remove)}
            if ev_changes:
                self.event(slug, etype, actor, agent, via, changes=ev_changes, outcome=outcome, reason=reason)
            self.topics_made(slug, made, actor, agent, via)
            summary = ("%s->%s" % (slug, changes["board"][1])) if "board" in changes else slug
            if ev_changes or "rank" in fields:
                self.touch(slug, summary)
            return card2

    def dep_key(self, name):
        name = name.strip().lower()
        for c in self.store.cards():
            if name in (c["slug"].lower(), c["title"].lower(), c["path"][:-3].lower(),
                        c["path"].rsplit("/", 1)[-1][:-3].lower()) or name.split("/")[-1] == c["path"].rsplit("/", 1)[-1][:-3].lower():
                return c["slug"]
        return name

    def dependency_links(self, value, card):
        """dependsOn from the API or the form (a list, or names separated by commas): each name is a card's
        slug or title, or a note name; written as quoted wikilinks to the note's file name."""
        from deps import link_for
        names = value if isinstance(value, list) else str(value or "").split(",")
        cards = self.store.cards()
        by_key = {}
        for c in cards:
            by_key.setdefault(c["slug"].lower(), c)
            by_key.setdefault(c["title"].lower(), c)
        out = []
        for name in names:
            name = str(name).strip()
            m = re.fullmatch(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]", name)
            name = (m.group(1) if m else name).strip()
            if not name:
                continue
            dep = by_key.get(name.lower()) or by_key.get(name.split("/")[-1].lower())
            if dep and dep["slug"] == card["slug"]:
                raise WriteError(422, "a card can't depend on itself")
            link = link_for(dep) if dep else "[[%s]]" % name
            if link not in out:
                out.append(link)
        return out

    def order(self, slugs, column, actor, agent, areas=None, origin=None, via=""):
        """Set rank 10, 20, ... for cards in display order (drag and drop). origin: {slug: the column the page showed it in}:
        a card that is somewhere else now (moved by someone meanwhile) is left alone, so a stale drag can't move a done card
        back. A card that can't be changed (its note is broken, or gone) is skipped too, and the rest are still ordered.
        Returns (the slugs it skipped, {slug: why} for those that couldn't be changed)."""
        column = str(column or "").lower()
        if column and column not in COLUMNS:
            raise WriteError(422, "board must be one of " + ", ".join(COLUMNS))
        skipped, failed = [], {}
        with self.lock:
            self.check_events()
            for i, slug in enumerate(slugs):
                card = self.store.card(slug)
                if not card:
                    continue
                if origin and isinstance(origin.get(slug), str) and card["board"] != origin[slug]:
                    skipped.append(slug)
                    continue
                fields = {"rank": (i + 1) * 10}
                if column and card["board"] != column:
                    fields["board"] = column
                if card.get("rank") != fields["rank"] or "board" in fields:
                    try:
                        self.update(slug, fields, actor, agent, areas=areas, via=via)
                    except WriteError as err:
                        skipped.append(slug)
                        failed[slug] = err.message
        return skipped, failed

    def create(self, fields, actor, agent, areas=None, via=""):
        cid = client_id(fields.get("client_id"))
        with self.lock:
            if cid:                     # a retry of a create whose answer was lost (an outbox): the card it made
                done = self.store.event_by_client(cid, "create")
                if done and self.store.card(done["card"]):
                    return self.store.card(done["card"])
            self.check_events()
            # Text that ends up in a note is one line of plain text: a newline in a summary could write a bare "=======" (a
            # Markdown heading underline, and a git conflict marker to the export, which then refused every batch).
            for key in ("title", "summary", "area", "project", "stream"):
                if fields.get(key) is not None and not isinstance(fields.get(key), str):
                    raise WriteError(422, "%s must be text" % key)
            for key in ("topics", "machines"):
                value = fields.get(key)
                if value is not None and (not isinstance(value, list) or not all(isinstance(x, str) for x in value)):
                    raise WriteError(422, "%s must be a list of text" % key)
            title = one_line(fields.get("title"), 120)
            summary = one_line(fields.get("summary"), 500)
            stream = one_line(fields.get("stream"), 120)
            description = clean_description(fields.get("description")) or summary    # the lead; the summary when none is given
            fields = dict(fields, summary=summary)
            if not title:
                raise WriteError(422, "title is required")
            area = str(fields.get("area") or "").strip().replace("area/", "")
            if not area:
                raise WriteError(422, "area is required (it picks the swimlane)")
            col = str(fields.get("board") or fields.get("status") or "backlog").lower()
            if col not in COLUMNS:
                raise WriteError(422, "board must be one of " + ", ".join(COLUMNS))
            slug = new_slug(one_line(fields.get("project"), 120) or title)
            if self.store.card(slug):
                raise WriteError(409, "a card with slug %s exists" % slug, code="exists", slug=slug)
            name = file_name(title) or slug
            if agent_file(name):
                raise WriteError(422, "%s.md is a file AI agents read as instructions, so a card can't have that name" % name)
            rel = os.path.join("Projects", name + ".md")
            if os.path.exists(self.full(rel)):
                raise WriteError(409, "note %s already exists" % rel, code="exists")

            tags = list(dict.fromkeys(["type/" + ("project" if fields.get("type") == "project" else "idea"),
                                       "area/projects", "area/" + area]))      # a "projects" card: the tag once
            tags += ["topic/" + t.replace("topic/", "") for t in fields.get("topics") or []]
            tags += ["machine/" + m.replace("machine/", "") for m in fields.get("machines") or []]
            if fields.get("effort") in ("s", "m", "l"):
                tags.append("effort/" + fields["effort"])
            made = self.check_tags([t for t in tags if not t.startswith("type/")], fields.get("confirm_new_tags"), agent, areas,
                                   new_topic_tags(fields))

            # A stub is written in the new schema (the Machiya frontmatter schema): status:, created:,
            # priority as a word, no status/* tag.
            today = datetime.date.today().isoformat()
            pr = fields.get("priority")
            pr = PRIORITY_WORDS.get(pr.strip().lower(), pr) if isinstance(pr, str) else pr
            front = {"title": title, "created": today, "tags": tags, "aliases": None, "project": slug, "status": col,
                     "priority": PRIORITY_NAMES[int(pr)] if pr in (1, 2, 3, "1", "2", "3") else None,
                     "started": today if col == "wip" else None, "stream": stream or None, "summary": summary,
                     "created_by": "%s (%s)" % (actor, agent), "updated": today, "publish": False}
            lines = ["---"]
            for key, value in front.items():
                if key == "tags":
                    lines += ["tags:"] + ["  - " + tag_item(t) for t in tags]
                elif key == "aliases":
                    lines.append("aliases: []")
                elif value is not None:
                    lines.append("%s: %s" % (key, yaml_scalar(value)))
            lines += ["---", "", "# " + title, ""]
            note_text = "\n".join(lines)
            if description:
                note_text = set_lead(note_text, description)
            fm = check_front(note_text, {k: v for k, v in front.items() if v is not None and k not in ("tags", "summary")}, tags)
            if not same(summary, fm.get("summary")) or (parse_note(note_text, rel) or {}).get("slug") != slug:
                raise WriteError(422, "not saved: the new note wouldn't read back as a card")
            os.makedirs(os.path.dirname(self.full(rel)), exist_ok=True)
            self.write_file(rel, note_text)
            card = self.reindex(rel, slug)
            self.event(slug, "create", actor, agent, via, path=rel, board=col, client_id=cid)
            self.topics_made(slug, made, actor, agent, via)
            self.touch(slug, slug + " (new)")
            return card

    def description(self, card):
        """The card's description (the lead of its note), or ""."""
        try:
            return lead_of(self.read(card["path"]))
        except (OSError, WriteError):
            return ""

    def reindex(self, rel, slug):
        card = parse_note(self.read(rel), rel)
        if card:
            card["slug"] = slug
            self.store.upsert(card)
        return card

    # -- git export --------------------------------------------------------

    def git(self, *args):
        return self.store.git("-c", "user.name=%s" % AUTHOR[0], "-c", "user.email=%s" % AUTHOR[1],
                              "-c", "commit.gpgsign=false", *args)

    def ensure_gitattributes(self):
        line = ".board/events/*.jsonl merge=union"
        try:
            existing = read_file(self.repo_path(".gitattributes")) or ""
            if line not in existing:
                self.append(".gitattributes", ("" if existing.endswith("\n") or not existing else "\n") + line + "\n")
        except WriteError as err:       # a link: a merge of two event logs is then left to replay()
            self.store.note_once("gitattributes", err.message)

    def dirty(self):
        return bool(self.store.git("status", "--porcelain", "--", GIT_SCOPE, ".board", ".gitattributes").strip())

    def commit(self, force=False):
        with self.lock:
            if not self.pending and not (force and self.dirty()):
                return
            if not self.pending:
                self.pending = [("", "sync")]
            seen, parts = set(), []
            for slug, summary in self.pending:
                if summary not in seen:
                    seen.add(summary)
                    parts.append(summary)
            msg = "board: %d change%s (%s)" % (len(self.pending), "" if len(self.pending) == 1 else "s",
                                              ", ".join(parts[:8]) + (", ..." if len(parts) > 8 else ""))
            self.ensure_gitattributes()
            self.git("add", "-A", "--", GIT_SCOPE, ".board", ".gitattributes", ":(exclude,glob)**/*.kanban-tmp")   # never a write's leftover
            bad = self.conflicted()
            if bad:
                # only the bad notes stay out of the commit: one note's text must not stop every other change from being
                # exported (the board shows the alert until someone fixes the note)
                self.git("--literal-pathspecs", "reset", "-q", "--", *bad)       # names, not patterns
                self.error = "not committed: git conflict markers in " + ", ".join(bad[:3])
                print("export: " + self.error, flush=True)
            if self.store.git("diff", "--cached", "--name-only").strip():
                self.git("commit", "-q", "-m", msg)
            self.pending = [("", "held back: " + ", ".join(bad[:3]))] if bad else []
            print("export: " + msg, flush=True)

    def ahead(self):
        out = self.store.git("rev-list", "--count", "@{u}..HEAD").strip()
        return int(out) if out.isdigit() else 0

    def conflicted(self):
        """Staged files whose change adds git conflict marker lines (markers
        already in HEAD aren't the board's doing and don't block it)."""
        bad, current, header = [], None, False
        diff = self.store.git("-c", "core.quotePath=false", "diff", "--cached", "-U0", "--no-color", "--no-ext-diff",
                              "--no-prefix", "--no-renames")
        for line in diff.split("\n"):
            if line.startswith("diff --git "):
                current, header = None, True
            elif line.startswith("@@"):
                header = False              # from here a line starting "+++ " is a note's text, not a file's name
            elif header and line.startswith("+++ "):
                current = unquoted(line[4:].rstrip("\t"))
            elif line.startswith("+") and current and CONFLICT_RE.match(line[1:].rstrip("\r")) and current not in bad:
                bad.append(current)
        return bad

    def rebasing(self):
        return any(os.path.exists(os.path.join(self.repo, ".git", d)) for d in ("rebase-merge", "rebase-apply"))

    def blob(self, rev, rel):
        r = subprocess.run(["git", "-C", self.repo, "show", "%s:%s" % (rev, rel)],
                           capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "surrogateescape") if r.returncode == 0 else None     # bytes: line endings stay

    def pull(self):
        if self.dirty():
            self.commit(force=True)  # never stash: board writes go into a commit first
        if self.dirty() or self.rebasing():
            self.error = "working tree not clean; not pulling"
            print("sync: " + self.error, flush=True)
            return False
        if not self.store.has_origin():           # a local-only vault: nothing to fetch or push (said once by Store.git)
            self.store.note_once("origin", "no origin remote: commits stay local")
            return False
        before = self.store.git("rev-parse", "HEAD").strip()
        self.git("fetch", "-q", "origin")
        upstream = self.store.git("rev-parse", "@{u}").strip()
        if not upstream:
            return False
        if self.ahead():
            self.git("rebase", "-q", upstream)
            if self.rebasing():
                self.git("rebase", "--abort")
                if not self.replay(upstream):
                    self.error = "rebase conflicted and replay failed; will retry"
                    print("sync: " + self.error, flush=True)
                    return False
        else:
            self.git("merge", "-q", "--ff-only", upstream)
        self._links = None
        after = self.store.git("rev-parse", "HEAD").strip()
        if after != before:
            self.store.rebuild()
            print("sync: index rebuilt at %s" % after[:8], flush=True)
        return True

    def replay(self, upstream):
        """Rebase conflicted: rebuild the board's unpushed commits on top of
        upstream, file by file, instead of committing conflict markers."""
        base = self.store.git("merge-base", "HEAD", upstream).strip()
        ours = self.store.git("rev-parse", "HEAD").strip()
        if not base or not ours:
            return False
        names = [n for n in self.store.git("diff", "--name-only", "-z", base, ours).split("\0") if n]
        links = tree_links(self.store.git("ls-tree", "-r", "-z", upstream))
        if any(rel.startswith(".board/") and under(rel, links) for rel in names):
            print("sync: replay: the event log is a symbolic link upstream; nothing replayed", flush=True)
            return False                # the board's commits stay here, unpushed: its history isn't dropped
        subjects = [l for l in self.store.git("log", "--format=%s", "%s..%s" % (base, ours)).splitlines() if l]
        merged, notes = {}, []
        for rel in names:
            b, o, t = self.blob(base, rel), self.blob(ours, rel), self.blob(upstream, rel)
            if under(rel, links):
                notes.append("%s: a symbolic link upstream; dropped the board's edit" % rel)
            elif rel.startswith(".board/events/") and rel.endswith(".jsonl"):
                seen = set((b or "").split("\n")) | set((t or "").split("\n"))     # not splitlines: a note's text may hold U+2028
                new = [l for l in (o or "").split("\n") if l and l not in seen]
                text = t or ""
                merged[rel] = text + ("" if not text or text.endswith("\n") else "\n") + "".join(l + "\n" for l in new)
            elif rel == ".gitattributes":
                lines = (t or "").splitlines()
                merged[rel] = "\n".join(lines + [l for l in (o or "").splitlines() if l not in lines]) + "\n"
            elif o is None:
                notes.append("%s: board deleted it; kept upstream" % rel)
            elif t is None:
                if b is None:
                    merged[rel] = o  # a stub note the board created
                else:
                    notes.append("%s: gone upstream; dropped the board's edit" % rel)
            elif b is None:
                notes.append("%s: created on both sides; kept upstream" % rel)
            else:
                text = merge_note(b, o, t)
                if text is None:
                    notes.append("%s: couldn't merge the frontmatter or description; kept upstream" % rel)
                else:
                    merged[rel] = text
        self.git("reset", "-q", "--hard", upstream)
        self._links = None
        for rel, text in merged.items():
            path = self.repo_path(rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.replace_file(path, text, "surrogateescape")       # as blob() read it
        if merged:
            self.git("--literal-pathspecs", "add", "-A", "--", *merged.keys())
        if self.conflicted():
            self.git("reset", "-q", "--hard", upstream)
            return False
        if self.store.git("diff", "--cached", "--name-only").strip():
            msg = subjects[0] if len(subjects) == 1 else "board: %d commits replayed (%s)" % (
                len(subjects), "; ".join(s.replace("board: ", "") for s in subjects[:4]))
            self.git("commit", "-q", "-m", msg + "\n\nReplayed onto upstream after a conflicting edit.")
        for n in notes:
            print("sync: replay: " + n, flush=True)
            self.dropped = (self.dropped + [(time.time(), n)])[-10:]
        print("sync: rebase conflicted; replayed %d file(s) onto %s" % (len(merged), upstream[:8]), flush=True)
        return True

    def push(self):
        if self.ahead():
            self.git("push", "-q", "origin", "HEAD")
            if self.ahead():
                self.error = "push failed; will retry after the next pull"
                print("sync: " + self.error, flush=True)
            else:
                self.error = ""
                print("sync: pushed", flush=True)

    def worker(self):
        while True:
            time.sleep(10)
            try:
                now = time.time()
                if self.pending and (now - self.last >= EXPORT_IDLE or now - self.first >= EXPORT_MAX):
                    self.commit()
                if now - self.last_verify >= VERIFY_SECONDS and not self.pending:
                    self.last_verify = now
                    with self.lock:
                        self.verify()
                # Pull only between batches: pending writes are committed first, never stashed.
                if not self.pending and (now - self.last_pull >= PULL_SECONDS or self.ahead()):
                    self.last_pull = now
                    with self.lock:
                        if self.pull():
                            self.push()
            except Exception as exc:  # keep syncing after transient failures
                self.error = str(exc)
                print("sync failed: %s" % exc, flush=True)

    def verify(self):
        """Drift check: the SQLite cache must equal a fresh scan of the notes
        (and the events log). If it doesn't, log what differed and rebuild."""
        fresh = {c["slug"]: c for c in self.store.scan(fresh=True)}
        cached = {c["slug"]: c for c in self.store.cards()}
        differ = sorted(k for k in set(fresh) | set(cached) if fresh.get(k) != cached.get(k))
        events_on_disk = len(self.store.load_events())
        events_cached = len(self.store.events(limit=10 ** 7))
        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        if differ or events_on_disk != events_cached:
            self.drift = "%s: %d card(s) differed (%s), events %d vs %d; rebuilt" % (
                stamp, len(differ), ", ".join(differ[:5]), events_on_disk, events_cached)
            print("verify: " + self.drift, flush=True)
            self.store.rebuild()
        else:
            self.drift = "%s: ok (%d cards, %d events)" % (stamp, len(fresh), events_on_disk)

    def status(self):
        return {"pending": len(self.pending), "ahead": self.ahead(), "error": self.error, "verify": self.drift,
                "broken": [{"path": p, "reason": r} for p, r in self.store.broken + self.store.unreadable],
                "export_idle": EXPORT_IDLE, "export_max": EXPORT_MAX}
