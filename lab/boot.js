// lab/boot.js -- load guard for in-app webviews (owner 11-30 03:14Z, translated: "on this iPad our pages open in the
// browser but not inside Feishu"; 03:18Z "after refreshing twice it worked").  Classic script, include FIRST in <head>.
// 1. If a module script, the import map target or a stylesheet fails to load, or the page throws before it marks itself
//    ready, reload ONCE (sessionStorage flag per page) -- the manual "refresh" the owner had to do.
// 2. Ping /report with kind=load (page, userAgent, ok/retried, ms) so a Lark-on-iPad visit is measured, not guessed.
(function () {
  var KEY = "boot-retry:" + location.pathname, t0 = Date.now(), failed = null;
  function ping(status) {
    try {
      var body = JSON.stringify({ kind: "load", page: location.pathname.replace(/^\/+/, "").replace(/\.html$/, ""), status: status,
        retried: sessionStorage.getItem(KEY) === "1", ms: Date.now() - t0, userAgent: navigator.userAgent, timestamp: new Date().toISOString(),
        container: /MicroMessenger/i.test(navigator.userAgent) ? "wechat" : /Lark|Feishu/i.test(navigator.userAgent) ? "lark" : "browser",
        error: failed });
      if (navigator.sendBeacon) navigator.sendBeacon("/report", new Blob([body], { type: "application/json" }));
      else fetch("/report", { method: "POST", headers: { "Content-Type": "application/json" }, body: body, keepalive: true });
    } catch (e) {}
  }
  function retry(why) {
    failed = String(why).slice(0, 160);
    if (sessionStorage.getItem(KEY) === "1") { ping("failed"); return; }   // already retried once: report, do not loop
    ping("retry"); sessionStorage.setItem(KEY, "1"); setTimeout(function () { location.reload(); }, 300);
  }
  // resource errors (script / link / importmap target) arrive in the capture phase on window
  window.addEventListener("error", function (e) {
    var el = e.target;
    if (el && el !== window && (el.tagName === "SCRIPT" || el.tagName === "LINK")) retry("load " + (el.src || el.href));
    else if (!window.__booted && e.message && /import|module|Importing|Failed to fetch/i.test(e.message)) retry(e.message);
  }, true);
  window.addEventListener("unhandledrejection", function (e) {
    var m = String(e.reason && (e.reason.message || e.reason));
    if (!window.__booted && /import|module|Failed to fetch|Load failed|NetworkError/i.test(m)) retry(m);
  });
  window.addEventListener("load", function () {
    setTimeout(function () { window.__booted = true;
      if (!failed) { ping(sessionStorage.getItem(KEY) === "1" ? "ok-after-retry" : "ok"); }
      if (!failed || sessionStorage.getItem(KEY) !== "1") sessionStorage.removeItem(KEY); }, 1500);
  });
})();
// fitChoices (owner 11-30 07:03Z, translated: "the English choice font is too small"): choice buttons now use a large
// font (cards.css .choices button); a button whose longest word still does not fit is shrunk in steps of 1px down to
// 14px, so a word is never split mid-word.  Pages call window.fitChoices() after building the choices.
window.fitChoices = function (root) {
  requestAnimationFrame(function () {
    (root || document).querySelectorAll(".choices button").forEach(function (b) {
      b.style.fontSize = "";
      var px = parseFloat(getComputedStyle(b).fontSize);
      while (b.scrollWidth > b.clientWidth + 1 && px > 14) { px -= 1; b.style.fontSize = px + "px"; }
    });
  });
};
