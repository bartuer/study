#!/usr/bin/env bash
# 106/A.4 -- purl engine, offline.  Every URL is file:// (curl reads it), so no network.
#   search JSON -> 3 items -> 3 files + 3 manifest rows; re-run fetches 0; a truncated file
#   resumes (-C -); a bad recipe makes `check` exit 2; bin2md --corpus DIR does not read purl.prg.jsonl.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; PURL="$HERE/../purl.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0 fail=0
ok()  { if eval "$2"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1  [$2]"; fail=$((fail+1)); fi; }

# fixture recipe with absolute file:// paths; the stem must equal .name
mkdir -p "$T/r"; sed "s#@FIX@#$HERE/fixture#g" "$HERE/fixture/fixture.json" > "$T/r/fixture.json"
D="$T/out"

# 1 check: the fixture recipe and the shipped recipes pass
ok "check fixture recipe" '"$PURL" check "$T/r/fixture.json" > "$T/c1" && grep -q "^ok	fixture	none	" "$T/c1"'
ok "check shipped recipes (rc 0, one line each)" '"$PURL" check > "$T/c0"; [ $? = 0 ] && [ "$(wc -l < "$T/c0")" = "$(find "$HERE/../recipes" -maxdepth 1 -name "*.json" 2>/dev/null | wc -l)" ]'

# 2 search -> 3 items -> 3 files + 3 manifest rows
"$PURL" "$T/r/fixture.json" "a b&c" "$D" -n 3 > "$T/run1" 2> "$T/err1"; rc=$?
ok "run1 rc 0" '[ $rc = 0 ]'
ok "run1 3 files" '[ "$(ls "$D" | grep -v "\.prg\." | grep -c "\.md$")" = 3 ] && cmp -s "$D/Doc_One.md" "$HERE/fixture/doc1.md" && cmp -s "$D/Doc_Three.md" "$HERE/fixture/doc3.md"'
ok "run1 fetched 3" '[ "$(jq .fetched "$T/run1")" = 3 ]'
ok "manifest 3 rows, all keys" '[ "$(jq -c "select(has(\"src\") and has(\"query\") and has(\"url\") and has(\"file\") and has(\"bytes\") and has(\"http\") and has(\"sha256\") and has(\"t\"))" "$D/purl.prg.jsonl" | wc -l)" = 3 ]'
ok "manifest sha256 = file sha256" '[ -z "$(jq -r "\"\(.sha256)  \(.file)\"" "$D/purl.prg.jsonl" | sha256sum -c --quiet 2>&1)" ]'
ok "query rendered with @uri" 'PURL_DRY=1 "$PURL" "$T/r/fixture.json" "a b&c" "$D" -n 3 | grep -q "?q=a%20b%26c&n=3$"'

# 2b (106 I) {q1}..{q9} = query words, each @uri (a / becomes %2F), missing -> ""; items jq sees $q
mkdir -p "$T/r/w"; jq '.search.url |= sub("\\?q=\\{q\\}"; "?a={q1}&b={q2}&c={q3}")' "$T/r/fixture.json" > "$T/r/w/fixture.json"
ok "{q1}..{q9} words rendered" 'PURL_DRY=1 "$PURL" "$T/r/w/fixture.json" "  o/p  42 " "$D" -n 3 | grep -q "?a=o%2Fp&b=42&c=&n=3$"'
mkdir -p "$T/r/q"; jq '.search.items = "\(.search.items) | select(.name == $q)"' "$T/r/fixture.json" > "$T/r/q/fixture.json"
ok "items jq gets \$q" '"$PURL" "$T/r/q/fixture.json" "Doc Two" "$T/oq" -n 3 > "$T/runq" 2> "$T/stderr"; [ "$(jq .items "$T/runq")" = 1 ] && [ -s "$T/oq/Doc_Two.md" ]'

# 3 re-run fetches 0
"$PURL" "$T/r/fixture.json" "a b&c" "$D" -n 3 > "$T/run2" 2>> "$T/stderr"; rc=$?
ok "re-run rc 0, fetched 0, skipped 3" '[ $rc = 0 ] && [ "$(jq .fetched "$T/run2")" = 0 ] && [ "$(jq .skipped "$T/run2")" = 3 ]'
ok "manifest still 3 rows" '[ "$(wc -l < "$D/purl.prg.jsonl")" = 3 ]'

# 4 a truncated file resumes
#   the kept 8 bytes (doc2's heading line) are a MARKER, not the real prefix: a true resume (-C -) keeps them and appends
#   byte 11.., a full re-download would overwrite them -- so this tells the two apart.
printf '# MARK!\n' > "$D/Doc_Two.md"; { printf '# MARK!\n'; tail -c +9 "$HERE/fixture/doc2.md"; } > "$T/want2"
"$PURL" "$T/r/fixture.json" "a b&c" "$D" -n 3 > "$T/run3" 2>> "$T/stderr"; rc=$?
ok "truncated: fetched 1, resumed from byte 9" '[ $rc = 0 ] && [ "$(jq .fetched "$T/run3")" = 1 ] && cmp -s "$D/Doc_Two.md" "$T/want2"'
ok "truncated: manifest 3 rows, sha matches" '[ "$(wc -l < "$D/purl.prg.jsonl")" = 3 ] && [ -z "$(jq -r "\"\(.sha256)  \(.file)\"" "$D/purl.prg.jsonl" | sha256sum -c --quiet 2>&1)" ]'

# 5 a bad recipe makes check exit 2 (and the fetch path refuses it with 2 too)
jq 'del(.from) | .auth = "nope"' "$T/r/fixture.json" > "$T/r/bad.json"; jq '.name = "bad"' "$T/r/bad.json" > "$T/x" && mv "$T/x" "$T/r/bad.json"
"$PURL" check "$T/r/bad.json" > "$T/c2"; rc=$?
ok "bad recipe: check rc 2, names both faults" '[ $rc = 2 ] && grep -q "from missing" "$T/c2" && grep -q "auth=\"nope\" not in none|ado|kusto|graph" "$T/c2"'
jq '.from = []' "$T/r/fixture.json" > "$T/r/empty.json"; jq '.name="empty"' "$T/r/empty.json" > "$T/x" && mv "$T/x" "$T/r/empty.json"
ok "bad recipe: from[] empty -> rc 2" '"$PURL" check "$T/r/empty.json" > /dev/null; [ $? = 2 ]'
jq 'del(.fetch.ext)' "$T/r/fixture.json" > "$T/r/noext.json"; jq '.name="noext"' "$T/r/noext.json" > "$T/x" && mv "$T/x" "$T/r/noext.json"
ok "bad recipe: fetch.ext missing -> rc 2" '"$PURL" check "$T/r/noext.json" | grep -q "fetch.ext missing"; [ ${PIPESTATUS[0]} = 2 ]'
echo '{' > "$T/r/broken.json"
ok "bad recipe: not JSON -> rc 2" '"$PURL" check "$T/r/broken.json" > /dev/null; [ $? = 2 ]'
ok "bad recipe: fetch refuses rc 2" '"$PURL" "$T/r/bad.json" q "$T/o2" > /dev/null 2>&1; [ $? = 2 ]'
ok "bad usage rc 2" '"$PURL" "$T/r/fixture.json" q "$T/o3" -n x > /dev/null 2>&1; [ $? = 2 ]'

# 6 auth != none with an empty token -> rc 3; no items -> rc 1
mkdir -p "$T/r/a"; jq '.auth = "graph"' "$T/r/fixture.json" > "$T/r/a/fixture.json"
ok "auth: empty token -> rc 3" 'PURL_TOKEN_CMD=true "$PURL" "$T/r/a/fixture.json" q "$T/o4" > /dev/null 2>&1; [ $? = 3 ]'
mkdir -p "$T/r/z"; jq '.search.items = ".hits[] | select(false)"' "$T/r/fixture.json" > "$T/r/z/fixture.json"
ok "0 items -> rc 1" '"$PURL" "$T/r/z/fixture.json" q "$T/o5" > /dev/null 2>&1; [ $? = 1 ]'

# 6b rate.delay_ms > 0 takes the sequential curl --rate path, same result
mkdir -p "$T/r/d"; jq '.rate.delay_ms = 100' "$T/r/fixture.json" > "$T/r/d/fixture.json"
ok "delay_ms path: 3 files" '"$PURL" "$T/r/d/fixture.json" q "$T/o6" -n 3 > "$T/run6" 2>> "$T/stderr" && [ "$(jq .fetched "$T/run6")" = 3 ] && [ "$(wc -l < "$T/o6/purl.prg.jsonl")" = 3 ]'

# 6c items as a command (value starts with recipes/): resolved against the recipe's skill dir
mkdir -p "$T/k/recipes"; jq '.search.items = "recipes/fixture.sh items"' "$T/r/fixture.json" > "$T/k/recipes/fixture.json"
printf '#!/usr/bin/env bash\n[ "$1" = items ] || exit 2\njq -c --arg d "%s" ".hits[0:2][] | {url: (\\"file://\\" + \\$d + \\"/\\" + .path), name: .path}"\n' "$HERE/fixture" > "$T/k/recipes/fixture.sh"; chmod +x "$T/k/recipes/fixture.sh"
ok "items command: 2 files" '"$PURL" "$T/k/recipes/fixture.json" q "$T/o7" > "$T/run7" 2>> "$T/stderr" && [ "$(jq .files "$T/run7")" = 2 ] && cmp -s "$T/o7/doc1.md.md" "$HERE/fixture/doc1.md"'

# 6d bin2md skips *.prg.* (its own outputs): a fetched name must never contain ".prg." (stem "x.prg" + ".md", or "a.prg.b")
mkdir -p "$T/r/g"; jq '.search.items = ".hits[0:2][] | {url: \"file://'"$HERE"'/fixture/\\(.path)\", name: (if .path == \"doc1.md\" then \"notes.prg\" else \"a.prg.prg.b\" end)}"' "$T/r/fixture.json" > "$T/r/g/fixture.json"
ok ".prg. names sanitised: notes_prg.md, a_prg_prg.b.md" 'PURL_NO_CORPUS=1 "$PURL" "$T/r/g/fixture.json" q "$T/og" > /dev/null 2>> "$T/stderr" && [ -s "$T/og/notes_prg.md" ] && [ -s "$T/og/a_prg_prg.b.md" ] && [ -z "$(ls "$T/og" | grep -v "^purl\." | grep -F .prg.)" ]'

# 6e (106 Q.3) purl ends with bin2md --corpus DIR: sidecars exist with no manual call; .corpus = rc; opt-out -> null
if command -v bin2md > /dev/null; then
  "$PURL" "$T/r/fixture.json" q "$T/oc" -n 3 > "$T/runc" 2>> "$T/stderr"
  ok "Q.3 corpus: rc 0 in summary, 3 *.md.prg.jsonl, no manual bin2md" '[ "$(jq .corpus "$T/runc")" = 0 ] && [ "$(ls "$T/oc"/*.md.prg.jsonl | wc -l)" = 3 ]'
  PURL_NO_CORPUS=1 "$PURL" "$T/r/fixture.json" q "$T/oc2" -n 3 > "$T/runc2" 2>> "$T/stderr"
  ok "Q.3 PURL_NO_CORPUS=1: corpus null, no sidecar" '[ "$(jq .corpus "$T/runc2")" = null ] && ! ls "$T/oc2"/*.md.prg.jsonl > /dev/null 2>&1'
fi

# 6f (106 Q.2/Q.4) github.sh unpack: tree in DIR/.purl/<stem>/, only flat links in DIR; prg-silo sees 0 collisions;
#    a doc-less tarball -> tree removed, rc 3 "0 docs"; PURL_MIN_STARS filters in the github items jq
GH="$HERE/../recipes/github.sh" G="$T/gh"; mkdir -p "$G" "$T/src/o-r-sha/docs" "$T/src/o-z-sha/src"
printf '# readme\n\n| a | b |\n|---|---|\n| 1 | 2 |\n' > "$T/src/o-r-sha/README.md"; printf 'guide\n' > "$T/src/o-r-sha/docs/guide.txt"
printf 'int main(){}\n' > "$T/src/o-r-sha/main.c"; printf 'int x;\n' > "$T/src/o-z-sha/src/x.c"
tar czf "$G/o__r.prg.tar.gz" -C "$T/src" o-r-sha; tar czf "$G/o__z.prg.tar.gz" -C "$T/src" o-z-sha
mkdir -p "$G/o__r"; echo stale > "$G/o__r/old.md"   # a pre-Q.2 tree beside the links is removed
"$GH" unpack "$G/o__r.prg.tar.gz" 2>> "$T/stderr"; rc=$?
ok "Q.2 unpack: rc 0, tree in .purl/o__r, 2 flat links, no DIR/o__r" '[ $rc = 0 ] && [ -f "$G/.purl/o__r/main.c" ] && [ ! -e "$G/o__r" ] && [ "$(ls "$G" | grep -c "^o__r__")" = 2 ] && [ -s "$G/o__r__docs__guide.txt" ]'
"$GH" unpack "$G/o__z.prg.tar.gz" 2> "$T/errz"; rc=$?
ok "Q.4 0-doc tree: rc 3, says 0 docs, tree gone, no link" '[ $rc = 3 ] && grep -q "0 docs" "$T/errz" && [ ! -e "$G/.purl/o__z" ] && [ -z "$(ls "$G" | grep "^o__z__")" ]'
SILO="$HERE/../../prg/prg-silo.sh"
if command -v bin2md > /dev/null && [ -x "$SILO" ]; then
  s0=$(date +%s); COPILOT_AGENT_SESSION_ID=purltest HOME="$T/home" "$SILO" corpus "$G" > "$T/silo" 2> "$T/siloerr"; rc=$?; el=$(( $(date +%s) - s0 ))
  ok "Q.2 prg-silo corpus: rc 0, 0 collides, < 10 s, links only" '[ $rc = 0 ] && ! grep -q collides "$T/siloerr" && [ $el -lt 10 ] && [ -z "$(ls "$(cat "$T/silo")" | grep -E "main\.c|^\.purl")" ]'
  rm -rf "$(cat "$T/silo")" "$(cat "$T/silo").lock"
fi
ok "Q.4 PURL_MIN_STARS: github items jq keeps stars >= N" '[ "$(jq -nc "{items: [{full_name: \"a/b\", stargazers_count: 2}, {full_name: \"c/d\", stargazers_count: 9}]}" | PURL_MIN_STARS=5 jq -c "$(jq -r .search.items "$HERE/../recipes/github.json")" | jq -r .name)" = c__d ] && [ "$(jq -nc "{items: [{full_name: \"a/b\", stargazers_count: 0}]}" | jq -c "$(jq -r .search.items "$HERE/../recipes/github.json")" | wc -l)" = 1 ]'

# 160 A: search sources with numbers -- hackernews, openalex, github meta (fixtures cut from live responses 2026-11-10)
HN="$HERE/../recipes/hackernews.sh"; OA="$HERE/../recipes/openalex.sh"; FX="$HERE/fixture"
"$HN" items < "$FX/hn-search.json" > "$T/hni" 2> "$T/stderr"; rc=$?
ok "160 A.1 hn items: rc 0, story -> items/<id> + meta numbers" '[ $rc = 0 ] && [ "$(jq -sc ".[0] | [.url, .name, .meta.points, .meta.num_comments]" "$T/hni")" = "[\"https://hn.algolia.com/api/v1/items/49717558\",\"hn_49717558\",1989,520]" ]'
ok "160 A.1 hn items: github/arxiv link joins as github_o__r / arxiv_<id> (vN dropped)" '[ "$(jq -r "select(.ext == \"html\") | .name" "$T/hni" | tr "\n" " ")" = "github_o__r arxiv_1706.03762 " ] && [ "$(jq -sr "map(select(.name == \"hn_1001\"))[0].meta.github" "$T/hni")" = o/r ]'
mkdir -p "$T/hn"; cp "$FX/hn-item.json" "$T/hn/hn_49717558.prg.json"
PURL_ITEM="$(head -1 "$T/hni")" "$HN" text "$T/hn/hn_49717558.prg.json"; rc=$?; M="$T/hn/hn_49717558.md"
ok "160 A.1 hn text: front matter points/num_comments/created_at/objectID" '[ $rc = 0 ] && head -1 "$M" | grep -qx -- --- && grep -qx "points: 1989" "$M" && grep -qx "num_comments: 520" "$M" && grep -qx "created_at: \"2026-09-15T19:25:03.000Z\"" "$M" && grep -qx "objectID: \"49717558\"" "$M"'
ok "160 A.1 hn text: 4 comments, HTML unescaped + tags dropped" 'grep -qx "## Comments (4)" "$M" && grep -q "& it'"'"'s fine" "$M" && ! grep -q "<i>" "$M"'
cp "$FX/hn-item.json" "$T/hn/hn_2.prg.json"; PURL_ITEM= "$HN" text "$T/hn/hn_2.prg.json"
ok "160 A.1 hn text without PURL_ITEM: num_comments = the tree count" 'grep -qx "num_comments: 4" "$T/hn/hn_2.md"'
ok "160 A.2 openalex items jq: W id -> works/<W>?select=..., name oa_<W>" '[ "$(jq -c "$(jq -r .search.items "$HERE/../recipes/openalex.json")" "$FX/openalex-search.json" | jq -sr "map(.name) | join(\" \")")" = "oa_W2626778328 oa_W3163652268" ] && jq -c "$(jq -r .search.items "$HERE/../recipes/openalex.json")" "$FX/openalex-search.json" | head -1 | grep -q "works/W2626778328?.*select=.*cited_by_count.*abstract_inverted_index"'
mkdir -p "$T/oa"; cp "$FX/openalex-work.json" "$T/oa/oa_W2626778328.prg.json"; "$OA" text "$T/oa/oa_W2626778328.prg.json"; rc=$?; M="$T/oa/oa_W2626778328.md"
ok "160 A.2 openalex text: cited_by_count, year, arxiv join key, doi, concepts" '[ $rc = 0 ] && grep -qx "cited_by_count: 135148" "$M" && grep -qx "publication_year: 2017" "$M" && grep -qx "arxiv: \"1706.03762\"" "$M" && grep -qx "doi: \"10.48550/arxiv.1706.03762\"" "$M" && grep -q "^concepts: \[\"Computer science\"" "$M"'
ok "160 A.2 openalex text: abstract rebuilt in position order" 'grep -qx "The dominant sequence transduction models are based on the Transformer." "$M"'
jq "del(.doi, .ids.doi) | .locations = [{landing_page_url: \"https://arxiv.org/pdf/2010.13154v2\"}] | .abstract_inverted_index = null" "$FX/openalex-work.json" > "$T/oa/oa_W2.prg.json"; "$OA" text "$T/oa/oa_W2.prg.json"
ok "160 A.2 openalex: arxiv id from a pdf location, no abstract ok" 'grep -qx "arxiv: \"2010.13154\"" "$T/oa/oa_W2.md" && grep -qx "doi: null" "$T/oa/oa_W2.md" && grep -qx "(no abstract)" "$T/oa/oa_W2.md"'
# whole engine offline: the shipped recipe with its URLs pointed at the fixtures (file://), post via PURL_ITEM
SK="$T/sk"; mkdir -p "$SK/recipes"; cp "$HN" "$OA" "$SK/recipes/"
printf '#!/usr/bin/env bash\n"$(dirname "$0")/hackernews.sh" items | sed "s#https://hn.algolia.com/api/v1/items/[0-9]*#file://%s/hn-item.json#; s#\\"https://[^\\"]*\\", \\"name\\": \\"\\(github\\|arxiv\\)_#\\"file://%s/doc1.md\\", \\"name\\": \\"\\1_#"\n' "$FX" "$FX" > "$SK/recipes/hnfix.sh"; chmod +x "$SK/recipes/hnfix.sh"
jq --arg u "file://$FX/hn-search.json?q={q}&n={n}" '.search.url = $u | .search.items = "recipes/hnfix.sh"' "$HERE/../recipes/hackernews.json" > "$SK/recipes/hackernews.json"
PURL_NO_CORPUS=1 "$PURL" "$SK/recipes/hackernews.json" jev "$T/hnrun" -n 5 > "$T/hnr" 2> "$T/hnerr"; rc=$?
ok "160 A.1 purl hackernews offline: rc 0, 5 files, hn_<id>.md with the hit numbers, joined link fetched" '[ $rc = 0 ] && [ "$(jq .files "$T/hnr")" = 5 ] && grep -qx "points: 1989" "$T/hnrun/hn_49717558.md" && grep -qx "num_comments: 7" "$T/hnrun/hn_1001.md" && grep -qx "github: \"o/r\"" "$T/hnrun/hn_1001.md" && [ -s "$T/hnrun/github_o__r.html" ] && ! grep -q "fail" "$T/hnrun/purl.prg.jsonl"'
jq --arg u "file://$FX/openalex-search.json?q={q}&n={n}" --arg w "file://$FX/openalex-work.json" '.search.url = $u | .search.items |= sub("\"https://api.openalex.org/works/[^\"]*\""; "\"\($w)?\\($w)\"")' "$HERE/../recipes/openalex.json" > "$SK/recipes/openalex.json"
PURL_NO_CORPUS=1 "$PURL" "$SK/recipes/openalex.json" attention "$T/oarun" -n 2 > "$T/oar" 2> "$T/oaerr"; rc=$?
ok "160 A.2 purl openalex offline: rc 0, 2 works -> oa_<W>.md with cited_by_count" '[ $rc = 0 ] && [ "$(jq .files "$T/oar")" = 2 ] && grep -qx "cited_by_count: 135148" "$T/oarun/oa_W3163652268.md" && grep -qx "cited_by_count: 135148" "$T/oarun/oa_W2626778328.md"'
ok "160 A.3 github items jq: meta stars/pushed_at/forks/license/topics" '[ "$(jq -nc "{items: [{full_name: \"a/b\", stargazers_count: 7, forks_count: 2, open_issues_count: 1, pushed_at: \"2026-11-01T00:00:00Z\", license: {spdx_id: \"MIT\"}, topics: [\"x\"]}]}" | jq -c "$(jq -r .search.items "$HERE/../recipes/github.json")" | jq -c ".meta | [.stars, .forks, .open_issues, .pushed_at, .license, .topics]")" = "[7,2,1,\"2026-11-01T00:00:00Z\",\"MIT\",[\"x\"]]" ]'
PURL_ITEM='{"meta":{"full_name":"o/r","stars":7,"pushed_at":"2026-11-01T00:00:00Z","topics":["x"],"description":"Desc"}}' "$GH" unpack "$G/o__r.prg.tar.gz"; rc=$?
ok "160 A.3 github unpack + PURL_ITEM meta: o__r__purl.md front matter, no commits_90d by default" '[ $rc = 0 ] && grep -qx "stars: 7" "$G/o__r__purl.md" && grep -qx "pushed_at: \"2026-11-01T00:00:00Z\"" "$G/o__r__purl.md" && grep -qx Desc "$G/o__r__purl.md" && ! grep -q commits_90d "$G/o__r__purl.md" && [ -s "$G/o__r__docs__guide.txt" ]'
"$GH" unpack "$G/o__r.prg.tar.gz"
ok "160 A.3 github unpack without meta: no purl.md (re-unpack drops the stale one)" '[ ! -e "$G/o__r__purl.md" ] && [ "$(ls "$G" | grep -c "^o__r__")" = 2 ]'

# 8 progress (106/P.4): one state file, CLI line, status verb, stage fold
export PURL_TICK=0.2
SD="$T/stage"
PRG_STAGE_DIR="$SD" "$PURL" "$T/r/fixture.json" q "$T/p1" -n 3 > "$T/runp1" 2> "$T/errp1"; rc=$?
PF="$T/p1/purl.progress.prg.json"
ok "progress: file ends state done, n = done = 3, fail 0" '[ $rc = 0 ] && [ "$(jq -c "[.state,.n,.done,.fail]" "$PF")" = "[\"done\",3,3,0]" ]'
ok "progress: schema keys" '[ "$(jq -c "keys" "$PF")" = "$(jq -nc "[\"active\",\"bps\",\"bytes\",\"dir\",\"done\",\"eta_s\",\"expect\",\"fail\",\"n\",\"pid\",\"query\",\"src\",\"state\",\"t\",\"t0\"]")" ] && [ "$(jq .bytes "$PF")" = 171 ]'
ok "progress: stdout stays one summary JSON" '[ "$(jq -c .files "$T/runp1")" = 3 ]'
ok "progress: stderr line, plain, no CR" 'grep -q "^purl fixture done 3/3 fail 0 171B .*/s eta 0s$" "$T/errp1" && ! grep -q $'"'"'\r'"'"' "$T/errp1"'
"$PURL" status "$T/p1" > "$T/st1"; rc=$?
ok "status: exit 0, same line" '[ $rc = 0 ] && [ "$(cat "$T/st1")" = "$(tail -1 "$T/errp1")" ]'
ok "status: no progress file -> exit 2" '"$PURL" status "$T/nope" 2> /dev/null; [ $? = 2 ]'
ok "stage: stage.0.purl-fixture.md exists, last content says done 3/3" '[ -s "$SD/stage.0.purl-fixture.md" ] && grep -q "^### purl-fixture$" "$SD/stage.0.purl-fixture.md" && grep -q "^| done | 3/3 | 0 |" "$SD/stage.0.purl-fixture.md" && [ -z "$(ls -A "$SD" | grep -v "^stage.0.purl-fixture.md$")" ]'
ok "no PRG_STAGE_DIR -> no stage file" '[ ! -e "$T/p1/stage.0.purl-fixture.md" ] && ! ls "$T"/stage.* > /dev/null 2>&1'
# item size -> expect; a slow run (delay_ms 1500 -> ~3 s) is seen mid-run as fetch/running, then kill -9 -> stale
mkdir -p "$T/r/s"; jq '.rate.delay_ms = 1500 | .search.items |= sub("name: .title}"; "name: .title, size: 57}")' "$T/r/fixture.json" > "$T/r/s/fixture.json"
setsid "$PURL" "$T/r/s/fixture.json" q "$T/p2" -n 3 > /dev/null 2> "$T/errp2" & pp=$!
for _ in $(seq 50); do [ "$(jq -r .state "$T/p2/purl.progress.prg.json" 2>/dev/null)" = fetch ] && [ "$(jq .done "$T/p2/purl.progress.prg.json")" -ge 1 ] && break; sleep 0.1; done
cp "$T/p2/purl.progress.prg.json" "$T/mid.json" 2> /dev/null
"$PURL" status "$T/p2" > "$T/st2"; rc=$?
ok "mid-run: state fetch, 1 <= done < 3, expect 171, status exit 4" '[ $rc = 4 ] && [ "$(jq -r .state "$T/mid.json")" = fetch ] && [ "$(jq "(.done >= 1) and (.done < 3) and .expect == 171" "$T/mid.json")" = true ] && grep -q "^purl fixture fetch [12]/3 " "$T/st2"'
kill -9 -- -"$pp" 2> /dev/null; wait "$pp" 2> /dev/null
"$PURL" status "$T/p2" > "$T/st3"; rc=$?
ok "kill -9 mid-run -> status exit 5 (stale)" '[ $rc = 5 ] && grep -q "stale (pid $pp gone)" "$T/st3"'
# a failing fetch (missing file) -> fail counted
mkdir -p "$T/r/f"; jq '.search.items = ".hits[3] | {url: \"file:///nonexistent/\(.path)\", name: .title}"' "$T/r/fixture.json" > "$T/r/f/fixture.json"
"$PURL" "$T/r/f/fixture.json" q "$T/p3" > /dev/null 2>&1
"$PURL" status "$T/p3" > /dev/null; rc=$?
ok "all fetches fail -> state fail, fail 1, status exit 1" '[ $rc = 1 ] && [ "$(jq -c "[.state,.done,.fail]" "$T/p3/purl.progress.prg.json")" = "[\"fail\",0,1]" ]'
unset PURL_TICK

# 6b 106 R(b): a stalled page -> fail row (curl 28 via stall_s, or the watchdog), the run ends, active [] at done
if command -v python3 > /dev/null; then
  cat > "$T/srv.py" <<'PY'
import http.server, time, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.server.server_address[1]
        if self.path.startswith('/search'):
            b = json.dumps([{"url": f"http://127.0.0.1:{p}/p{i}", "name": f"p{i}"} for i in range(2)] + [{"url": f"http://127.0.0.1:{p}/hang", "name": "hang"}]).encode()
        elif self.path == '/hang':
            self.send_response(200); self.send_header('Content-Length', '100000'); self.end_headers()
            self.wfile.write(b'x' * 10); self.wfile.flush(); time.sleep(120); return
        else: b = b'ok page\n' * 50
        self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); print(s.server_address[1], flush=True); s.serve_forever()
