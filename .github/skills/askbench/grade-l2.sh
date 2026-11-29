#!/usr/bin/env bash
# grade-l2.sh -- plan 73 F.1: L2 grader for a prg answer (SQL + JSON) against FACTS.
# usage: grade-l2.sh ANSWER.json ID [QID]
#   per_source cells by file and role (meta.json files[].role; absent = undeclared),
#   starting>0 (when the case HAS starting material) & refs>0, unrelated==0 only when
#   GRADE_UNRELATED=1 (default 0, user 2026-10-06: an extra cited file -- a copy/version twin
#   the corpus cannot tell from noise -- does not fail a row whose gold cells are all recalled;
#   .unrelated still counts them),
#   recall = gold addrs (out/gold/<id>.json, filtered to the qid's fids when
#   questions.jsonl names them) present in cells[] by file+sheet+a equality
#   ({file,line} gold matches token_stream), replay via plan 70's
#   bench/assert-ask-replay.sh when .ask_dir exists else "n/a".
#   CHALLENGE rows (questions.jsonl .challenge, plan 73 J.2): gold = the jgold
#   entry (.join.jgold, Phase I) whose qid is in fids[]; an xlsx addr hits by
#   file+sheet+a, a pdf-table addr {file,tbl,r,c,v} hits by file + equal value
#   (answer cells of a pdf table carry no A1).  per_file_recall{file:r} over
#   .join.files must be >0 on EVERY join file: a single-source answer FAILs.
#   CHALLENGE rows skip the case-level starting>0/refs>0 rules (their grounding
#   is .join.files, checked per file; issue 04e0bb).  Byte-identical case files
#   (md5) collapse to one canonical name before role/recall (issue 04e0ca).
#   verdict PASS|FAIL, .why names the deciding check and address.
# Writes $AB_RUN/<id>[.<qid>]/{answer.json,grade.l2.json}; prints the grade JSON.
# No model call (G1).  Exit 0 on PASS, 1 on FAIL, 2 on usage error.
set -uo pipefail
export LC_ALL=C
. "$(dirname "$0")/lib.sh"
[ $# -ge 2 ] || { sed -n '2,20p' "$0" >&2; exit 2; }
A=$1 ID=$2 QID=${3:-}
[ -s "$A" ] || { echo "grade-l2: no answer $A" >&2; exit 2; }
C=$(ab_case "$ID") || { echo "grade-l2: unknown id $ID" >&2; exit 2; }
PRG="$AB_HOME/../prg"

# gold addrs for this (id,qid): [] when no gold yet (Phase C)
G="$AB_OUT/gold/$ID.json"
fids='null'
if [ -n "$QID" ] && [ -s "$AB_OUT/questions.jsonl" ]; then
  fids=$(jq -sc --arg id "$ID" --arg q "$QID" '[.[]|select(.id==$id and (.qid|tostring)==$q)|.fids[]?]|if length==0 then null else . end' "$AB_OUT/questions.jsonl")
fi
join='null'
if [ -n "$QID" ] && [ -s "$AB_OUT/questions.jsonl" ]; then
  join=$(jq -sc --arg id "$ID" --arg q "$QID" '[.[]|select(.id==$id and (.qid|tostring)==$q and .challenge==true)|.join][0]' "$AB_OUT/questions.jsonl")
fi
if [ "$join" != null ]; then
  G=$(jq -r '.jgold // empty' <<<"$join"); case "$G" in /*) ;; ?*) G="$AB_HOME/$G";; esac
  [ -s "$G" ] || G="$AB_OUT/jgold/$ID.json"
fi
if [ "$join" != null ] && [ -s "$G" ]; then
  gold=$(jq -c --argjson f "$fids" '[.[]|select($f==null or (.qid as $x|$f|index($x)))|.qid as $fid|.addr[]|{fid:$fid,addr:.}]' "$G")
elif [ "$join" != null ]; then gold='[]'
elif [ -s "$G" ]; then
  gold=$(jq -c --argjson f "$fids" '[.[]|select($f==null or (.fid as $x|$f|index($x)))|.fid as $fid|.addr[]|{fid:$fid,addr:.}]' "$G")
else gold='null'; fi

# replay (plan 70 D4)
ask=$(jq -r '.ask_dir // empty' "$A")
if [ -n "$ask" ] && [ -d "$ask" ]; then
  if out=$(bash "$PRG/bench/assert-ask-replay.sh" "$ask" 2>&1); then replay=PASS
  else replay="FAIL: $(grep -m1 FAIL <<<"$out")"; fi
else replay=n/a; fi

# byte-dup groups among the case files (md5): "X - Copy.xlsx" == "X.xlsx" is the
# SAME content, so a cell read from either copy counts as the canonical member
# (the join file, else the declared non-unrelated role).  Grader issue 04e0ca.
dups=$( (cd "$C/files" 2>/dev/null && find . -maxdepth 1 -type f ! -name '*.prg.*' ! -name '~$*' -printf '%f\0' \
  | xargs -0r md5sum) | jq -Rsc 'split("\n")|map(select(length>0)|capture("^(?<h>[0-9a-f]{32}) [ *](?<f>.*)$"))
  |group_by(.h)|map(select(length>1)|map(.f))')
[ -n "$dups" ] || dups='[]'

# gold/join/dups go through tmp files (--slurpfile): big join gold overflows ARG_MAX
# as --argjson ('Argument list too long', 3 of 26 error_trackdown rows; issue 326ed3)
T=$(mktemp -d /tmp/grade-l2.XXXXXX); trap 'rm -rf "$T"' EXIT
A0=$A; A=$(ab_flat "$A" "$T")   # 53 M.2b: groups -> cells; the run dir keeps the original (A0)
printf '%s\n' "$gold" > "$T/gold"; printf '%s\n' "$join" > "$T/join"; printf '%s\n' "$dups" > "$T/dups"
R=$(jq -n --slurpfile a "$A" --slurpfile m "$C/meta.json" --slurpfile gold "$T/gold" --slurpfile join "$T/join" --slurpfile dups "$T/dups" \
  --argjson ufail "${GRADE_UNRELATED:-0}" \
  --arg id "$ID" --arg qid "$QID" --arg case "$(basename "$C")" --arg replay "$replay" '
  ($a[0]) as $a | ($m[0]) as $m | ($gold[0]) as $gold | ($join[0]) as $join | ($dups[0]) as $dups
  # meta filenames carry notes ("X.xlsx - shared log ...", 857/1224 cases) or are
  # truncated ("RE_ Referral ... Grp"); a declared role beats `undeclared`.
  | ($m.files | map({n:(.filename|gsub("`";"")), r:.role})) as $decl
  # 75 D.joinmiss_multi: a tbl gold v and a cell v are equal when their trimmed text is, or both
  # parse as the same number ("0.00310"=="0.0031", "5.229292E-03"=="0.005229292").
  | def vq($x): ($x|tostring|gsub("^\\s+|\\s+$";"")) as $t | if ($t|test("^-?([0-9]+[.]?[0-9]*|[.][0-9]+)([eE][-+]?[0-9]+)?$")) then ($t|tonumber + 0 | tostring) else $t end;
  # a challenge question'"'"'s own join files are evidence, whatever the case meta says (75 D.overpick:
  # 13/13 r4 "unrelated" FAILs cited a join.files member that meta.json roles "unrelated")
    def role($f): if (($join.files // []) | index([$f])) then "join" else ([$decl[] | select(.r != "undeclared")
        | .n as $n | select($n == $f or ($n|startswith($f + " ")) or (($n|length) >= 12 and ($f|startswith($n))))
        | .r][0]) // "undeclared" end;
    def addr: "\(.file)!\(.sheet // "")!\(.a // ("r\(.r)c\(.c)"))";
  # canonical name of a byte-dup: join file first, then a declared non-unrelated role
  (reduce $dups[] as $g ({}; ($g | sort_by(. as $f
        | if (($join.files // []) | index($f)) then 0
          elif (role($f) | IN("unrelated","undeclared")) then 2 else 1 end)) as $s
        | . + ($g | map({key:., value:$s[0]}) | from_entries))) as $canon
  | ([($a.cells // [])[] | . as $c | ($canon[$c.file // ""] // $c.file) as $cf
        | if $cf != $c.file then . + {file:$cf, dup_of:$c.file} else . end]) as $cells
  | ($cells | group_by(.file) | map({key:.[0].file, value:length}) | from_entries) as $ps
  | ($ps | to_entries | group_by(role(.key)) | map({key:role(.[0].key), value:(map(.value)|add)}) | from_entries) as $byrole
  | ([$m.files[]|select(.role=="starting material" and .present!=false)]|length) as $has_start
  | ([$m.files[]|select(.role=="reference" and .present!=false)]|length) as $has_ref
  | ($byrole["starting material"] // 0) as $st | ($byrole.reference // 0) as $rf
  | ($byrole.unrelated // 0) as $un
  # 75 W.error: role once per distinct file, and gold hits via one key index over the cells --
  # any($cells[]; vq(.v)==..) per gold row was O(gold x cells) regex calls: t19998cv/c2 204 x 546922
  # = grade-l2 600s timeout (iter2 + hc.error.r0); the 6562-cell c1 control took 46s.
  | ($ps | keys | map({key:., value:role(.)}) | from_entries) as $frole
  | ([$cells[]|select($frole[.file]=="unrelated")]|(map(select(.a))+.)[0]) as $u1
  | (if $gold == null then {} else
      ([$gold[].addr | select(has("tbl")) | ($canon[.file // ""] // .file)] | unique) as $tf
      | reduce $cells[] as $c ({};
          (if $c.a then .["a\t\($c.file)\t\($c.sheet)\t\($c.a)"] = true | .["m\t\($c.file)\t\($c.sheet)\t\($c.a)"] = ($c.v | vq(.)) else . end)
          | (if ($tf | index([$c.file])) then .["v\t\($c.file)\t\($c.v | vq(.))"] = true else . end)) end) as $ix
  # 75 D.join_assemble: gold on a byte-dup is canonicalized like the cells -- when BOTH copies
  # are join.files the answer cells all carry one canonical name, so gold on the other copy was
  # never hit (per-file recall 0, single-source FAIL on 31/60 iter2 all-gold-picked rows).
  # 90/D.fix2 mirror: gold on an OS copy ("X - Copy", "Copy of X", "X (2)") that is a join file beside its
  # original X is hit when the answer read the SAME sheet/address of X with the SAME value (t8201v2 c1:
  # "DAILY LOG 2024 - Copy" 82/82 gold cells identical in DAILY LOG 2024; not a byte-dup so $canon misses it).
  | def decopy: ascii_downcase | sub("\\.[a-z0-9]+$";"") | sub("^copy of ";"") | sub(" ?- ?copy( \\([^)]*\\))?$";"") | sub(" ?\\([0-9]+\\)$";"");
    def ostem: ascii_downcase | sub("\\.[a-z0-9]+$";"");
    (($join.files // []) as $jf | [$jf[] | . as $c | select(($c|decopy) != ($c|ostem))
       | ([$jf[] | select(. != $c and ostem == ($c|decopy))][0]) as $o | select($o) | {key:$c, value:$o}] | from_entries) as $orig
  | (if $gold == null then null else
      [$gold[] | . as $g | select(
         ($canon[$g.addr.file // ""] // $g.addr.file) as $gf
         | if ($g.addr|has("a")) then $ix["a\t\($gf)\t\($g.addr.sheet)\t\($g.addr.a)"] == true
             or ($orig[$gf] != null and $ix["m\t\($orig[$gf])\t\($g.addr.sheet)\t\($g.addr.a)"] == ($g.addr.v | vq(.)))
         elif ($g.addr|has("tbl")) then $ix["v\t\($gf)\t\($g.addr.v | vq(.))"] == true
         else any($a.token_stream[]?; (.file==$g.addr.file or .file==($g.addr.file+".prg.md")) and .line==$g.addr.line) end)] end) as $hit
  | (if $gold == null then null else [$gold[] | select(. as $g | $hit | index([$g]) | not)] end) as $miss
  | (if $gold == null or ($gold|length)==0 then "n/a" else (($hit|length) / ($gold|length) * 1000 | round / 1000) end) as $recall
  | (if $join == null then null else
      ($join.files // []) | map(. as $f | ([$gold[]?|select(.addr.file==$f)]|length) as $n
        | ([$hit[]?|select(.addr.file==$f)]|length) as $h
        | {key:$f, value:(if $n==0 then 0 else ($h/$n*1000|round/1000) end)}) | from_entries end) as $pfr
  | ([($pfr // {}) | to_entries[] | select(.value == 0) | .key]) as $zero
  | ( if $join != null and ($gold|length) == 0 then {verdict:"FAIL", why:"challenge: no join gold for this qid"}
      elif $join != null and ($zero|length) > 0 then {verdict:"FAIL", why:"single-source: per-file recall 0 on \($zero[0])"}
      elif $un > 0 and $ufail == 1 then {verdict:"FAIL", why:"unrelated: \($un) cells, first \($u1|addr)"}
      elif ($cells|length)==0 then {verdict:"FAIL", why:"no cells"}
      elif $join == null and $has_ref > 0 and $rf == 0 then {verdict:"FAIL", why:"refs=0 (case has \($has_ref) reference files)"}
      elif $join == null and $has_start > 0 and $st == 0 then {verdict:"FAIL", why:"starting=0 (case has \($has_start) starting files)"}
      elif ($replay|startswith("FAIL")) then {verdict:"FAIL", why:"replay \($replay)"}
      elif ($miss != null and ($miss|length) > 0) then {verdict:"FAIL", why:"miss \($miss[0].fid) \($miss[0].addr|addr)"}
      else {verdict:"PASS", why:"all checks"} end ) as $v
  | {id:$id, qid:(if $qid=="" then null else $qid end), case:$case,
     per_source:$ps, by_role:$byrole,
     starting:$st, refs:$rf, unrelated:$un, target:($byrole.target // 0), undeclared:($byrole.undeclared // 0),
     has_starting:$has_start, has_refs:$has_ref,
     dups:([$cells[]|select(.dup_of)|{(.dup_of):.file}]|add // {}),
     cells:($cells|length), addressed:([$cells[]|select(.a)]|length),
     sql:($a.sql|length), uncovered:($a.uncovered // null),
     recall:$recall, hit:$hit, miss:$miss, replay:$replay,
     challenge:($join != null), join_files:($join.files // null), per_file_recall:$pfr} + $v')
D="$AB_RUN/$ID${QID:+.$QID}"; mkdir -p "$D"
[ "$(readlink -f "$A0")" = "$(readlink -f "$D/answer.json" 2>/dev/null)" ] || cp "$A0" "$D/answer.json"
printf '%s\n' "$R" | tee "$D/grade.l2.json"
[ "$(jq -r .verdict <<<"$R")" = PASS ]
