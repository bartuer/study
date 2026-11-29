#!/usr/bin/env bash
# purl.sh -- curl + jq recipes that search a source and download its items into a folder
# `bin2md --corpus DIR` reads (plan 106).  A recipe (recipes/<src>.json) says WHICH request;
# curl does the HTTP (retry, Retry-After, resume, parallel, rate).  Contract: recipe.schema.json.
#
#   purl.sh check [RECIPE..]          assert recipes against recipe.schema.json; one line each
#                                     (name auth from[0]).  No args = every recipes/*.json.
#   purl.sh SRC "QUERY" [DIR] [-n N]  SRC = recipe name (recipes/SRC.json) or a path to a recipe.
#                                     Writes DIR/<name>.<ext> + DIR/purl.prg.jsonl (one row per file:
#                                     {src,query,url,file,bytes,http,sha256,t}).  Re-run skips a file
#                                     whose sha256 matches its manifest row; a partial file resumes (-C -).
#   purl.sh PATH|URL [DIR]            106 R: a local path (C:\\.., c:/.., /mnt/c/.., file://..) or a OneDrive/SharePoint
#                                     URL (any other http(s) URL = one page, 106 T.2), mirrored by recipes/loc.sh (rsync; container -> rsync over ssh host; URL ->
#                                     synced mount else Graph /shares).  No DIR -> `purl.sh where ..` (see R.0 below).
#   purl.sh where SRC "QUERY" | PATH|URL   print the default DIR: $PURL_HOME/<short>_<hex8>.
#   purl.sh home                      print $PURL_HOME (the session files dir every source lands under).
#   purl.sh intent "QUESTION"         106 T.1: the fetch targets a plain question names -> `TARGET<TAB>QUERY` lines
#                                     (URLs, then paths, then every recipe whose "intent" regex matches; QUERY
#                                     only for a recipe).  Exit 0 >= 1 line, 1 none.  Called by prg-ask.sh.
#   purl.sh each  < TARGET<TAB>QUERY lines   106 T: GNU parallel, PURL_JOBS (4) purl runs at once, one dir each;
#                                     stdout = their summary lines.  `purl.sh intent "Q" | purl.sh each`.
#   purl.sh status DIR                one progress line from DIR/purl.progress.prg.json.
#                                     Exit 0 done, 1 fail, 2 no progress file, 4 running, 5 stale (pid gone, not done).
# Exit: 0 >= 1 file, 1 = 0 files, 2 = bad usage/recipe, 3 = auth failed (token empty).
# Progress (106/P): a ticker every PURL_TICK s (2) writes DIR/purl.progress.prg.json (tmp + rename) from the curl
#       `-w %{json}` lines + stat of the outputs; stderr gets one plain line every PURL_LOG s (10) and one at the end:
#       `purl SRC fetch 4/10 fail 0 12.0MB 1.0MB/s eta 40s`.  PRG_STAGE_DIR set -> also stage.0.purl-SRC.md (pane fold).
# Corpus (106/Q.3): after >= 1 file purl runs `bin2md --corpus DIR`; summary .corpus = its rc (null: PURL_NO_CORPUS=1).
# Env:  PURL_TOKEN_CMD (default purl/bin/fleet-token.sh) is called as `$PURL_TOKEN_CMD <auth>`.
#       PURL_DRY=1 prints the rendered search URL and exits 0 (no request).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HERE/bin"   # self-contained: fleet-token.sh + copilot-quota.sh vendored here (the ssg_agent mirror has no repo-root bin/)
SCHEMA="$HERE/recipe.schema.json"
die() { echo "purl: $2" >&2; exit "$1"; }