PY
  python3 "$T/srv.py" > "$T/port" & spid=$!
  for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$T/port" ] && break; sleep 0.3; done; port="$(cat "$T/port")"
  mkdir -p "$T/r/h"
  printf '{"name":"hang","from":["test"],"auth":"none","search":{"url":"http://127.0.0.1:%s/search","items":".[]"},"fetch":{"url":"{url}","ext":"html"},"rate":{"parallel":3,"retry":2,"stall_s":3}}\n' "$port" > "$T/r/h/hang.json"
  s0=$(date +%s); PURL_TICK=1 timeout 60 "$PURL" "$T/r/h/hang.json" q "$T/oh" -n 3 > /dev/null 2>&1; rc=$?; el=$(( $(date +%s) - s0 ))
  ok "stall: rc 0 in < 40s (not hung)" '[ $rc = 0 ] && [ $el -lt 40 ]'
  ok "stall: fail row names curl 28" '[ "$(jq -r "select(.fail) | .fail" "$T/oh/purl.prg.jsonl")" = "curl 28 timeout (max_time 300s / stalled 3s)" ]'
  ok "stall: progress done 2 fail 1 active []" '[ "$(jq -c "[.state,.done,.fail,.active]" "$T/oh/purl.progress.prg.json")" = "[\"done\",2,1,[]]" ]'
  rm -rf "$T/oh"; PURL_TICK=1 PURL_STALL=100 PURL_WATCHDOG=4 timeout 60 "$PURL" "$T/r/h/hang.json" q "$T/oh" -n 3 > /dev/null 2>&1; rc=$?
  ok "watchdog: rc 0, fail row names it" '[ $rc = 0 ] && jq -r "select(.fail) | .fail" "$T/oh/purl.prg.jsonl" | grep -q "^watchdog: no bytes for 4s"'
  kill $spid 2>/dev/null
