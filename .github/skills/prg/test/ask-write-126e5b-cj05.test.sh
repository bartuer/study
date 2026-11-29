#!/usr/bin/env bash
# plan 126 Phase E5b (room 9bfe68, cj05 part): built-model writers per out.task.kind (OA ctxcore-officejs TASK_KIND), 0 model calls.
#   A  prg-ask (PRG_ASK_NO_MODEL=1) on hc3b f185/f186/f77 -> out.task.kind extrapolation|interest|leverage
#   P  planAnswer(answer.json) -> the built model (not the evidence rows): 3 labelled sections, live formulas, numFmt per value cell
#   R  references resolve on the source grid (prg.jsonl): f185 base SUMIFS = sum of the source column; f186 principal links
#      = the source total; f77 YEAR/revenue/EBITDA links land on numeric cells, >=3 periods per company
#   C  buildAnswerChunks builds; N negatives: unknown kind / planCommits (parents) / noTask -> the old path
# Needs EAEval hc3b subset + workbooks + OfficeAgent at $OA; absent -> legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OA="${OA:-/workspace/OfficeAgent}"
W="$OA/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js"
HC3B="${HC3B:-/workspace/EAEval_Codebase/subset/hc3b.jsonl}"
WB="${WB:-/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests}"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
sk() { skip=$((skip+1)); echo "SKIP $1"; }
T="$(mktemp -d)"
export COPILOT_AGENT_SESSION_ID="ask-write-126e5b-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
trap 'rm -rf "$T" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
[ -f "$W" ] || { echo "SKIP no writer at $W"; echo "== ask-write-126e5b-cj05: pass=0 fail=0 skip=1"; exit 0; }

