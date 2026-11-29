---
name: read_pr
description: Read one or more Azure DevOps Pull Requests by URL to understand their purpose, design, and implementation techniques. Project/repo-agnostic — works on any dev.azure.com / *.visualstudio.com org via the ADO Git REST API. Use when the user pastes ADO PR URL(s), says "read PR …", "read_pr", "/read_pr", "understand this pull request", "what does PR NNNN do", "search <author>'s PRs", "which PRs touched <file>", or wants the design/architecture of a change set. Bundles a stdlib-only CLI (ado_pr.py) plus a Windows-host bearer-mint helper (get-ado-token.sh). Companion to read_patch (which reads local git history); read_pr reads remote ADO PRs.
---

# read_pr — read Azure DevOps PRs via the REST API

Given one or more ADO Pull-Request URLs, understand the **overall purpose**,
the **design**, and the **implementation techniques** — then (optionally)
write that up with `read_patch`'s design-doc conventions.

This skill is **project- and repo-agnostic**: every command takes a full PR
(or repo) URL, so it works on any org/project/repo with zero configuration.

---

## 0. Pre-flight — obey THIS repo's dev-process rules

Before running anything, read the per-repo instructions (they auto-load):
`.github/copilot-instructions.md` (mirrored in `CLAUDE.md`). The rules that
matter for this skill:

- **You live inside the `officeagent-dev` container.** The container has **no
  `az`**, but it **can reach `https://dev.azure.com`** (verified: a REST probe
  returns an auth-challenge, not a timeout). So: *mint the token on the
  Windows host, make the REST calls from the container.*