else
  echo "FAIL python3 not on PATH (stall test)"; fail=$((fail+1))
fi

# 7 bin2md --corpus DIR reads the 3 files, not purl.prg.jsonl
if command -v bin2md > /dev/null; then
  bin2md --corpus "$D" > "$T/b2m" 2>&1; rc=$?
  ok "bin2md --corpus rc 0" '[ $rc = 0 ]'
  ok "bin2md read 3 docs, each >= 1 table" '[ "$(ls "$D"/*.md.prg.jsonl | wc -l)" = 3 ] && ( for f in "$D"/*.md.prg.jsonl; do [ -n "$(jq -c "select(.k == \"cell\")" "$f" | head -1)" ] || exit 1; done )'
  ok "bin2md did not read purl.prg.jsonl" '! grep -q "purl.prg.jsonl\"" "$T/b2m" && [ ! -e "$D/purl.prg.jsonl.prg.jsonl" ] && [ ! -e "$D/purl.prg.jsonl.prg.md" ]'
else
  echo "FAIL bin2md not on PATH"; fail=$((fail+1))
fi

# 8 (106 R) local sources land in $PURL_HOME/<short>_<hex8>; prg-silo corpus PURL_HOME -> ONE prg/case.prg.db
H8="$T/home"; mkdir -p "$T/s1/a" "$T/s2"; printf 'name,qty\nann,3\nbob,40\n' > "$T/s1/a/staff.csv"; printf 'dept,lead\nx,ann\n' > "$T/s2/depts.csv"
ok "where: C:\\ c:/ file:/// /mnt/C/ spellings -> one dir" '[ "$(for p in "C:\\Users\\Me\\X" "c:/users/me/x" "file:///C:/Users/Me/X" "/mnt/C/Users/Me/X/"; do PURL_HOME="$H8" "$PURL" where "$p"; done | sort -u | wc -l)" = 1 ] && PURL_HOME="$H8" "$PURL" where "C:\\Users\\Me\\X" | grep -Eq "^$H8/x_[0-9a-f]{8}$"'
ok "where: recipe+query, no DIR -> PURL_HOME, never /tmp" 'PURL_HOME="$H8" "$PURL" where arxiv "Spread Sheet" | grep -Eq "^$H8/arxiv_spread_sheet_[0-9a-f]{8}$" && [ "$(env -u PURL_HOME -u COPILOT_AGENT_SESSION_ID "$PURL" where arxiv q | cut -c1-14)" = /workspace/.pu ]'
PURL_HOME="$H8" "$PURL" "$T/s1" > "$T/l1" 2>> "$T/stderr"; PURL_HOME="$H8" "$PURL" "$T/s1/" > "$T/l2" 2>> "$T/stderr"
ok "path: fetched 1, rerun (other spelling) fetched 0 into the same dir" '[ "$(jq .fetched "$T/l1")" = 1 ] && [ "$(jq .fetched "$T/l2")" = 0 ] && [ "$(jq -r .dir "$T/l1")" = "$(jq -r .dir "$T/l2")" ] && [ -s "$(jq -r .dir "$T/l1")/a/staff.csv" ]'
PURL_HOME="$H8" "$PURL" "$T/s2" > /dev/null 2>> "$T/stderr"
ok "two sources -> two <short>_<hex8> dirs" '[ "$(ls "$H8" | grep -Ec "^s[12]_[0-9a-f]{8}$")" = 2 ]'
if command -v bin2md > /dev/null && command -v sqlite3 > /dev/null; then
  SILO="$HERE/../../prg/prg-silo.sh"
  PURL_HOME="$H8" COPILOT_AGENT_SESSION_ID= "$SILO" corpus "$H8" > "$T/c8" 2>> "$T/stderr"
  ok "corpus PURL_HOME -> prg/all, prg/case.prg.db has both sources" '[ "$(cat "$T/c8")" = "$H8/prg/all" ] && [ "$(sqlite3 "$H8/prg/case.prg.db" "select count(*) from sqlite_master where type=\"table\" and (name like \"s1_%staff_csv\" or name like \"s2_%depts_csv\")")" = 2 ]'
  sleep 1; printf 'name,qty\nann,3\nbob,41\n' > "$T/s1/a/staff.csv"; PURL_HOME="$H8" "$PURL" "$T/s1" > /dev/null 2>> "$T/stderr"
  PURL_HOME="$H8" COPILOT_AGENT_SESSION_ID= "$SILO" corpus "$H8" > /dev/null 2>> "$T/stderr"
  ok "changed source -> rebuilt db has the new value" 'sqlite3 "$H8/prg/case.prg.db" "select name from sqlite_master where type=\"table\" and name like \"s1_%\"" | while read t; do sqlite3 "$H8/prg/case.prg.db" "select * from \"$t\""; done | grep -qx "bob|41"'
