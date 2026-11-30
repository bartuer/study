// bin/glossmap.mjs -- write lab/gloss.json = the cleaned Chinese gloss of every list word, exactly what lab/placeui.js
// glossMap() used to compute in the page from data/gaokao3500.json (plan 05 D.2: 97 KB gz fetch + cleaning per page
// load -> one 36 KB gz file).  Re-run after editing SENSE / cleanGloss in lab/placeui.js or the word list.
//   node bin/glossmap.mjs
import fs from "fs";
const src = fs.readFileSync(new URL("../lab/placeui.js", import.meta.url), "utf8");
const SENSE = eval("(" + src.match(/const SENSE = (\{[\s\S]*?\});/)[1] + ")");
const cleanGloss = eval(src.match(/export const cleanGloss = ([\s\S]*?\.trim\(\));/)[1]);
const words = JSON.parse(fs.readFileSync(new URL("../data/gaokao3500.json", import.meta.url), "utf8")).words;
const map = { ...Object.fromEntries(words.map(w => [w.word, cleanGloss(w.gloss_zh)])), ...SENSE };
fs.writeFileSync(new URL("../lab/gloss.json", import.meta.url), JSON.stringify(map));
console.log(`lab/gloss.json: ${Object.keys(map).length} words`);
