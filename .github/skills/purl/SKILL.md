---
name: purl
description: Search a source and download its items into a local folder that `bin2md --corpus` / prg can read -- curl + jq recipes, one JSON recipe per source (arxiv, wikipedia, github, hackernews, openalex, youtube, web, msdocs, ado, onedrive, mail, teams) + `quota` (my Copilot budget/usage JSON). Say "purl", "download from <source>", "search <source> for <query> into <dir>", "fetch papers/pages/docs about X then ask prg".
argument-hint: "SRC \"QUERY\" [DIR] [-n N]  |  PATH|URL [DIR]  |  where ..  |  check [RECIPE..]"
location: project
---

# purl -- curl + jq recipes into a folder prg reads

Plan: `.github/REPL/106.purl.org.txt`.  A recipe says WHICH request; curl does the HTTP
(retry, Retry-After, resume `-C -`, `--parallel`, `--rate`).  purl adds no HTTP code.

## Usage

```bash
P=.github/skills/purl/purl.sh
$P check                              # every recipes/*.json: one line "ok<TAB>name<TAB>auth<TAB>from[0]" (= the listing)
$P check recipes/arxiv.json           # one recipe; rc 2 + "FAIL<TAB>name<TAB>why" when it breaks the schema
$P arxiv "spreadsheet formula" -n 3  # no DIR -> $PURL_HOME/arxiv_spreadsheet_formula_<hex8> (below)
$P 'C:\Users\me\Downloads\case'      # a local path (any spelling) -> rsync mirror
$P https://<t>-my.sharepoint.com/personal/<u>/Documents/case   # OneDrive/SharePoint folder or file
$P https://example.com/report.pdf     # any other http(s) URL -> one file (name from the path, ext from Content-Type)
$P home                               # print $PURL_HOME (where every source lands)
$P mail "Copilot limit" -n 5          # my Outlook mail (Graph search/query, auth graph) -> <date>_<subject>.eml + .att/ per hit
$P teams "Excel Agent Issue" -n 5     # my Teams chats + channel messages, same shape.  Private: stays in SESSION/files, never in a room post
$P quota                              # my Copilot budget + usage JSON: GHE premium_interactions + MyAISpend $ + $/call (purl/bin/copilot-quota.sh)
$P intent "arxiv papers and the wikipedia article on X"   # -> TARGET<TAB>QUERY per source named in the question (rc 1 none)
$P intent "Q" | $P each               # fetch them all at once: GNU parallel, PURL_JOBS (4) runs; rc 0 if any landed files
# prg-ask.sh "question" does intent | each itself (106 T) -- the user never names purl
# then: /prg ask <session files dir> "question"   -- every source at once (purl ran bin2md --corpus per DIR, 106 Q.3; PURL_NO_CORPUS=1 skips it)
```

### Sources and where they land (106 R)

No DIR -> `$PURL_HOME/<short>_<hex8>/`, `hex8` = sha256 of the canonical source (recipe+query, the
lower-cased `/mnt/<d>/..` path, or the URL), so a rerun of the same source re-syncs the same dir and two
sources never mix.  `PURL_HOME` = the GHCP session files dir (`~/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files`)
else `/workspace/.purl/$USER` -- never `/tmp` (tmpfs = RAM, and not shared between WSL and its containers).
`$P where SRC "QUERY"` / `$P where PATH|URL` prints the dir without fetching.

    files/
      mc_folder_b148e60c/      one dir per source (path, URL, recipe+query)
      arxiv_spreadsheet_formula_72eacf76/
      prg/case.prg.db          -> prg/all/case.prg.db: ONE db over every <short>_<hex8>/ dir

- Local path: `C:\a\b`, `c:/a/b`, `file:///C:/a/b`, `/mnt/C/a/b/` are one source.  `rsync -a --delete`
  (prg sidecars `*.prg.*` kept); in a container without `/mnt/c` it rsyncs over `ssh $PURL_HOST` (default `host`).
- OneDrive URL: a personal `.../personal/<u>/Documents/<rel>` that is under a synced `OneDrive - <org>` mount
  is copied from the mount (`PURL_SHARE_MOUNT=0` skips that); otherwise MS Graph `/shares/u!<b64>` +
  recursive children, skip on equal size+mtime, mirror delete.
- JS-rendered doc sites: `open.feishu.cn/document/<path>` serves an empty JS shell to curl; append `.md`
  (`$P https://open.feishu.cn/document/<path>.md`) for the raw markdown (measured 2026-11-17).  `web` (Bing RSS)
  returns junk for Chinese queries in both en-US and zh-CN markets -- use a known doc URL instead.