else
  echo "FAIL bin2md/sqlite3 not on PATH (106 R corpus)"; fail=$((fail+1))
fi

# 106 T.1 intent: question -> fetch targets (text only)
I() { "$PURL" intent "$1"; }
ok "intent https URL (trailing , stripped)" '[ "$(I "what does https://ex.com/a/b.pdf, say?")" = "https://ex.com/a/b.pdf	" ]'
ok "intent SharePoint URL (trailing . stripped)" '[ "$(I "summarize https://contoso.sharepoint.com/sites/x/Shared%20Documents/f.xlsx.")" = "https://contoso.sharepoint.com/sites/x/Shared%20Documents/f.xlsx	" ]'
ok "intent drive path" '[ "$(I "list the files in G:\OphthGen\ClinVar_submissions.")" = "G:\OphthGen\ClinVar_submissions	" ]'
ok "intent arxiv papers about X" '[ "$(I "find arxiv papers about sparse attention")" = "arxiv	sparse attention" ]'
ok "intent 2 sources -> 2 lines, same topic" '[ "$(I "compare arxiv papers and youtube videos about XLOOKUP")" = "arxiv	XLOOKUP
youtube	XLOOKUP" ]'
ok "intent on youtube" 'I "what do videos on youtube about XLOOKUP say?" | grep -q "^youtube	"'
ok "intent search the web for" 'I "search the web for bin2md release notes" | grep -q "^web	bin2md release notes$"'
ok "intent none: Google Search, PMax and Bing" '! I "compare Google Search, PMax and Bing spend"'
ok "intent none: On the webinar" '! I "On the webinar, who attended?"'
# 170 B.1: fin names its QUERY by intent_topic (a case name), not by the words around the phrase
ok "intent fin: svb playbook T0 (no reuse) -> one fin_svb line" '[ "$(I "Atlas, why did SVB collapse? collect the filings and official reviews (10-K FY2022, 8-K 8 Mar 2023, XBRL FY2017-22, Fed review, GAO-23-106736)")" = "fin	fin_svb" ]'
ok "intent fin: luckin T0 -> fin_luckin" '[ "$(I "Atlas, was Luckin revenue real? collect the filings and the SEC complaint")" = "fin	fin_luckin" ]'
ok "intent fin: filing phrase, unknown company -> no fin line" '! I "collect the filings of Acme Corp" | grep -q "^fin	"'
ok "intent fin: a collapse with no filing phrase -> none" '! I "why did SVB collapse?"'

