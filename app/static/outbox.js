// SPDX-License-Identifier: AGPL-3.0-or-later
// The outbox: card changes made while the board can't be reached wait here, on this device (IndexedDB, per origin), and
// are sent in order when it can be reached again. Shared by the pages (board.js) and the service worker (background
// sync), so it is a classic script that sets self.KonbiniOutbox and touches no DOM.
//
// An entry ("op"): {id, at, kind, slug, title, label, body, mine, state, note, tmp}
//   kind "form":   POST /p/<slug> with the card form's fields (body), each with what it was based on (o_<name>), so the
//                  board's own rule refuses a field somebody else changed meanwhile (409); "comment" adds a history line
//   kind "order":  POST /api/order {board, slugs, from} (a drag); the board skips a card that moved meanwhile
//   kind "create": POST /api/cards {title, area, board, summary, …}, or with `path` "/share" the Capture form as it was
//                  filled in; `tmp` is the card's stand-in slug until the board answers with the real one, which then
//                  replaces it in the entries behind it. A change to such a card goes only with it: settle()
//   state: "waiting" (to send), "conflict" (the card changed or is gone: the person decides; `note` is the board's
//   now), "refused" (the board said no for another reason: shown, with the text typed, until it is sent
//   again or dismissed; `note` is why, with `final` when sending it again could only be refused again)
// Nothing here stores a credential: each send goes with the browser's own session cookie, as any page request does.
(function () {
  "use strict";
  const DB = "konbini-outbox", STORE = "ops", LOCK = "konbini-outbox", SYNC = "konbini-outbox";
  const FIELDS = ["board", "title", "summary", "description", "area", "next", "priority", "blocked_by", "dependsOn", "stream", "goal",
    "due", "post", "post_url"];
  let dbp = null;

  function open() {
    if (!dbp) {
      dbp = new Promise((resolve, reject) => {
        const req = indexedDB.open(DB, 1);
        req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true });
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => { dbp = null; reject(req.error); };
      });
    }
    return dbp;
  }
  async function tx(mode, fn) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const t = db.transaction(STORE, mode);
      const out = fn(t.objectStore(STORE));
      t.oncomplete = () => resolve(out && "result" in out ? out.result : undefined);
      t.onerror = t.onabort = () => reject(t.error);
    });
  }
  // The stand-in slug of a card made here, until the board gives it one. No title gives a slug with a "~" (new_slug), and a
  // card called "Tmp something" is the board's like any other. It still begins "tmp-", the only thing the worker of 0.34.4
  // and before looks at: one that runs beside a newer page holds the changes to a new card until it has the real slug. Those
  // versions' own are told only by the new card stored beside them; without one the change is sent, and the board then says
  // that there is no such card.
  const standIn = () => "tmp-~" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const isNew = (slug, ops) => /^tmp-~[0-9a-z]{8,13}$/.test(slug || "") || (ops || []).some((o) => o.kind === "create" && o.tmp === slug);
  const NOCARD = "Its new card isn't here any more, so this can't be sent.";
  // A change to a card made here can be sent only once that card is: it waits as long as its new card does, and is
  // refused, with its text, while that is refused or when it is gone. -> the entries this changed
  function settle(ops) {
    return ops.filter((op) => {
      if (op.kind === "create" || !isNew(op.slug, ops)) return false;
      const made = ops.find((o) => o.kind === "create" && o.tmp === op.slug);
      const why = made && made.state === "waiting" ? "" : made ? "Its new card wasn't saved. Send that again, and this goes with it."
        : NOCARD;
      if (why ? op.state === "refused" && op.note && op.note.why === why : op.state === "waiting") return false;
      op.state = why ? "refused" : "waiting";
      if (why) op.note = { why }; else delete op.note;
      return true;
    });
  }
  // Every reader sees them settled, also what an older version left waiting for a card that will never be
  async function all() {
    let ops = await tx("readonly", (s) => s.getAll());
    if (settle(ops).length) {
      ops = await tx("readwrite", (s) => {
        const req = s.getAll();
        req.onsuccess = () => { for (const op of settle(req.result)) s.put(op); };
        return req;
      });
    }
    return ops.sort((a, b) => a.id - b.id);
  }
  // Whether a change to this card has to wait its turn: something is about to be sent, or this card has one to decide.
  // Not for what can't be sent as it is: a refused one, or another card's conflict and what waits behind it.
  async function busy(slug) {
    const ops = await all(), held = new Set(ops.filter((o) => o.state === "conflict").map((o) => o.slug));
    return ops.some((o) => o.slug === slug ? o.state !== "refused" : o.state === "waiting" && !held.has(o.slug));
  }
  const put = (op) => tx("readwrite", (s) => s.put(op));
  const remove = (id) => tx("readwrite", (s) => s.delete(id));
  // A note or a new card carries its own id, so a retry after a lost answer isn't saved twice (the board keeps the id
  // with the event and answers a repeat with what it already did)
  function uid() {
    if (self.crypto && crypto.randomUUID) return crypto.randomUUID();       // secure contexts only
    const a = new Uint8Array(16);
    crypto.getRandomValues(a);
    return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  async function add(op) {
    op = Object.assign({ at: new Date().toISOString(), state: "waiting" }, op);
    if (op.kind === "create" || (op.body && op.body.comment)) op.body = Object.assign({ client_id: uid() }, op.body);
    op.id = await tx("readwrite", (s) => s.add(op));
    changed();
    return op;
  }
  // Other tabs (and the pages, after the worker's sync) redraw their badge
  let channel = null;
  try { channel = new BroadcastChannel(DB); } catch (e) { /* old browser */ }
  // made: {stand-in slug: the board's} of the new cards just sent
  function changed(made) { try { channel && channel.postMessage({ made: made || {} }); } catch (e) { /* closed */ } }
  // A new card is on the board: its entry goes, and the changes behind it get its real slug, in one step
  function sent(op) {
    return tx("readwrite", (s) => {
      s.delete(op.id);
      if (op.kind !== "create" || !op.created) return;
      const req = s.getAll();
      req.onsuccess = () => { for (const o of req.result) if (adopt(o, op)) s.put(o); };
    });
  }
  function adopt(o, op) {
    if (o.kind === "create" || o.slug !== op.tmp) return false;
    o.slug = op.created;
    o.state = "waiting";
    delete o.note;
    return true;
  }

  // -- one entry to the board ------------------------------------------------------------------------------------
  function norm(field, value) {
    if (Array.isArray(value)) value = value.join(", ");
    value = value === null || value === undefined ? "" : String(value).replace(/\r\n/g, "\n");
    return field === "post" && !value ? "none" : value;
  }
  // What the board's error page says (shell.message: <main class="msg">…<p>why</p>), without a DOM (the worker has none)
  function reason(html, status) {
    const m = /<main class="msg">[\s\S]*?<p>([\s\S]*?)<\/p>/.exec(html || "");
    const text = m ? m[1].replace(/<[^>]*>/g, "").replace(/&#x27;|&#39;/g, "'").replace(/&quot;/g, '"')
      .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&") : "";
    return text || "HTTP " + status;
  }
  // A request that never finishes (a bad connection) gives up after 20 s: it counts as unreachable, and the lock that
  // keeps the tabs and the worker from sending at once is let go
  const limit = () => (self.AbortSignal && AbortSignal.timeout ? { signal: AbortSignal.timeout(20000) } : {});
  function request(op) {
    if (op.kind === "form") {
      return fetch("/p/" + encodeURIComponent(op.slug), Object.assign({
        method: "POST", body: new URLSearchParams(op.body), credentials: "same-origin", redirect: "manual",
      }, limit()));
    }
    if (op.path === "/share") {                                    // its redirect is followed: the new card's address
      return fetch(op.path, Object.assign({ method: "POST", body: new URLSearchParams(op.body), credentials: "same-origin" }, limit()));
    }
    const url = op.kind === "order" ? "/api/order" : "/api/cards";
    return fetch(url, Object.assign({ method: "POST", headers: { "Content-Type": "application/json" },
                                      body: JSON.stringify(op.body), credentials: "same-origin" }, limit()));
  }
  async function card(slug) {
    const r = await fetch("/api/cards/" + encodeURIComponent(slug), Object.assign({ credentials: "same-origin" }, limit()));
    if (r.status === 404) return null;
    if (!r.ok) throw Object.assign(new Error("HTTP " + r.status), { status: r.status });
    return r.json();
  }
  // Whether a won't-do reason is in the card's history: it was saved and only the answer was lost
  async function hasReason(slug, text) {
    const r = await fetch("/api/cards/" + encodeURIComponent(slug) + "/events", Object.assign({ credentials: "same-origin" }, limit()));
    if (!r.ok) throw Object.assign(new Error("HTTP " + r.status), { status: r.status });
    const bare = (t) => String(t || "").replace(/[\p{C}\s]/gu, "");   // the board keeps one line of it, without control characters
    return ((await r.json()).events || []).some((e) => e.outcome === "wontdo" && bare(e.reason) === bare(text));
  }
  // -> "sent" | "offline" | "signin" | "conflict" | "refused" (op.note says why); a "sent" create carries op.slug
  async function sendOne(op) {
    const r = await request(op);                                  // a TypeError (never reached the board) propagates
    if (r.type === "opaqueredirect" || r.ok) {                    // the form's redirect back to the card, or 2xx
      if (op.kind === "order") {
        const data = await r.json().catch(() => ({}));
        const moved = (data.skipped || []).filter((s) => s === op.slug);
        if (moved.length) {
          const now = await card(op.slug);
          op.note = now ? { board: norm("board", now.board) } : { gone: true };
          return "conflict";
        }
      }
      if (op.path === "/share") {
        const at = /^\/p\/([^/]+)$/.exec(new URL(r.url).pathname);
        if (!at) return "signin";                                  // sent somewhere else: a sign-in page
        op.created = decodeURIComponent(at[1]);
      } else if (op.kind === "create") op.created = (await r.json().catch(() => ({}))).slug || "";
      return "sent";
    }
    if (r.status === 401) return "signin";
    if (r.status >= 500 || r.status === 429) return "offline";     // a proxy with the board down, or a busy board
    const text = await r.text().catch(() => "");
    let data = {};
    try { data = JSON.parse(text); } catch (e) { /* the form's HTML answer */ }
    if (op.kind === "form" && (r.status === 409 || r.status === 404)) {
      const now = await card(op.slug);
      if (!now) { op.note = { gone: true }; return "conflict"; }
      const mine = op.mine || {};
      const diff = Object.keys(mine).filter((k) => norm(k, now[k]) !== norm(k, mine[k]));
      if (!diff.length) {                                        // the board has these values already
        const { comment, client_id, outcome, reason: words } = op.body;
        if (outcome === "wontdo" && (words || "").trim() && !await hasReason(op.slug, words)) {
          op.note = { why: reason(text, r.status), final: true };  // archived by somebody else: the reason stays, to read
          return "refused";
        }
        if (!comment || !Object.keys(mine).length) return "sent";
        op.body = { comment, client_id };                          // but maybe not the comment that went with them
        op.mine = {};
        return sendOne(op);
      }
      op.note = {};
      for (const k of Object.keys(mine)) op.note[k] = norm(k, now[k]);
      return "conflict";
    }
    op.note = { why: data.error || reason(text, r.status) };
    return "refused";
  }

  // -- the whole queue, in order ---------------------------------------------------------------------------------
  // -> {sent, conflicts, refused, waiting, offline, signin, made}. An entry waits behind an earlier one for the same card
  // that needs a look (or a card not created yet), so a card's changes are never applied out of order.
  async function flushLocked() {
    const out = { sent: 0, conflicts: 0, refused: 0, waiting: 0, offline: false, signin: false, made: {} };
    const held = new Set(), ops = await all();
    for (const op of ops) {
      if (op.state === "conflict") { held.add(op.slug); out.conflicts++; continue; }
      if (op.state === "refused") { out.refused++; continue; }
      if (out.offline || out.signin || held.has(op.slug) || op.kind !== "create" && isNew(op.slug, ops)) {
        out.waiting++;
        continue;
      }
      let result;
      try { result = await sendOne(op); } catch (e) { result = "offline"; }
      if (result === "offline" || result === "signin") { out[result] = true; out.waiting++; continue; }
      if (result === "sent") {
        await sent(op);
        out.sent++;
        if (op.kind === "create" && op.created) {                // the stand-in slug becomes the board's, here too
          out.made[op.tmp] = op.created;
          for (const later of ops) adopt(later, op);
        }
        continue;
      }
      op.state = result;
      await put(op);
      if (result === "conflict") { held.add(op.slug); out.conflicts++; } else out.refused++;
      if (op.kind === "create") settle(ops);                       // its card was never made: nor are its changes
    }
    await all();                                                   // kept as settled
    changed(out.made);
    return out;
  }
  function flush() {
    // one sender at a time across this browser's tabs and its worker (where Web Locks exist)
    if (self.navigator && navigator.locks && navigator.locks.request) return navigator.locks.request(LOCK, flushLocked);
    return flushLocked();
  }
  // Send Again: a refused one, as it was put right. fields: {name: text} typed in the outbox since; label: what it is now.
  async function again(id, fields, label) {
    const op = (await all()).find((o) => o.id === id);
    if (!op) return;
    edit(op, fields, label);
    op.state = "waiting";
    delete op.note;
    await put(op);
    changed();
  }
  function edit(op, fields, label) {
    if (label) op.label = label;
    for (const [k, v] of Object.entries(fields || {})) {
      op.body[k] = v;
      if (op.mine && k in op.mine) op.mine[k] = v;
      if (k === "title" && op.kind === "create" && v) op.title = v;
    }
  }
  // Keep Mine: send it again without what it was based on (the board then takes these values); a card that is gone
  // can't be kept. Use the Board's (or Dismiss): drop it.
  async function keep(id, fields, label) {
    const op = (await all()).find((o) => o.id === id);
    if (!op) return;
    edit(op, fields, label);
    if (op.kind === "form") for (const k of Object.keys(op.body)) if (k.startsWith("o_")) delete op.body[k];
    if (op.kind === "order") delete op.body.from;
    op.state = "waiting";
    delete op.note;
    await put(op);
    changed();
  }
  async function drop(id) {
    const ops = await all(), op = ops.find((o) => o.id === id) || {};
    await remove(id);
    if (op.kind === "create") {                                    // its changes stay, to read
      for (const o of ops) if (o.kind !== "create" && o.slug === op.tmp) await put(Object.assign(o, { state: "refused", note: { why: NOCARD } }));
    }
    changed();
  }
  // Ask the worker to send when the connection is back (Chromium's Background Sync); elsewhere the pages send on their
  // next load, when the browser goes online, and when the tab comes back.
  async function sync() {
    try {
      const reg = await navigator.serviceWorker.ready;
      if (reg.sync) await reg.sync.register(SYNC);
    } catch (e) { /* no worker, or no Background Sync */ }
  }

  self.KonbiniOutbox = { FIELDS, SYNC, all, busy, isNew, standIn, add, put, drop, keep, again, flush, sync, norm, channel };
})();