- **git / AAD / bearer live on the Windows host.** The host has `az` logged in
  + Git Credential Manager. We reach it with
  `ssh host '<powershell.exe> -NoProfile -Command "Set-Location C:\; az …"'`.
  (`ssh host` lands in **WSL on the host**, so you must invoke
  `powershell.exe` explicitly to reach Windows `az`. `Set-Location C:\` is
  mandatory — launching PS from a `\\wsl.localhost` cwd makes `az` fail.)
- **Never do git/PR work on the 9p mount with container git** — it hangs.
  This skill sidesteps git entirely for reading PRs (pure REST), and only
  touches the host for the ~2 s token mint.
- **Secret hygiene:** the bearer/PAT is passed via **env only**, never on
  argv, never printed, never committed. The mint helper caches it mode-0600
  at `/tmp/ado_pr_token` and refreshes it before `exp`.

If your host/ssh alias differs, override:
`ADO_PR_SSH_HOST`, `ADO_PR_HOST_PS`, `ADO_PR_TOKEN_CACHE`.

---

## 1. Auth (once per session, automatic)

`ado_pr.py` calls `get-ado-token.sh` for you. Token resolution order:

1. `$ADO_PR_TOKEN` — a bearer you already exported.
2. `$ADO_PR_PAT` — a Personal Access Token (scope **Code: Read**), created at
   `https://dev.azure.com/<org>/_usersSettings/tokens`. Stored host-side,
   git-ignored, mode 600 — never inline.
3. **Host mint** (default): `ssh host … az account get-access-token --resource
   499b84ac-1321-427f-aa17-267ca6975798` (the Azure DevOps first-party app id).
   No PAT needed.

Sanity check:

```bash
.github/skills/read_pr/ado_pr.py whoami <any-ado-url>
# → authenticated as: <you> (<alias>@microsoft.com)
```

---

## 2. The CLI — `ado_pr.py` (stdlib only, no pip installs)

All commands accept **one or many** URLs (read a whole set of related PRs at
once). URLs may be either host form:

```
https://dev.azure.com/<org>/<project>/_git/<repo>/pullrequest/<id>
https://<org>.visualstudio.com/DefaultCollection/<project>/_git/<repo>/pullrequest/<id>
```

| command | what it does |
|---|---|
| `show URL...`      | one-screen summary + full PR **description** (the *purpose* & *design* in the author's words) |
| `files URL...`     | changed files (add/edit/delete) from the last iteration |
| `commits URL...`   | the PR's commit log (the *story* of how it evolved) |
| `threads URL...`   | human review comments, anchored to file:line (the *why*, the trade-offs) |
| `diff URL [--path P] [--name-only] [--max-lines N]` | per-file new content at the PR head |
| `digest URL...`    | show + files + commits + threads — the **full read** of each PR |
| `query URL --author A [--title T] [--status S]` | **search PRs** in that repo by author / title substring / status |
| `file-history URL --path P` | **which PRs/commits touched a file** (reverse lookup) |
| `whoami [URL]`     | print the authenticated identity |

`--author` accepts an alias, email, or display name — it's resolved to the
ADO identity GUID via the Graph API automatically.

### Recommended reading order for "understand this PR"

```bash
S=.github/skills/read_pr/ado_pr.py
$S show    <url>          # purpose + design (description)
$S files   <url>          # surface area — which subsystems
$S commits <url>          # how it evolved / review rounds
$S threads <url>          # trade-offs & reviewer concerns
$S diff    <url> --path <the-key-new-file>   # the core technique
```

Or in one shot for a set of related PRs:

```bash
$S digest <url1> <url2> <url3>
```

---

## 3. Worked example — the model-family skill-loading PRs (verified)

User: *"search qidu's PR for skill loading depend on model family — I remember
three of them."* Resolve and read them:

```bash
S=.github/skills/read_pr/ado_pr.py
REPO=https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5453369
$S query "$REPO" --author qidlin@microsoft.com --title model
#   5486596  active  [Excel Agent][Arcadia] Disable officejs-performance skill for non-GPT-5 models
#   5453369  active  Per-turn model-family skill filter for Excel Agent (Option 2, no native block skills)
#   5448892  active  Add per-turn model to block-skill render context for same-name skill versioning
```

Then read all three at once:

```bash
$S digest \
  https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5453369 \
  https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5486596 \
  https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5448892
```

And find every PR that touched the skill-catalog wiring:

```bash
$S file-history "$REPO" --path /modules/agent-runtime/src/skills/skill-catalog.ts
```

---

## 4. Producing a design doc

To turn the read into a durable artifact, hand the `digest` + `diff` output to
the **read_patch** skill's conventions: write
`.github/REPL/fix.archive/design/<topic>.md` with essential code snippets,
ASCII design diagrams, and citations back to the PR URLs / file paths. This
skill supplies the *inputs* (remote PR content); read_patch supplies the
*write-up recipe*.

---

## 5. REST endpoints used (for extension / debugging)

Base `R = {org}/{project}/_apis/git/repositories/{repo}`, `api-version=7.1`.

| purpose | endpoint |
|---|---|
| resolve repo | `GET R?…` |
| PR detail + description | `GET R/pullrequests/{id}` |
| commits | `GET R/pullrequests/{id}/commits` |
| iterations → changed files | `GET R/pullrequests/{id}/iterations` then `…/iterations/{n}/changes` |
| file content @commit | `GET R/items?path=…&versionDescriptor.version={sha}&…versionType=commit` |
| review threads | `GET R/pullrequests/{id}/threads` |
| search PRs | `GET R/pullrequests?searchCriteria.creatorId={guid}&…status=all` |
| file history | `GET R/commits?searchCriteria.itemPath=/p&…` |
| identity → GUID | `POST vssps.dev.azure.com/{org}/_apis/graph/subjectquery` → `graph/storagekeys/{descriptor}` |
| connection/whoami | `GET {org}/_apis/connectionData?api-version=7.1-preview` |

Note: `connectionData` needs the `-preview` suffix; everything else is `7.1`.

---

## Files in this skill

- `SKILL.md` — this doc.
- `ado_pr.py` — the stdlib-only ADO PR reader CLI (bundled ADO API client).
- `get-ado-token.sh` — mints a bearer on the Windows host (or uses `$ADO_PR_PAT`),
  caches it mode-0600, refreshes before `exp`.