# 106 T.2 page URL + T.1b each (GNU parallel), served on 127.0.0.1
if command -v parallel > /dev/null; then
  mkdir -p "$T/www/docs"; printf '<html><body><p>Default match mode is exact.</p></body></html>' > "$T/www/docs/xl.html"
  printf 'region,total\nwest,7\n' > "$T/www/docs/sales.csv"
  PORT=$((20000 + RANDOM % 20000))
  ( cd "$T/www" && exec timeout 120 python3 -m http.server "$PORT" --bind 127.0.0.1 > /dev/null 2>&1 ) &
  for _ in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.3; done
  W="http://127.0.0.1:$PORT/docs"; HP="$T/hp"
  PURL_HOME="$HP" "$PURL" "$W/xl.html" > "$T/page1.json" 2>> "$T/stderr"; rc=$?
  ok "page URL rc 0, 1 file, src page" '[ $rc = 0 ] && [ "$(jq .files "$T/page1.json")" = 1 ] && [ "$(jq -r .src "$T/page1.json")" = page ] && cmp -s "$(jq -r .dir "$T/page1.json")/xl.html" "$T/www/docs/xl.html"'
  PURL_HOME="$HP" "$PURL" "$W/xl.html" > "$T/page2.json" 2>> "$T/stderr"
  ok "page URL rerun fetched 0" '[ "$(jq .fetched "$T/page2.json")" = 0 ]'
  ok "page URL 404 -> rc 1" '! PURL_HOME="$HP" "$PURL" "$W/nope.html" > /dev/null 2>> "$T/stderr"'
  PURL_HOME="$HP" "$PURL" intent "total in $W/sales.csv vs $W/xl.html and $W/gone.csv?" | PURL_HOME="$HP" "$PURL" each > "$T/e1" 2>> "$T/stderr"; rc=$?
  ok "each: 3 targets (1 is 404) -> 2 summaries rc 0" '[ $rc = 0 ] && [ "$(jq -s length "$T/e1")" = 2 ]'
  ok "each: only a 404 -> rc 1" '! printf "%s\t\n" "$W/gone.csv" | PURL_HOME="$HP" "$PURL" each > /dev/null 2>> "$T/stderr"'