# P/R/C/N checks, one node run per case: prints one line per check "ok|FAIL name"
cat > "$T/chk.js" <<'CHK_END'
const m = require(process.env.W), fs = require('fs');
const [file, kind] = process.argv.slice(2);
const a = JSON.parse(fs.readFileSync(file, 'utf8'));
const res = []; const t = (n, f) => { let v = false; try { v = !!f(); } catch (e) { v = false; } res.push((v ? 'ok   ' : 'FAIL ') + n); };
const p = m.planAnswer(a, {});
const R = p.rows, F = R.flat().filter((v) => typeof v === 'string' && v.startsWith('='));
const col = (s) => R.map((r) => r[0]);
const has = (re) => F.some((f) => re.test(f));
t('P task stats + 3 sections, bold', () => p.stats.task && p.stats.task.kind === kind && ['Assumptions / Inputs', 'Detail', 'Totals / Summary'].every((s) => { const i = col().indexOf(s); return i >= 0 && p.bold.includes(i); }));
t('P sheet = out.sheet, at A1, rectangular', () => p.sheet === a.out.sheet && p.at === 'A1' && R.every((r) => r.length === R[0].length));
t('P numFmt on every numeric/formula value cell (not col A labels)', () => R.every((r, i) => r.every((v, j) => j === 0 || !(typeof v === 'number' || (typeof v === 'string' && v.startsWith('=') && !/^="|INDEX\(|^=[A-Z]+\d+>/.test(v))) || (p.dates[i] && p.dates[i][j]))));
t('P column-A text <= 60 chars (autofit)', () => R.every((r) => typeof r[0] !== 'string' || r[0].startsWith('=') || r[0].length <= 60));
// R: resolve refs on the source grid
const g = new Map();
for (const s of (a.sql || [])) { const f = `${a.artifacts_dir}/${s.file}.prg.jsonl`; if (!fs.existsSync(f)) continue; for (const [sh, cells] of m.loadGrid(a.artifacts_dir, s.file)) g.set(sh, cells); }
const at = (sh, c) => { const x = g.get(sh) && g.get(sh).get(c); return x ? x.v : undefined; };
if (kind === 'extrapolation') {
    t('P years: base 2019-2021, target 2007-2018', () => [2019, 2020, 2021].every((y) => col().includes(y)) && [2007, 2012, 2018].every((y) => col().includes(y)));
    t('P SUMIFS base, IFERROR rate, rate x revenue rows, dynamic total', () => has(/^=SUMIFS\('SOURCE_DATA'!\$Z\$11:\$Z\$366,'SOURCE_DATA'!\$K\$11:\$K\$366,A\d+\)$/) && has(/^=IFERROR\(B\d+\/C\d+,0\)$/) && F.filter((f) => /^=\$B\$\d+\*B\d+$/.test(f)).length === 12 && has(/^=SUM\(C\d+:C\d+\)$/));
    t('R SUMIFS over the base years = 713867.34 on the source grid', () => { let s = 0; for (let r = 11; r <= 366; r++) { const y = at('SOURCE_DATA', 'K' + r), z = Number(at('SOURCE_DATA', 'Z' + r)); if ([2019, 2020, 2021].includes(Number(y)) && Number.isFinite(z)) s += z; } return Math.abs(s - 713867.34) < 0.01; });
    t('P labelled checkpoints (base total, rate, estimated total)', () => ['Base-period Unresolved Amount (2019-2021)', 'Rate', 'Estimated liability 2007-2018'].every((s) => col().includes(s)));
}
if (kind === 'interest') {
    const links = F.filter((f) => /^='SOURCE_DATA 2'!K\d+$/.test(f)).map((f) => f.split('!')[1]);
    t('P 15 principal links to SOURCE_DATA 2 K24:K38, one per year 2007-2021', () => links.length === 15 && new Set(links).size === 15 && links.every((c) => +c.slice(1) >= 24 && +c.slice(1) <= 38) && [2007, 2014, 2021].every((y) => col().includes(y)));
    t('R linked principals sum = source total K22 (2535426.95)', () => Math.abs(links.reduce((s, c) => s + Number(at('SOURCE_DATA 2', c)), 0) - 2535426.95) < 0.01);
    t('R each link year = the source Year cell on that row', () => F.filter((f) => /^='SOURCE_DATA 2'!K\d+$/.test(f)).every((f) => { const i = R.findIndex((r) => r[1] === f); return Number(at('SOURCE_DATA 2', 'B' + f.split('!K')[1])) === R[i][0]; }));
    t('P DATEDIF to TODAY(), IF cap, flag, COUNTIF', () => has(/DATEDIF\(C\d+,\$B\$\d+,"M"\)/) && F.includes('=TODAY()') && has(/^=IF\(E\d+>=B\d+\*\$B\$\d+,B\d+\*\$B\$\d+,E\d+\)$/) && has(/^=G\d+>\$B\$\d+$/) && has(/COUNTIF\(H\d+:H\d+,TRUE\)/) && R.some((r) => r[1] === 0.5));
}
if (kind === 'leverage') {
    const yl = F.filter((f) => /^=YEAR\('/.test(f));
    t('P 2 companies x >=3 periods, YEAR/revenue/EBITDA links', () => col().includes('ABC LTD') && col().includes('EFG Ltd') && yl.length >= 6);
    t('R links land on numeric source cells (Sales row 17, EBITDA row 34)', () => F.filter((f) => /^='Source \d \|[^']*'![A-Z]+(17|34)$/.test(f)).every((f) => { const [s, c] = f.slice(2).split("'!"); return Number.isFinite(Number(at(s, c))); }) && F.filter((f) => /^='Source/.test(f)).length >= 12);
    t('P YoY, DOL 0.00x, MEDIAN, STDEV, interpretation', () => has(/^=IFERROR\(B\d+\/B\d+-1,""\)$/) && has(/^=IFERROR\(C\d+\/B\d+,""\)$/) && has(/^=MEDIAN\(D/) && has(/^=STDEV\(/) && R.some((r, i) => r.some((v, j) => typeof v === 'string' && /^=IFERROR\(C\d+\/B\d+/.test(v) && p.dates[i][j] === '0.00"x"')) && col().includes('Interpretation'));
}
t('C buildAnswerChunks builds', () => m.buildAnswerChunks(p).length >= 1);
const b = JSON.parse(JSON.stringify(a)); b.out.task.kind = 'no_such_kind';
// the old path either plans the evidence rows or throws its capped-answer error (f185/f186: 356 source rows) -- never a built model
const old = (x, o) => { try { return !(m.planAnswer(x, o).stats || {}).task; } catch (e) { return /answer truncated/.test(e.message); } };
t('N unknown kind -> old path (no stats.task)', () => old(b, {}));
t('N noTask / parents / at -> old path', () => old(a, { noTask: true }) && m.taskPlan(a, a.out, { parents: [] }, a.artifacts_dir) === null && m.taskPlan(a, a.out, { at: 'D5' }, a.artifacts_dir) === null);
console.log(res.join('\n'));
CHK_END

for ck in f185:extrapolation f186:interest f77:leverage; do
  c="${ck%%:*}"; k="${ck#*:}"; n="${c#f}"
  row="$(jq -c --arg id "finbench:$n" 'select(.case_id==$id)' "$HC3B" 2>/dev/null | head -1)"
  [ -n "$row" ] && [ -f "$WB/$(jq -r .workbook <<<"$row")" ] || { sk "$c corpus absent"; continue; }
  d="$T/$c"; mkdir -p "$d"; cp "$WB/$(jq -r .workbook <<<"$row")" "$d/"
  bash "$HERE/prg-ask.sh" "$d" "Use ctxcore (ASK, then WRITE) to answer from the attached files. $(jq -r .utterance <<<"$row")" > "$T/$c.json" 2>"$T/$c.err"
  A="$(jq -r '.ask_dir // empty' "$T/$c.json" 2>/dev/null)"
  ok "A $c out.task.kind=$k" jq -e --arg k "$k" '.out.task.kind==$k' "$A/answer.json"
  while IFS= read -r l; do
    case "$l" in "ok   "*) pass=$((pass+1));; *) fail=$((fail+1));; esac; echo "${l:0:5}$c ${l:5}"
  done < <(W="$W" node "$T/chk.js" "$A/answer.json" "$k" 2>&1)
done
echo "== ask-write-126e5b-cj05: pass=$pass fail=$fail skip=$skip"
[ "$fail" = 0 ]
