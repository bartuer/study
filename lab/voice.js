// lab/voice.js -- pick the best device voice for a language (owner 10:52Z (translated): "for English let's try Ava
// enhanced").  Order: premium > enhanced > a preferred name (Ava for en-US) > other local voice of the language
// > anything.  Apple voiceURIs carry the tier: com.apple.voice.{compact|enhanced|premium}.<lang>.<Name>.
// Novelty voices (Bells, Zarvox, ...: com.apple.speech.synthesis.voice.*) are never chosen.
// Classic script; sets window.bestVoice.
(function () {
  const tier = v => { const u = (v.voiceURI || "") + " " + v.name;
    return /premium/i.test(u) ? 3 : /enhanced|增强|优化/i.test(u) ? 2 : /speech\.synthesis\.voice|eloquence/i.test(u) ? -1 : 1; };
  window.bestVoice = function (langRe, prefer = []) {
    const vs = (window.speechSynthesis?.getVoices() || []).filter(v => langRe.test(v.lang) && tier(v) >= 0);
    const score = v => tier(v) * 10 + (prefer.some(n => v.name.startsWith(n)) ? 5 : 0) + (v.localService ? 1 : 0);
    return vs.sort((a, b) => score(b) - score(a))[0] || null;
  };
  window.voiceLabel = v => !v ? "默认声音" : `${v.name}（${["", "简洁", "优化音质", "高音质"][Math.max(0, tier(v))] || "?"}）`;
})();