else
  echo "FAIL GNU parallel not on PATH (106 T.1b)"; fail=$((fail+1))
fi

# 6g (106 W.2) m365.sh: search/query hits -> JSONL urls (mail by hitId, channel msg by team/channel/id); md renders html body
M365="$HERE/../recipes/m365.sh"
M365_SEARCH_FIXTURE="$HERE/fixture/m365-search.json" PURL_TOKEN_CMD="echo t" PURL_Q=x PURL_N=5 "$M365" items message < /dev/null > "$T/m365.items" 2>> "$T/stderr"
M365_SEARCH_FIXTURE="$HERE/fixture/m365-search.json" PURL_TOKEN_CMD="echo t" PURL_Q=x PURL_N=5 "$M365" items chatMessage < /dev/null > "$T/m365.chat" 2>> "$T/stderr"
ok "W.2 m365 items: message -> /me/messages/<hitId>; chatMessage -> /teams/T1/channels/<uri>/messages/179" '[ "$(grep -c /me/messages/AAMkMSG "$T/m365.items")" = 2 ] && grep -q "/teams/T1/channels/19%3Ac%40thread.tacv2/messages/179" "$T/m365.chat"'
cp "$HERE/fixture/m365-msg.prg.json" "$T/m.prg.json"; "$M365" md "$T/m.prg.json" 2>> "$T/stderr"
ok "W.2 m365 md: subject heading + html body as text" 'grep -q "^# October Copilot limit" "$T/m.md" && grep -q "Spend fewer AI Credits" "$T/m.md" && ! grep -q "<b>" "$T/m.md"'
ok "W.2 intent: search my email -> mail<TAB>Copilot limit" '[ "$("$PURL" intent "search my email for Copilot limit")" = "$(printf "mail\tCopilot limit")" ]'
# 6g2 (106 Y2) mail post: <name>.eml ($value) + <name>.att/<file> per fileAttachment, no <name>.md; re-run skips;
# PURL_MAIL_EML=0 and teams/chat (no /me/messages url) keep the .md
MU='{"url":"https://graph.microsoft.com/v1.0/me/messages/AAMkMSG1?$select=subject,body"}'
mkdir -p "$T/y2"; cp "$HERE/fixture/m365-msg.prg.json" "$T/y2/m.prg.json"
M365_GET_FIXTURE="$HERE/fixture/m365-get" PURL_ITEM="$MU" "$M365" md "$T/y2/m.prg.json" 2>> "$T/stderr"
ok "Y2.1 mail: m.eml + m.att/t.csv (fileAttachment only), no m.md" '[ -s "$T/y2/m.eml" ] && grep -q "^Subject: October Copilot limit" "$T/y2/m.eml" && cmp -s "$T/y2/m.att/t.csv" "$HERE/fixture/m365-get/me_messages_AAMkMSG1_attachments_AT1_\$value" && [ "$(ls "$T/y2/m.att")" = t.csv ] && [ ! -e "$T/y2/m.md" ] && [ -z "$(ls "$T/y2" | grep -E "\.(part|atts)$")" ]'
touch -d 2000-01-01 "$T/y2/m.eml" "$T/y2/m.att/t.csv"
M365_GET_FIXTURE="$HERE/fixture/m365-get" PURL_ITEM="$MU" "$M365" md "$T/y2/m.prg.json" 2>> "$T/stderr"
ok "Y2.1 mail re-run: existing .eml + right-size attachment not refetched" '[ -z "$(find "$T/y2" -newermt 2001-01-01 -name "m.eml" -o -newermt 2001-01-01 -name t.csv)" ]'
mkdir -p "$T/y2o"; cp "$HERE/fixture/m365-msg.prg.json" "$T/y2o/m.prg.json"
PURL_MAIL_EML=0 M365_GET_FIXTURE=/nonexistent PURL_ITEM="$MU" "$M365" md "$T/y2o/m.prg.json" 2>> "$T/stderr"
mkdir -p "$T/y2t"; cp "$HERE/fixture/m365-msg.prg.json" "$T/y2t/c.prg.json"
M365_GET_FIXTURE=/nonexistent PURL_ITEM='{"url":"https://graph.microsoft.com/v1.0/chats/19%3Ax/messages/179"}' "$M365" md "$T/y2t/c.prg.json" 2>> "$T/stderr"
ok "Y2.1 PURL_MAIL_EML=0 and teams/chat keep .md, no .eml" '[ -s "$T/y2o/m.md" ] && [ ! -e "$T/y2o/m.eml" ] && [ -s "$T/y2t/c.md" ] && [ ! -e "$T/y2t/c.eml" ]'
if command -v bin2md > /dev/null && bin2md "$T/y2/m.eml" 2>/dev/null | head -1 | grep -q '"artifact_type":"eml"'; then
  ok "Y2.1 bin2md reads m.eml (kind eml, no base64)" 'bin2md "$T/y2/m.eml" | grep -q "^# October Copilot limit" && ! bin2md "$T/y2/m.eml" | grep -q eWVhcix'