# --- check: the schema's required/enum/minItems, read by jq, asserted on the recipe -----------------
CHECK_JQ='
  def req($s; $o; $p): [ ($s.required // [])[] as $k | select(($o|type) != "object" or ($o|has($k)|not)) | "\($p)\($k) missing" ];
  def props($s; $o; $p):
    [ ($s.properties // {}) | to_entries[] | .key as $k | .value as $ps
      | select(($o|type) == "object" and ($o|has($k))) | $o[$k] as $v
      | (if $ps.type == "string"  and ($v|type) != "string"  then "\($p)\($k) not a string"  else empty end),
        (if $ps.type == "array"   and ($v|type) != "array"   then "\($p)\($k) not an array"  else empty end),
        (if $ps.type == "object"  and ($v|type) != "object"  then "\($p)\($k) not an object" else empty end),
        (if $ps.type == "integer" and (($v|type) != "number" or ($v|floor) != $v) then "\($p)\($k) not an integer" else empty end),
        (if $ps.enum and ([$v] | inside($ps.enum) | not) then "\($p)\($k)=\($v|tojson) not in \($ps.enum|join("|"))" else empty end),
        (if $ps.minItems and ($v|type) == "array" and ($v|length) < $ps.minItems then "\($p)\($k) needs >= \($ps.minItems) item(s)" else empty end),
        (if $ps.type == "array" and $ps.items.type == "string" and ($v|type) == "array" and any($v[]; type != "string" or . == "") then "\($p)\($k)[] not non-empty strings" else empty end),
        (if $ps.type == "object" and ($v|type) == "object" then req($ps; $v; "\($p)\($k).")[], props($ps; $v; "\($p)\($k).")[] else empty end) ];
  (req($s; .; "") + props($s; .; "")
   + (if (.name|type) == "string" and .name != $stem then ["name \(.name|tojson) != file stem \($stem|tojson)"] else [] end)) as $e
  | if ($e|length) == 0 then "ok\t\(.name)\t\(.auth)\t\(.from[0])" else "FAIL\t\($stem)\t\($e|join("; "))" end'

check_one() {  # FILE -> one line; rc 0 ok / 2 fail
  local f="$1" stem out; stem="$(basename "$f" .json)"
  [ -f "$f" ] || { printf 'FAIL\t%s\tno such recipe: %s\n' "$stem" "$f"; return 2; }
  out="$(jq -r --slurpfile S "$SCHEMA" --arg stem "$stem" "\$S[0] as \$s | $CHECK_JQ" "$f" 2>&1)" \
    || { printf 'FAIL\t%s\tnot JSON: %s\n' "$stem" "$(head -1 <<<"$out")"; return 2; }
  echo "$out"; [ "${out%%$'\t'*}" = ok ] || return 2
}

resolve() {  # SRC -> recipe path
  case "$1" in */*|*.json) echo "$1" ;; *) echo "$HERE/recipes/$1.json" ;; esac
}

if [ "${1:-}" = check ]; then
  shift; rc=0
  if [ $# -eq 0 ]; then set -- "$HERE"/recipes/*.json; [ -e "$1" ] || exit 0; fi
  for r in "$@"; do check_one "$(resolve "$r")" || rc=2; done
  exit $rc
fi

# --- progress: one state file, three readers (CLI line, status verb, wserver stage fold) ---------------
HB_JQ='def hb: if . == null then "?" else (if . >= 1073741824 then [1073741824, "GB"] elif . >= 1048576 then [1048576, "MB"]
         elif . >= 1024 then [1024, "KB"] else [1, "B"] end) as [$d, $u]
         | if $d == 1 then "\(. | floor)B" else ((. / $d * 10) | round) as $x | "\($x / 10 | floor).\($x % 10)\($u)" end end;'
LINE_JQ="$HB_JQ"'"purl \(.src) \(.state) \(.done)/\(.n // "?") fail \(.fail) \(.bytes | hb) \(.bps | hb)/s eta \(if .eta_s == null then "?" else "\(.eta_s)s" end)"'

if [ "${1:-}" = status ]; then
  [ $# -eq 2 ] || die 2 'usage: purl.sh status DIR'
  pf="$2/purl.progress.prg.json"
  [ -s "$pf" ] || { echo "purl: no progress file: $pf" >&2; exit 2; }
  line="$(jq -r "$LINE_JQ" "$pf")" || die 2 "unreadable: $pf"
  st="$(jq -r .state "$pf")" pid="$(jq -r '.pid // 0' "$pf")"
  case "$st" in
    done) echo "$line"; exit 0 ;;
    fail) echo "$line"; exit 1 ;;
    *) if [ "$pid" -gt 0 ] && kill -0 "$pid" 2>/dev/null; then echo "$line"; exit 4; fi
       echo "$line stale (pid $pid gone)"; exit 5 ;;
  esac
fi

# --- 106 R.0: where a call lands -------------------------------------------------------------------
# An explicit DIR is used as given.  No DIR -> $PURL_HOME/<short>_<hex8>: PURL_HOME = the GHCP session's files dir
# (~/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files, where prg keeps files/prg/), else /workspace/.purl/$USER --
# never /tmp (tmpfs = RAM, and not shared between the WSL distro and its containers).  hex8 = sha256(canonical source)
# so a rerun of the same source re-syncs the same dir; short = a readable [a-z0-9_] stem (<= 24 chars).
purl_home() {
  if [ -n "${PURL_HOME:-}" ]; then echo "$PURL_HOME"
  elif [ -n "${COPILOT_AGENT_SESSION_ID:-}" ]; then echo "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
  else echo "/workspace/.purl/${USER:-$(id -un)}"; fi
}
slug() { printf %s "$1" | tr 'A-Z' 'a-z' | sed 's/[^a-z0-9]\{1,\}/_/g; s/^_//; s/_$//' | cut -c1-24 | sed 's/_$//'; }
hex8() { printf %s "$1" | sha256sum | cut -c1-8; }
# local path spellings -> one canonical /mnt/<d>/.. (C:\a\b, c:/a/b, file:///C:/a/b, /mnt/C/a/b/) ; key = lower-cased
# (Windows paths are case-insensitive), the path itself keeps its case for rsync.
canon_path() {
  local p="$1"
  case "$p" in file://*) p="${p#file://}"; p="$(printf '%b' "${p//%/\\x}")"; [[ "$p" =~ ^/[A-Za-z]: ]] && p="${p#/}" ;; esac
  p="${p//\\//}"
  if [[ "$p" =~ ^([A-Za-z]):(/.*)?$ ]]; then p="/mnt/$(tr 'A-Z' 'a-z' <<<"${BASH_REMATCH[1]}")${BASH_REMATCH[2]}"; fi
  [[ "$p" =~ ^/mnt/([A-Z])(/.*)?$ ]] && p="/mnt/$(tr 'A-Z' 'a-z' <<<"${BASH_REMATCH[1]}")${BASH_REMATCH[2]}"
  while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  printf '%s\n' "$p"
}
is_loc() {  # first arg is a local path or a OneDrive/SharePoint URL (not a recipe)
  case "$1" in
    *.json) [ -f "$1" ] && return 1 ;;
  esac
  case "$1" in
    [A-Za-z]:\\*|[A-Za-z]:/*|[A-Za-z]:|file://*|/*|./*|../*|~/*) return 0 ;;
    http://*|https://*) return 0 ;;   # SharePoint/OneDrive -> share mirror, any other -> one page (loc.sh)
  esac
  return 1
}

if [ "${1:-}" = home ]; then purl_home; exit 0; fi

# 106 X.3: my Copilot budget + usage (GHE premium_interactions + MyAISpend $) -- a JSON answer, not a recipe: two
# auths (gho_ + powerbi) outside the recipe auth enum.  No DIR: the JSON on stdout.  DIR (intent | each, prg ask):
# DIR/copilot-quota.json + the usual summary line.  COPILOT_QUOTA_CMD overrides the script (tests).
if [ "${1:-}" = quota ]; then
  q="${COPILOT_QUOTA_CMD:-$BIN/copilot-quota.sh}"
  [ -n "${2:-}" ] || exec "$q"
  mkdir -p "$2"; "$q" > "$2/copilot-quota.json"; rc=$?
  [ $rc -eq 0 ] || { rm -f "$2/copilot-quota.json"; rc=1; }  # rc 1 = no file: a failed call never lands an error JSON
  jq -nc --arg d "$2" --argjson rc $rc '{src:"quota", query:"", dir:$d, items:1, fetched:(1-$rc), skipped:0, files:(1-$rc), rc:$rc}'
  exit $rc
fi

# 106 T.1: question -> fetch targets.  Text only (no request).  A bare brand word ("Google", "Bing", "online") never
# matches: MEASURED 7/1224 askbench questions use them about the user's own data.  Each recipe owns its trigger
# phrases (`"intent"`: Perl regexes, case-insensitive), so a new recipe needs no change here or in prg.
if [ "${1:-}" = intent ]; then
  [ $# -eq 2 ] || die 2 'usage: purl.sh intent "QUESTION"'
  # 170 B.1: a recipe may name its QUERY itself (`intent_topic`: regex -> query, first hit wins; fin: "SVB" -> fin_svb)
  out="$(for r in "$HERE"/recipes/*.json; do jq -r '.name as $n | ((.intent // [])[] | "\($n)\t\(.)"),
      ((.intent_topic // {}) | to_entries[] | "\($n)\ttopic\t\(.key)\t\(.value)")' "$r"; done \
    | PURL_IQ="$2" perl -CSA -ne '
      chomp; my @f = split /\t/, $_, 4;
      if (@f == 4 && $f[1] eq "topic") { push @{$T{$f[0]}}, [$f[2], $f[3]]; next }
      my ($n, $re) = split /\t/, $_, 2; push @R, [$n, $re];
      END {
        my $q = $ENV{PURL_IQ}; my (%seen, @out);
        my $add = sub { my $t = shift; $t =~ s/[.,;:!?)\]]+$//; push @out, "$t\t" unless $t eq "" || $seen{lc $t}++ };
        my $tgt = qr{^(?:https?://|file://|[A-Za-z]:[\\/]|/|~/)};
        # quoted first: a path with spaces is only safe inside quotes
        while ($q =~ s{(["\x27`])([^"\x27`\n]+)\1}{ }) { my $x = $2; $x =~ s/^\s+|\s+$//g; $add->($x) if $x =~ $tgt }
        $add->($1) while $q =~ m{(https?://[^\s<>"\x27`]+|file://[^\s<>"\x27`]+)}g;
        $q =~ s{(?:https?|file)://\S+}{ }g;
        $add->($1) while $q =~ m{(?<![\w/])([A-Za-z]:[\\/][^\s<>"|*?]*)}g;
        while ($q =~ m{(?<![\w.:/~-])((?:/|~/)[\w.@+-]+(?:/[\w.@+-]*)+)}g) { my $p = $1; (my $e = $p) =~ s{^~}{$ENV{HOME}}; $add->($p) if -e $e }
        # several sources in one question ("arxiv papers and youtube videos about X"): each recipe reads the question
        # with the phrases of the OTHER recipes blanked, so its topic is X, not "youtube X" (106 T, parallel ruling)
        my (@hit, %done); @hit = grep { $q =~ /$_->[1]/i } @R;
        for my $r (@hit) {
          my ($n, $re) = @$r; my $qq = $q;
          for my $o (@hit) { next if $o == $r; $qq =~ s/$o->[1]/ /gi }  # also its own 2nd phrase ("on the web")
          next unless $qq =~ /($re)/i;
          if ($T{$n}) {  # 170 B.1: the recipe names its query; no key matches -> no line from this recipe
            my ($hit) = grep { $q =~ /$_->[0]/i } @{$T{$n}};
            push @out, "$n\t$hit->[1]" if $hit && !$done{$n}++;
            next;
          }
          my ($pre, $post) = (substr($qq, 0, $-[0]), substr($qq, $+[0]));
          my $topic = "";
          if ($post =~ /^\W*(?:(?:videos?|papers?|articles?|pages?|repos?|results?|docs?|and|or|&)\W*)*(?:about|on|for|of|regarding|titled|called|named|re:?)\s+(.+?)(?=\s+(?:say|says|said|tell|tells|report|reports|show|shows|mention|mentions|explain|explains|that|which|and|to|is|are|was|were)\b|[?.!,;:]|$)/i) { $topic = $1 }
          if ($topic eq "") {
            my %stop = map { $_ => 1 } qw(compare a an the what which who whom whose when where why how is are was were be been do does did can could should would will shall may might must i me my we our you your it its they them their this that these those of in on at to for from by with about into over under and or but not no find search look up get give tell show list summarize summarise please some any all paper papers article articles video videos page pages say says said mention mentions find me there here web internet online
                         atlas excel omni omini arcadia copilot wserver scout scouting implementation implementations
                         idea ideas hn compare comparison versus vs);
            # 160 scout: `reuse <case>` is a case directive (explore-case.sh row 7), never search words
            (my $q2 = "$pre $post") =~ s/\breuse\s+(?:case\s+)?[\w.-]+//gi;
            # explore-case.sh appends "(sources saved in /workspace/explore/<case>/files)": a path note, not search words
            $q2 =~ s/\(\s*sources saved in [^)]*\)//gi; $q2 =~ s{(?:/[\w.-]+){2,}/?}{}g;
            $topic = join " ", grep { !$stop{lc $_} } ($q2 =~ /([\w+#.-]+)/g);
          }
          $topic =~ s/^\s+|\s+$//g; $topic =~ s/[.]+$//; 1 while $topic =~ s/\s+(?:on|in|at|from|of|and|or|the|a|an)$//i;
          push @out, "$n\t$topic" if $topic ne "" && !$done{$n}++;  # one line per recipe (2 matching regexes)
        }
        # 106 X.3: Copilot budget / usage questions -> `quota` (a verb, not a recipe; MEASURED 0/1224 askbench hits)
        push @out, "quota\t" if $q =~ /\b(?:copilot|ghe)\s+(?:quota|budget|spend(?:ing)?|usage)\b|\b(?:my|our)\s+(?:ai|github)\s+(?:quota|budget|spend(?:ing)?|usage)\b|\b(?:ai|github)\s+(?:quota|budget|spend(?:ing)?)\b|\bpremium (?:requests|interactions)\b|\bai credits\b|\bmyaispend\b/i;
        print "$_\n" for @out;
      }')"
  [ -n "$out" ] || exit 1
  printf '%s\n' "$out"; exit 0
fi

# 106 T (user 08:46Z: "we absolutely need parallel"): many targets at once.  stdin = `TARGET<TAB>QUERY` lines (the
# `purl.sh intent` output); GNU parallel runs one purl per line, PURL_JOBS (default 4) at a time, each into its own
# <short>_<hex8> dir (no shared file -> no lock).  Stdout: each run's summary JSON line (--line-buffer, no interleave).
# Exit 0 >= 1 target landed >= 1 file, 1 none.  `_each` is the per-line worker (empty QUERY -> PATH|URL form).
if [ "${1:-}" = _each ]; then
  [ "$2" = quota ] && exec "$0" quota "$("$0" where quota)"
  if [ -n "${3:-}" ]; then exec "$0" "$2" "$3"; else exec "$0" "$2"; fi
fi
if [ "${1:-}" = each ]; then
  [ $# -eq 1 ] || die 2 'usage: purl.sh intent "Q" | purl.sh each'
  command -v parallel >/dev/null || die 2 "GNU parallel required (apt install parallel)"
  out="$(grep -v '^[[:space:]]*$' | parallel --no-notice --line-buffer --colsep '\t' -j "${PURL_JOBS:-4}" "$0" _each {1} {2})"
  [ -n "$out" ] && printf '%s\n' "$out"
  jq -e -s 'any(.[]; (.files // 0) > 0)' <<<"${out:-}" >/dev/null 2>&1; exit $?
fi

if [ "${1:-}" = where ]; then  # purl.sh where SRC|PATH|URL ["QUERY"] -> the default DIR a call would use
  shift; [ $# -ge 1 ] || die 2 'usage: purl.sh where SRC "QUERY" | purl.sh where PATH|URL'
  if is_loc "$1"; then
    case "$1" in http://*|https://*) k="$1"; b="${1%%\?*}"; b="${b%/}"; b="${b##*/}" ;;
                 *) k="$(canon_path "$1")"; case "$k" in /*) ;; *) k="$(cd "$(dirname "$k")" 2>/dev/null && pwd)/$(basename "$k")" ;; esac
                    b="${k##*/}"; k="$(tr 'A-Z' 'a-z' <<<"$k")" ;; esac
    b="$(printf '%b' "${b//%/\\x}")"
  else k="$1	${2:-}"; b="$1 ${2:-}"; fi
  echo "$(purl_home)/$(slug "$b")_$(hex8 "$k")"; exit 0
fi

if [ $# -ge 1 ] && is_loc "$1"; then  # 106 R.1/R.2: purl.sh PATH|URL [DIR]
  [ $# -le 2 ] || die 2 'usage: purl.sh PATH|URL [DIR]'
  D="${2:-$("$0" where "$1")}"
  case "$1" in
    http://*|https://*) exec "$HERE/recipes/loc.sh" url "$1" "$D" "$1" ;;
    *) c="$(canon_path "$1")"; case "$c" in /*) ;; *) c="$(cd "$(dirname "$c")" 2>/dev/null && pwd)/$(basename "$c")" ;; esac
       exec "$HERE/recipes/loc.sh" path "$c" "$D" "$1" ;;
  esac
fi

# --- fetch ------------------------------------------------------------------------------------------
[ $# -ge 2 ] || die 2 'usage: purl.sh SRC "QUERY" [DIR] [-n N]  |  purl.sh PATH|URL [DIR]  |  purl.sh check [RECIPE..]'
SRC="$1" Q="$2"; shift 2
if [ $# -ge 1 ] && [ "$1" != -n ]; then DIR="$1"; shift; else DIR="$(bash "$0" where "$SRC" "$Q")"; fi
N=10
while [ $# -gt 0 ]; do
  case "$1" in -n) N="${2:-}"; shift 2 ;; *) die 2 "unknown arg: $1" ;; esac
done
[[ "$N" =~ ^[1-9][0-9]*$ ]] || die 2 "-n wants a positive integer, got '$N'"
R="$(resolve "$SRC")"
chk="$(check_one "$R")" || die 2 "bad recipe: $chk"
RDIR="$(cd "$(dirname "$R")/.." && pwd)"   # recipes/<x>.sh resolves against the recipe's skill dir
NAME="$(jq -r .name "$R")" AUTH="$(jq -r .auth "$R")"
P="$(jq -r '.rate.parallel // 4' "$R")" RETRY="$(jq -r '.rate.retry // 3' "$R")" DELAY="$(jq -r '.rate.delay_ms // 0' "$R")"
# 106 R(b): per-transfer bounds, so one hung page becomes a fail row instead of hanging the run.  max_time caps a
# transfer; a transfer under 1 B/s for stall_s is aborted (curl 28); retries stop once max_time has elapsed.
MAXT="${PURL_MAX_TIME:-$(jq -r '.rate.max_time // 300' "$R")}" STALL="${PURL_STALL:-$(jq -r '.rate.stall_s // 30' "$R")}"

render() {  # TEMPLATE OBJ_JSON -> string with {key} replaced by OBJ[key]
  jq -rn --arg t "$1" --argjson o "$2" '$t | gsub("\\{(?<k>[A-Za-z_][A-Za-z0-9_]*)\\}"; ($o[.k] // "{\(.k)}") | tostring)'
}
# {q} = the whole query; {q1}..{q9} = its whitespace-separated words (each @uri, missing -> "")
SURL="$(render "$(jq -r .search.url "$R")" "$(jq -nc --arg q "$Q" --argjson n "$N" \
  '[$q | splits("\\s+") | select(. != "")] as $w
   | {q: ($q|@uri), n: $n} + ([range(1; 10) as $i | {key: "q\($i)", value: (($w[$i-1] // "") | @uri)}] | from_entries)')")"
[ "${PURL_DRY:-}" = 1 ] && { echo "$SURL"; exit 0; }

mkdir -p "$DIR" || die 2 "cannot create $DIR"
T="$(mktemp -d)"; chmod 700 "$T"; trap 'rm -rf "$T"' EXIT
PROG="$DIR/purl.progress.prg.json" T0="$(date -u +%FT%TZ)" FT0="" skip=0
: > "$T/items"; : > "$T/todo"; : > "$T/wo"; : > "$T/post"
STAGE="" SNAME="purl-$(tr 'A-Z' 'a-z' <<<"$NAME" | tr -c 'a-z0-9\n-' '-')"
[ -n "${PRG_STAGE_DIR:-}" ] && mkdir -p "$PRG_STAGE_DIR" 2>/dev/null && STAGE="$PRG_STAGE_DIR/stage.0.$SNAME.md"
# STATE -> rewrite $PROG (and the stage md); print the line.  n/done/fail/bytes from items, -w lines and stat.
STATE_JQ="$HB_JQ"'
  ($items | length) as $n
  | [ $wo | split("\n")[] | fromjson? | select(type == "object") ] as $w
  | ($todo | map(.file)) as $tf
  | [ $w[] | select(.filename_effective as $f | $tf | index($f)) ] as $fin
  | ([ $fin[] | select((.exitcode // 0) == 0) ] | length) as $ok
  | ([ $fin[] | select((.exitcode // 0) != 0) ] | length) as $bad0
  | (if $st == "done" then ($n - $skip - $ok) else $bad0 end) as $bad
  | ([ $sizes[] ] | add // 0) as $bytes
  | (if $n > 0 and all($items[]; (.size | type) == "number") then [ $items[].size ] | add else null end) as $expect
  | (if $el > 0 then ($bytes / $el | floor) else null end) as $bps
  | ($n - $skip - $ok - $bad) as $left
  | { src: $src, query: $q, dir: $dir, state: $st, n: (if $st == "search" then null else $n end),
      done: ($skip + $ok), fail: $bad, bytes: $bytes, expect: $expect, bps: $bps,
      eta_s: (if $st == "done" or $st == "fail" then 0
              elif $expect != null and ($bps // 0) > 0 then ((($expect - $bytes) | if . < 0 then 0 else . end) / $bps | ceil)
              elif $ok > 0 and $el > 0 then ($left * $el / $ok | ceil) else null end),
      active: (if $st == "done" or $st == "fail" then [] else [ $fin[].filename_effective ] as $ff
               | [ range(0; $todo | length) as $i | $todo[$i].file as $f | select($ff | index($f) | not)
                   | {f: ($f | split("/") | last), z: ($sizes[$i] // 0)} ]
               | (map(select(.z > 0)) + map(select(.z == 0))) | map(.f)[0:5] end),
      t0: $t0, t: $now, pid: $pid }'
progress() {
  local st="$1" el=0 f
  [ -n "$FT0" ] && el="$(awk -v a="$FT0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.3f", b - a}')"
  jq -r .file "$T/todo" | while IFS= read -r f; do stat -c %s "$f" 2>/dev/null || echo 0; done | jq -sc . > "$T/sizes"
  jq -n --arg st "$st" --arg src "$NAME" --arg q "$Q" --arg dir "$DIR" --arg t0 "$T0" --arg now "$(date -u +%FT%TZ)" \
     --argjson pid "$$" --argjson skip "$skip" --argjson el "$el" --slurpfile items "$T/items" --slurpfile todo "$T/todo" \
     --rawfile wo "$T/wo" --slurpfile sz "$T/sizes" '$sz[0] as $sizes | '"$STATE_JQ" > "$PROG.tmp.$$" \
    && mv -f "$PROG.tmp.$$" "$PROG" || { rm -f "$PROG.tmp.$$"; return 0; }
  local line; line="$(jq -r "$LINE_JQ" "$PROG")"; echo "$line"
  [ -n "$STAGE" ] || return 0
  jq -r --arg h "$SNAME" --arg line "$line" "$HB_JQ"'"### \($h)\n\n| state | done | fail | bytes | rate | eta | active |\n|---|---|---|---|---|---|---|\n| \(.state) | \(.done)/\(.n // "?") | \(.fail) | \(.bytes | hb) | \(.bps | hb)/s | \(if .eta_s == null then "?" else "\(.eta_s)s" end) | \(.active | join(" "))|\n\n`\($line)`\n"' \
     "$PROG" > "$T/stage.md" 2>/dev/null || return 0
  cmp -s "$T/stage.md" "$STAGE" && return 0
  cp "$T/stage.md" "$(dirname "$STAGE")/.$(basename "$STAGE").$$" && mv -f "$(dirname "$STAGE")/.$(basename "$STAGE").$$" "$STAGE"
}
die() { echo "purl: $2" >&2; progress fail >&2; exit "$1"; }
progress search >/dev/null
: > "$T/hdr"
if [ "$AUTH" != none ]; then
  TOK="$(${PURL_TOKEN_CMD:-$BIN/fleet-token.sh} "$AUTH" 2>/dev/null | tr -d '\r\n')"
  [ -n "$TOK" ] || die 3 "auth '$AUTH': empty token from ${PURL_TOKEN_CMD:-fleet-token.sh}"
  printf 'header = %s\n' "$(jq -n --arg h "Authorization: Bearer $TOK" '$h')" >> "$T/hdr"; unset TOK
fi
hdrs() { jq -r --arg k "$1" '.[$k].headers // [] | .[] | "header = \(tojson)"' "$R" >> "$2"; }

# search: one request; the body goes to `items`
cp "$T/hdr" "$T/s.cfg"; hdrs search "$T/s.cfg"
printf 'url = %s\noutput = %s\n' "$(jq -n --arg u "$SURL" '$u')" "$(jq -n --arg o "$T/body" '$o')" >> "$T/s.cfg"
ITEMS="$(jq -r .search.items "$R")" SRC_RC=0
# 106 R(a): a recipes/ items command may not need the search body (onedrive.sh: the local mount); so a failed
# search hands it an EMPTY body + PURL_SEARCH_RC != 0 and the command decides.  A jq items expression still dies.
curl -sS --fail -L --retry "$RETRY" --retry-all-errors --connect-timeout 15 --max-time 30 --retry-max-time 60 -K "$T/s.cfg" || SRC_RC=$?
if [ "$SRC_RC" != 0 ]; then
  [[ "$ITEMS" == recipes/* ]] || die 1 "search failed: $SURL"
  echo "purl: search failed (curl $SRC_RC): $SURL -- items command gets an empty body" >&2; : > "$T/body"
fi
if [[ "$ITEMS" == recipes/* ]]; then
  read -r -a cmd <<<"$ITEMS"
  (cd "$RDIR" && PURL_Q="$Q" PURL_SEARCH_RC="$SRC_RC" PURL_N="$N" "${cmd[@]}") < "$T/body" > "$T/items.raw" \
    || die 1 "items command failed: $ITEMS$([ "$SRC_RC" = 0 ] || echo " (search failed: $SURL)")"
else
  jq -c --arg q "$Q" "$ITEMS" "$T/body" > "$T/items.raw" || die 2 "items jq failed: $ITEMS"
fi
# normalise: {url,name,ext,file}; name -> a safe file stem; first N with a url
jq -c --arg ext "$(jq -r .fetch.ext "$R")" --arg dir "$DIR" '
  select(type == "object" and (.url|type) == "string")
  | .name = ((.name // (.url | sub("[?#].*$"; "") | split("/") | map(select(. != "")) | last) // "item") | tostring
             | gsub("[^A-Za-z0-9._-]+"; "_") | .[0:120] | sub("^[._]+"; "") | if . == "" then "item" else . end
             # bin2md skips every name containing ".prg." (its own outputs): a source doc named x.prg.md, or a
             # stem ending ".prg" + ".<ext>", would be fetched and then silently never read -> "_prg"
             | gsub("\\.prg(?=\\.|$)"; "_prg"))
  | .ext = (.ext // $ext) | .file = "\($dir)/\(.name).\(.ext)"' "$T/items.raw" | head -n "$N" > "$T/items"
[ -s "$T/items" ] || die 1 "0 items for '$Q' from $NAME"

# skip: the file exists and its sha256 equals its manifest row
MAN="$DIR/purl.prg.jsonl"; touch "$MAN"
FURL="$(jq -r .fetch.url "$R")"
cp "$T/hdr" "$T/f.cfg"; hdrs fetch "$T/f.cfg"
: > "$T/todo"; skip=0
while IFS= read -r it; do
  f="$(jq -r .file <<<"$it")"
  if [ -s "$f" ]; then
    have="$(sha256sum "$f" | cut -d' ' -f1)"
    if [ -n "$(jq -c --arg f "$f" --arg h "$have" 'select(.file == $f and .sha256 == $h)' "$MAN" 2>/dev/null)" ]; then
      skip=$((skip + 1))
      jq -e --arg f "$f" 'select(.file == $f and .post == true and .fail != null)' "$MAN" >/dev/null 2>&1 && echo "$f" >> "$T/post"
      continue
    fi
  fi
  u="$(render "$FURL" "$it")"
  jq -c --arg u "$u" '.furl = $u' <<<"$it" >> "$T/todo"
  printf 'url = %s\noutput = %s\n' "$(jq -n --arg u "$u" '$u')" "$(jq -n --arg o "$f" '$o')" >> "$T/f.cfg"
done < "$T/items"

# fetch: ONE curl, one config, one url/output block per item
fetched=0 now="$(date -u +%FT%TZ)"
if [ -s "$T/todo" ]; then
  # --parallel + --retry-all-errors + one failed transfer HANGS curl 8.18.0 (MEASURED 106/P: file:// 37 and http 404 both
  # rc 124 under timeout; --retry alone, or sequential, exit 22/37).  So parallel keeps --retry (transient: timeout,
  # 408/429/5xx) and drops --retry-all-errors; the sequential --rate path keeps both.
  # 106 R(b) MEASURED (curl 8.18.0, a server that sends 10 B then stalls): --parallel + --retry + a curl-28 timeout
  # (--speed-time or --max-time) ALSO hangs forever (rc 124 under timeout 40/60; sequential exits 28).  The hang is the
  # RETRY of a timed-out transfer, so parallel gets --retry-max-time below the shortest timeout: a quick 408/429/5xx
  # is still retried, a timed-out transfer is not -> exit 28 -> fail row (rc 28 in 7-12 s, measured).
  if [ "$DELAY" -gt 0 ]; then mode=(--rate "$(( 3600000 / DELAY ))/h" --retry-all-errors --retry-max-time "$MAXT")
  else rmt=$(( STALL < MAXT ? STALL : MAXT )); [ "$rmt" -lt 20 ] || rmt=20; rmt=$(( rmt - 1 )); [ "$rmt" -ge 1 ] || rmt=1
       mode=(--parallel --parallel-max "$P" --retry-max-time "$rmt"); fi
  # stdbuf -oL: curl block-buffers -w into a file (MEASURED 106/P: 3 lines land only at exit without it)
  LB=(); command -v stdbuf > /dev/null && LB=(stdbuf -oL)
  FT0="$(date +%s.%N)"; TICK="${PURL_TICK:-2}"
  LOGMS="$(awk -v s="${PURL_LOG:-10}" 'BEGIN{printf "%d", s * 1000}')"; lastlog=0
  "${LB[@]}" curl -sS --fail -L --retry "$RETRY" -C - "${mode[@]}" --connect-timeout 20 --max-time "$MAXT" \
       --speed-limit 1 --speed-time "$STALL" \
       -w '%{json}\n' -K "$T/f.cfg" > "$T/wo" 2> "$T/err" &
  cpid=$!
  # 106 R(b) watchdog: curl 8.18.0 --parallel still hung once on a live page (www.microsoft.com, 0 B landed, rc 124 at
  # 120 s despite --speed-time 30).  So the shell owns the deadline too: no new byte on disk for WD s (stall_s + 15,
  # PURL_WATCHDOG) -> kill curl; transfers that finished keep their -w row, the rest become fail rows below.
  WD="${PURL_WATCHDOG:-$(( STALL + 15 ))}"; wb=-1; wt=$(date +%s); WDK=0
  while kill -0 "$cpid" 2>/dev/null; do
    line="$(progress fetch)"; nowms=$(( $(date +%s%N) / 1000000 ))
    if [ $(( nowms - lastlog )) -ge "$LOGMS" ]; then echo "$line" >&2; lastlog=$nowms; fi
    b="$(jq -r .file "$T/todo" | xargs -d '\n' stat -c %s 2>/dev/null | awk '{s+=$1} END{print s+0}')"
    if [ "$b" != "$wb" ]; then wb=$b; wt=$(date +%s)
    elif [ $(( $(date +%s) - wt )) -ge "$WD" ]; then
      echo "purl: watchdog: no bytes for ${WD}s -> kill curl" >&2; kill "$cpid" 2>/dev/null; sleep 1; kill -9 "$cpid" 2>/dev/null
      WDK=1; break
    fi
    sleep "$TICK"
  done
  wait "$cpid" 2>/dev/null
  [ -s "$T/err" ] && sed 's/^/purl: curl: /' "$T/err" >&2
  now="$(date -u +%FT%TZ)"
  while IFS= read -r it; do
    f="$(jq -r .file <<<"$it")"; [ -s "$f" ] || continue
    code="$(jq -r --arg f "$f" 'select(.filename_effective == $f) | .http_code // 0' "$T/wo" 2>/dev/null | tail -1)"
    ok="$(jq -r --arg f "$f" 'select(.filename_effective == $f) | .exitcode // 0' "$T/wo" 2>/dev/null | tail -1)"
    [ "${ok:-0}" = 0 ] || { echo "purl: $f: curl exit $ok" >&2; continue; }  # fail row below
    jq -nc --arg src "$NAME" --arg q "$Q" --argjson it "$it" --arg t "$now" \
       --argjson bytes "$(stat -c %s "$f")" --argjson http "${code:-0}" --arg sha "$(sha256sum "$f" | cut -d' ' -f1)" \
       '{src: $src, query: $q, url: $it.furl, file: $it.file, bytes: $bytes, http: $http, sha256: $sha, t: $t}' >> "$MAN"
    fetched=$((fetched + 1)); echo "$f" >> "$T/post"
  done < "$T/todo"
  # 106 R(b): one FAIL ROW per transfer that did not land: {src,query,url,file,fail,http,t}, no sha256, so a re-run
  # still fetches it.  curl exit 28 = timed out / stalled (max_time, stall_s).  Partial bytes stay for -C - resume.
  while IFS= read -r it; do
    f="$(jq -r .file <<<"$it")"
    w="$(jq -c --arg f "$f" 'select(.filename_effective == $f)' "$T/wo" 2>/dev/null | tail -1)"; [ -n "$w" ] || w='{}'
    ok="$(jq -r '.exitcode // 0' <<<"$w")"
    [ -s "$f" ] && [ "$ok" = 0 ] && continue
    why="$(jq -r --arg mt "$MAXT" --arg st "$STALL" --arg wd "$WDK" --arg wds "$WD" 'if . == {} then (if $wd == "1" then "watchdog: no bytes for \($wds)s, curl killed" else "no transfer (curl ended before it)" end)
            elif .exitcode == 28 then "curl 28 timeout (max_time \($mt)s / stalled \($st)s)"
            else "curl \(.exitcode // 0) http \(.http_code // 0) \(.errormsg // "" | .[0:120])" end' <<<"$w")"
    [ "$ok" = 0 ] && [ "$w" != '{}' ] && why="empty file (http $(jq -r '.http_code // 0' <<<"$w"))"
    echo "purl: fail row: $f: $why" >&2
    jq -nc --arg src "$NAME" --arg q "$Q" --argjson it "$it" --arg t "$now" --arg why "$why" \
       --argjson http "$(jq -r '.http_code // 0' <<<"$w")" \
       '{src: $src, query: $q, url: $it.furl, file: $it.file, fail: $why, http: $http, t: $t}' >> "$MAN"
  done < "$T/todo"
fi
# fetch.post: a recipes/ command run once per file fetched this run (e.g. github.sh unpack FILE)
POST="$(jq -r '.fetch.post // empty' "$R")"
if [[ "$POST" == recipes/* ]]; then
  read -r -a pcmd <<<"$POST"
  # 106 R(c): a failed post is a FAIL ROW {file, post: true, fail: <its last stderr line>} (e.g. the missing tool),
  # and a skipped file whose last post failed gets the post again, so installing the tool and re-running fixes it.
  while IFS= read -r f; do
    [ -s "$f" ] || continue
    # 160 A: PURL_ITEM = this file's normalised item (its search-hit fields, e.g. github's .meta), so a post can
    # write search metadata (stars, points, citations) into the md front matter without another request.
    pit="$(jq -c --arg f "$f" 'select(.file == $f)' "$T/items" | head -1)"
    if (cd "$RDIR" && PURL_ITEM="${pit:-"{}"}" "${pcmd[@]}" "$f") 2> "$T/perr"; then
      cat "$T/perr" >&2
      jq -nc --arg src "$NAME" --arg q "$Q" --arg f "$f" --arg t "$now" '{src: $src, query: $q, file: $f, post: true, t: $t}' >> "$MAN"
    else prc=$?
      cat "$T/perr" >&2; why="$(grep -v '^\s*$' "$T/perr" | tail -1 | cut -c1-200)"
      echo "purl: post failed: $POST $f" >&2
      jq -nc --arg src "$NAME" --arg q "$Q" --arg f "$f" --arg t "$now" --arg why "post rc $prc: ${why:-no stderr}" \
         '{src: $src, query: $q, file: $f, post: true, fail: $why, t: $t}' >> "$MAN"
    fi
  done < "$T/post"
elif [ -n "$POST" ]; then die 2 "fetch.post must start with recipes/: $POST"; fi
# one row per file (and one per file's post), the latest wins
[ -s "$MAN" ] && jq -c -s 'reverse | unique_by([.file, (.post // false)]) | .[]' "$MAN" > "$T/man" && mv "$T/man" "$MAN"

files=$((skip + fetched))
# 106 Q.3: DIR is corpus-ready when purl exits -- `bin2md --corpus DIR` (the *.prg.* sidecars + case.prg.db) so
# `/prg ask DIR` needs no manual step.  PURL_NO_CORPUS=1 opts out (corpus null); no bin2md -> corpus 127.
CORPUS=null
if [ "$files" -gt 0 ] && [ "${PURL_NO_CORPUS:-}" != 1 ]; then
  if command -v bin2md > /dev/null; then bin2md --corpus "$DIR" > /dev/null 2> "$T/b2m"; CORPUS=$?
    [ "$CORPUS" = 0 ] || { tail -3 "$T/b2m" | sed 's/^/purl: bin2md: /' >&2; echo "purl: bin2md --corpus $DIR rc $CORPUS" >&2; }
  else CORPUS=127; echo "purl: bin2md not on PATH; run bin2md --corpus $DIR before /prg ask" >&2; fi
fi
jq -nc --arg src "$NAME" --arg q "$Q" --arg dir "$DIR" --argjson items "$(wc -l < "$T/items")" \
   --argjson fetched "$fetched" --argjson skipped "$skip" --argjson files "$files" --argjson corpus "$CORPUS" \
   '{src: $src, query: $q, dir: $dir, items: $items, fetched: $fetched, skipped: $skipped, files: $files, corpus: $corpus}'
if [ "$files" -gt 0 ]; then progress done >&2; else progress fail >&2; exit 1; fi