- Encrypted Office files: a tenant sensitivity label / IRM makes xlsx/docx/pptx an OLE2 package (`CDFV2
  Encrypted`) -- in the synced mount AND via Graph.  purl keeps the file, writes a manifest `fail:
  "encrypted (sensitivity label / IRM)"` and a stderr WARN; prg cannot read it (remove the label, or use
  an unlabelled copy).  csv/txt/pdf/md are unaffected.
- A changed source bumps the dir mtime, so `prg-silo corpus <files dir>` rebuilds `case.prg.db` on the next ask.

Output in DIR: `<name>.<ext>` per item, and `purl.prg.jsonl` -- one row per file
`{src,query,url,file,bytes,http,sha256,t}`.  The `.prg.` infix keeps bin2md from reading the
manifest back as a source.  A source whose API returns a JSON wrapper saves it as `<name>.prg.json`
(also skipped by bin2md) and its `fetch.post` writes the readable `<name>.md` (wikipedia).  Stdout: one summary JSON `{src,query,dir,items,fetched,skipped,files,corpus}` (corpus = bin2md --corpus rc, null if skipped).
A file you want prg to read uses a plain name; `.prg.` = machine sidecar, never read.

Re-run is resumable: a file whose sha256 equals its manifest row is skipped; a partial file
(no matching row) resumes with `curl -C -`.

Fail rows (106 R): a transfer that did not land writes `{src,query,url,file,fail,http,t}` (no sha256,
so a re-run fetches it again), e.g. `fail: "curl 28 timeout (max_time 300s / stalled 30s)"`.  A
`fetch.post` run writes `{src,query,file,post:true,t}`, or the same with `fail: "post rc N: <last stderr line>"`;
a skipped file whose last post failed gets the post again (install the missing tool, re-run).

Bounds (106 R): each transfer has `--max-time` `rate.max_time` / `PURL_MAX_TIME` (default 300 s) and
`--speed-limit 1 --speed-time` `rate.stall_s` / `PURL_STALL` (default 30 s); the search has
`--max-time 30`.  A watchdog kills curl when no byte lands for `PURL_WATCHDOG` s (default stall_s + 15)
-- the unfinished transfers become fail rows, the run still exits 0 if any file landed.

Exit: `0` >= 1 file, `1` 0 files (search failed / no items), `2` bad usage or bad recipe,
`3` auth failed (empty token).

Env: `PURL_TOKEN_CMD` (default `purl/bin/fleet-token.sh` -- vendored copy of cluster `bin/fleet-token.sh`, kept byte-identical by test; the skill is self-contained so the ssg_agent mirror works, called as `$PURL_TOKEN_CMD <auth>`);
`PURL_DRY=1` prints the rendered search URL and stops.

### Progress (106/P)

One state file `DIR/purl.progress.prg.json` `{src,query,dir,state,n,done,fail,bytes,expect,bps,eta_s,active,t0,t,pid}`
(state `search|fetch|done|fail`), rewritten every `PURL_TICK` s (default 2) while curl fetches.  Three readers:

- CLI: one plain line on stderr every `PURL_LOG` s (default 10) and at the end, no `\r`:
  `purl arxiv fetch 4/10 fail 0 12.0MB 1.0MB/s eta 40s`.  Stdout stays the one summary JSON.
- `$P status DIR` prints the same line; exit `0` done, `1` fail, `2` no progress file, `4` running,
  `5` stale (state not final but the pid is gone -- appends `stale (pid N gone)`).
- `PRG_STAGE_DIR` set (OA sets it per session) -> `stage.0.purl-<src>.md`, a one-row table + the line.
  The OA prg-stage-watcher sends it as fold `purl-<src>` and keeps watching after the bash call
  returns while the fold is not done/fail and was written < 60 s ago.

curl 8.18 measured: `-w` to a file is block-buffered until exit (purl runs it under `stdbuf -oL`),
and `--parallel` + `--retry-all-errors` hangs forever once one transfer fails -- so the parallel
path uses `--retry` only; the `--rate` serial path keeps `--retry-all-errors`.  106 R measured: `--parallel`
+ `--retry` also hangs forever when it retries a curl-28 timeout, so parallel sets `--retry-max-time` below
stall_s (a timed-out transfer is not retried); and a live page still hung once, hence the watchdog.

## Recipe

The contract is **`recipe.schema.json`** -- read it, do not restate it.  `purl.sh check` reads
its `.required`, `.enum`, `.minItems` with jq, so the schema and the checker are one source.
In short: `name` (= file stem), `from[]`, `notes`, `auth` (none|ado|kusto|graph),
`search.{url,headers,items}`, `fetch.{url,headers,ext}`, `rate.{parallel,retry,delay_ms,max_time,stall_s}`.