else echo "SKIP Y2.1 bin2md eml kind (installed bin2md predates bin2md 7f936df)"; fi

# 6h (106 X.3) purl.sh quota: no DIR -> the script's JSON; DIR -> DIR/copilot-quota.json + summary; intent routes
printf '#!/bin/sh\necho "{\\"github\\":{\\"entitlement\\":1000000}}"\n' > "$T/q.sh"; chmod +x "$T/q.sh"
ok "X.3 quota: stdout JSON" '[ "$(COPILOT_QUOTA_CMD="$T/q.sh" "$PURL" quota | jq .github.entitlement)" = 1000000 ]'
ok "X.3 quota DIR: copilot-quota.json + files 1" '[ "$(COPILOT_QUOTA_CMD="$T/q.sh" "$PURL" quota "$T/oq" | jq .files)" = 1 ] && jq -e .github "$T/oq/copilot-quota.json" > /dev/null'
ok "X.3 intent: premium requests -> quota" '"$PURL" intent "how many premium requests do I have left" | grep -qx "quota	"'
ok "X.3 quota fail: rc 1, files 0, no error JSON left" '! COPILOT_QUOTA_CMD=false "$PURL" quota "$T/oqf" > "$T/oqf.out" && [ "$(jq .files "$T/oqf.out")" = 0 ] && [ ! -e "$T/oqf/copilot-quota.json" ]'
ok "X.3 intent: \"AI usage policy\" is not quota" '! "$PURL" intent "summarize the AI usage policy doc" | grep -q "^quota"'
ok "T intent: own 2nd phrase blanked too" '[ "$("$PURL" intent "search the web and wikipedia for transformers on the web")" = "$(printf "web\ttransformers\nwikipedia\ttransformers")" ]'
ok "T intent: one line per recipe, other recipe blanked" '[ "$("$PURL" intent "arxiv papers about transformers from the web, search the web")" = "$(printf "arxiv\ttransformers\nweb\ttransformers")" ]'

