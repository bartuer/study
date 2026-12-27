// lab/who.js -- who is using the cards, and what happened on each card (plan 05 B.1; owner 11-30 10:51Z, translated:
// "a very simple way to record which user is using these cards, and record in detail the wrong, stuck, slow, missed
// ones and durations").  Classic script; include after boot.js on every deck page.
//   user    = ?u=<name> on the link, else localStorage, else one question on the first visit ("你是谁？")
//   device  = random id kept in localStorage;  session = new id per page visit
//   who.log({deck, form, card, mode, event, outcome, tries, ms_to_first_tap, ms_to_answer, ms_on_card, replays, tapped})
//     queues one event; the queue goes to POST /attempt with sendBeacon on every "answer"/"reveal"/"skip" and on
//     pagehide / hidden (iOS kills pages without unload).  lab/serve.py validates (bin/record.py validate_event).
//   who.card(deck, form, card, mode) -> a per-card timer: .played() (the word finished playing -> timing starts),
//     .tap(name, right), .replay(), .reveal(), .skip(), .leave() -- it fills the duration fields itself.
// Switch user: who.ask() (the (i) sheet links to it).  Nothing is logged until a user name exists.
(function () {
  const SAFE = /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$/;
  const rid = () => (Date.now().toString(36) + Math.random().toString(36).slice(2, 10)).toUpperCase();
  const ls = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { return null; } };
  const q = new URLSearchParams(location.search).get("u");
  const ALIAS = { ["yanzhe" + "_chou"]: "YZ" };   // owner 2026-12-27T10:50Z: alias instead of the real name (bin/record.py ALIAS)
  let user = q && SAFE.test(q) ? q : ls("who.user");
  if (ALIAS[user]) user = ALIAS[user];
  if (user && (q && SAFE.test(q) || ls("who.user") !== user)) ls("who.user", user);
  let device = ls("who.device"); if (!device) { device = "D" + rid(); ls("who.device", device); }
  const session = "S" + rid(), page = location.pathname.replace(/^.*\/lab\//, "");
  let queue = [], seq = 0;
  function flush() {
    if (!queue.length) return;
    const body = JSON.stringify({ events: queue }); queue = [];
    try { if (!(navigator.sendBeacon && navigator.sendBeacon("/attempt", new Blob([body], { type: "application/json" }))))
      fetch("/attempt", { method: "POST", body, headers: { "Content-Type": "application/json" }, keepalive: true }).catch(() => {}); } catch {}
  }
  function log(ev) {
    if (!user) return;
    queue.push({ ts: new Date().toISOString(), user, device, session, page, seq: ++seq, ...ev });
    if (/^(answer|reveal|skip|leave)$/.test(ev.event) || queue.length >= 20) flush();
  }
  addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
  // one card on screen: durations are measured from the moment its word finished playing (plan 05 B.3)
  function card(deck, form, cardName, mode = "quiz") {
    const base = { deck, form, card: cardName, mode };
    let t0 = performance.now(), firstTap = null, tries = 0, replays = 0, done = false;
    const since = () => Math.round(performance.now() - t0);
    log({ ...base, event: "show" });
    const end = (event, outcome, extra = {}) => { if (done) return; done = true;
      log({ ...base, event, outcome, tries, replays, ms_to_first_tap: firstTap, ms_to_answer: since(), ms_on_card: since(), ...extra }); };
    return {
      played() { if (!firstTap && !tries) t0 = performance.now(); log({ ...base, event: "play" }); },
      replay() { replays++; log({ ...base, event: "play", replays }); },
      tap(name, right) { if (done) return; tries++; if (firstTap == null) firstTap = since();
        if (right) end("answer", "right", { tapped: name }); else log({ ...base, event: "tap", outcome: "wrong", tries, tapped: name, ms_to_first_tap: firstTap }); },
      reveal() { end("reveal", "timeout"); },
      skip() { end("skip", "skipped"); },
      leave() { end("leave", "skipped"); },
      get done() { return done; },
    };
  }
  function ask() {
    let sh = document.getElementById("whoSheet");
    if (!sh) {
      sh = document.createElement("div"); sh.id = "whoSheet";
      sh.style.cssText = "position:fixed;inset:0;z-index:60;display:grid;place-items:center;background:#0005";
      sh.innerHTML = '<form style="background:var(--card,#fff);color:var(--ink,#111);padding:1.2rem 1.4rem;border-radius:1rem;width:min(20rem,86vw);font:1rem system-ui">'
        + '<div style="font-weight:600;margin-bottom:.6rem">你是谁？</div><input name="u" autocomplete="off" autocapitalize="off" placeholder="英文名或拼音，例如 yiqine" '
        + 'style="width:100%;box-sizing:border-box;font-size:16px;padding:.55rem .7rem;border-radius:.6rem;border:1px solid #8886">'
        + '<div style="font-size:.75rem;opacity:.7;margin:.4rem 0 .8rem">只用来记录学习情况，每台设备只问一次</div>'
        + '<button style="font:600 1rem system-ui;padding:.5rem 1.2rem;border-radius:999px;border:0;background:#0071e3;color:#fff">好</button></form>';
      sh.querySelector("form").onsubmit = e => { e.preventDefault(); const v = sh.querySelector("input").value.trim().toLowerCase().replace(/\s+/g, "_");
        if (!SAFE.test(v)) { sh.querySelector("input").style.borderColor = "#e03131"; return; }
        user = v; ls("who.user", v); sh.remove(); carry(); };
      document.body.append(sh);
    }
    sh.querySelector("input").value = user || ""; setTimeout(() => sh.querySelector("input").focus(), 50);
  }
  // owner 12-01 02:26Z (translated): "we only keep the user's name in each browser's cache; scoring must be cross-
  // platform: WeChat, Lark, iPhone, iPad, anywhere -- every record goes into one backend DuckDB".  Every record already
  // goes to the one server on c16 (POST /attempt -> yqe -> bin/mastery.py), whatever the device; what differs per app is
  // only the browser storage that remembers the NAME (WeChat, Lark and Safari each have their own).  So the name travels
  // with the link: every same-site link on the page and the page's own address carry ?u=<name>, so a link copied or
  // shared from any app opens as the same user everywhere, with no second question.
  function carry() {
    if (!user) return;
    try {
      const here = new URL(location.href);
      if (here.searchParams.get("u") !== user) { here.searchParams.set("u", user); history.replaceState(history.state, "", here); }
      document.querySelectorAll("a[href]").forEach(a => { const u = new URL(a.getAttribute("href"), location.href);
        if (u.origin === location.origin && /\.html$|\/$/.test(u.pathname) && u.searchParams.get("u") !== user) { u.searchParams.set("u", user); a.href = u.href; } });
    } catch {}
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", carry); else carry();
  window.who = { get user() { return user; }, device, session, log, card, flush, ask, carry };
  if (!user) (document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", ask) : ask());
})();
