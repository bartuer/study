global.window = global; window.speechSynthesis = { getVoices: () => VS };
require('./voice.js');
const V = (name, lang, uri, local = true) => ({ name, lang, voiceURI: uri, localService: local });
const cases = {
  now: [V("Samantha","en-US","com.apple.voice.compact.en-US.Samantha"), V("Zarvox","en-US","com.apple.speech.synthesis.voice.Zarvox"), V("Daniel","en-GB","com.apple.voice.compact.en-GB.Daniel")],
  ava: [V("Samantha","en-US","com.apple.voice.compact.en-US.Samantha"), V("Ava","en-US","com.apple.voice.enhanced.en-US.Ava"), V("Zarvox","en-US","com.apple.speech.synthesis.voice.Zarvox")],
  prem: [V("Ava","en-US","com.apple.voice.enhanced.en-US.Ava"), V("Zoe","en-US","com.apple.voice.premium.en-US.Zoe")],
  novelty: [V("Zarvox","en-US","com.apple.speech.synthesis.voice.Zarvox")],
};
const test = require('node:test'), assert = require('node:assert');
const want = { now: 'Samantha', ava: 'Ava', prem: 'Zoe', novelty: null };
for (const [k, vs] of Object.entries(cases)) test(`bestVoice ${k}`, () => { global.VS = vs; const v = bestVoice(/^en[-_]US/i, ["Ava"]); assert.equal(v && v.name, want[k]); });