# self-contained (user 2026-10: purl token in the ssg_agent mirror could not find fleet-token.sh): the skill dir,
# copied anywhere, carries its own bin/ -- no repo-root bin/ reference survives, and the vendored token script
# stays byte-identical to cluster bin/fleet-token.sh when that exists.
SK="$(cd "$(dirname "$PURL")" && pwd)"
ok "SC no repo-root bin refs" '! grep -rnE "ROOT/bin|\.\./\.\./\.\./?(\.\./)?bin" "$SK"/purl.sh "$SK"/recipes "$SK"/bin'
ok "SC bin/ executables present" '[ -x "$SK/bin/fleet-token.sh" ] && [ -x "$SK/bin/copilot-quota.sh" ]'
ok "SC vendored fleet-token == cluster bin" '[ ! -f "$SK/../../../bin/fleet-token.sh" ] || [ ! -f "$SK/../../../bin/fleet-token-server.mjs" ] || cmp -s "$SK/bin/fleet-token.sh" "$SK/../../../bin/fleet-token.sh"'
ok "SC copied skill resolves its own token cmd" 'rm -rf "$T/sc" && mkdir -p "$T/sc" && cp -r "$SK" "$T/sc/purl" && printf "#!/bin/sh\necho stubtok\n" > "$T/sc/purl/bin/fleet-token.sh" && chmod +x "$T/sc/purl/bin/fleet-token.sh" && [ "$(sed -n "s/.*\(\$BIN\/fleet-token.sh\).*/\1/p" "$T/sc/purl/purl.sh" | head -1)" = "\$BIN/fleet-token.sh" ] && [ -x "$T/sc/purl/bin/copilot-quota.sh" ]'

echo "purl.test: $pass PASS, $fail FAIL"
python3 "$HERE/m365-chat.test.py" || fail=$((fail+1))
bash "$HERE/fin.test.sh" || fail=$((fail+1))
[ $fail = 0 ]