- `search.url`: `{q}` is the query, `@uri`-encoded; `{q1}`..`{q9}` are its whitespace-separated words
  (each `@uri`-encoded, so a `/` becomes `%2F`; missing words are empty); `{n}` is `-n`.
- `search.items`: a jq expression over the search body emitting `{url,name[,ext]}` objects (`$q` = the
  raw query, e.g. ado's optional artifact-name filter); or, when the value starts with `recipes/`, a
  command run from the skill dir (stdin = body, env `PURL_Q` = query, stdout = JSONL) -- only when jq cannot express it (XML, html).  Add `recipes/<src>.sh` only then.
  If the search fails, such a command still runs with an EMPTY body and `PURL_SEARCH_RC` = curl's exit
  (onedrive.sh lists the local OneDrive mount first and needs Graph only without one).
- `fetch.url`: a template over the item keys, usually `{url}`.
- `fetch.post` (optional): a `recipes/` command run as `<cmd> FILE` once per file fetched (not on skip),
  e.g. github's `recipes/github.sh unpack` (tarball -> tree in DIR/.purl/ + flat doc links in DIR; a 0-doc repo is dropped; PURL_MIN_STARS=N; bin2md --corpus does not recurse).
  The post also gets `PURL_ITEM` = that file's item JSON (with any `meta` the items step added), so a post can
  write the search hit's numbers as front matter (160 A): github -> `<o>__<r>__purl.md` (stars, forks, open_issues,
  pushed_at, license, topics; `PURL_GH_COMMITS=1` adds commits_90d at 1 core request/repo, off by default);
  hackernews -> `hn_<id>.md` (points, num_comments, created_at + story + comment tree; a github/arxiv story URL
  is also fetched as `github_<o>__<r>` / `arxiv_<id>`); openalex -> `oa_<W>.md` (cited_by_count,
  publication_year, concepts, topics, doi, arxiv join key + abstract).
- youtube transcripts need yt-dlp: `recipes/youtube.sh install` puts the onedir build in
  `%LOCALAPPDATA%/purl/ytd` (idempotent; `transcript` runs it on first use unless `PURL_YTDLP_INSTALL=0`).
  Without it the post fails with a fail row naming yt-dlp and the install command.
- `rate.delay_ms > 0` fetches sequentially with `curl --rate`; otherwise `--parallel-max rate.parallel`.
- All item fetches are ONE curl run with ONE `-K` config (one url/output/header block per item).

## Research rule (before writing a recipe)

**Read the source's SDK/client first; copy its parameters into the recipe with `from`/`notes`.**
Endpoint, paging, auth scope, rate limit and retry come from the official SDK or client source
(arxiv.py, MediaWiki docs, octokit, msgraph-sdk, azure-devops python, yt-dlp, ...), not from
trial and error.  `from[0]` names the file or doc URL so a reader can re-check it upstream.
The SDK is read, not installed.

## Test

Chat consumers use `recipes/m365.sh send CHAT FILE|-` (prints the message ID),
`messages CHAT SINCE` (Graph message array with pagination), or
`request GET|POST /PATH [JSON]` for identity/chat resolution. `members CHAT` lists attendee emails;
`attendees NAME [--update [CHAT]]` stores/prints a meeting's attendee list
(`recipes/attendees/NAME.txt`, gitignored); `share-report CHAT PATH... [--each]
[--grant NAME] [--body FILE]` uploads, grants read to every member/attendee,
verifies, and posts the file cards (R-REPORTSHARE). `redact` filters
stdin using the same scrubber as chat send. The transport stays curl-based;
`PURL_TOKEN_CMD` supplies the user's Graph token. `M365_CHAT_FIXTURE` names an
offline METHOD/PATH/JSON fixture executable. Shared Python text/redaction
helpers live in `recipes/m365.py` so vendored clients need no private copies.
`sanitize-report USER DOMAIN` additionally normalizes terminal output and
redacts report-only Basic credentials, token fields/lengths, SAS signatures,
long base64, and literal Windows user/domain names; it preserves status lines.

`bash .github/skills/purl/test/purl.test.sh` -- offline (file:// fixtures), all PASS.
`bash .github/skills/purl/test/purl.e2e.sh` -- live (106 Z.3): wikipedia + msdocs on XLOOKUP -> purl x2 -> prg-ask -> answer.json cites >= 1 file per source, and >= 1 cited file per source contains `KEY` (default XLOOKUP) and none is raw JSON (106 Z.4).
