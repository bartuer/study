---
name: crawl-plan
description: Design a vendor-neutral crawl.config.json for a new documentation site and explain the evidence behind it. Use whenever a user points SSG/crawler.base at an unfamiliar docs URL, asks how to discover a vendor corpus, needs to choose among llms.txt, sitemap, link crawling, or explicit seeds, or needs to diagnose an incomplete crawl. Always verify discovery completeness independently before accepting a config.
---

# Crawl planner

Turn an unfamiliar documentation URL into two reviewable data files:

1. `crawl.config.json`, executable by `src/collect/crawl.py`;
2. `crawl-plan-rationale.md`, recording probes, platform evidence, discovery
   counts, rejected alternatives, extraction choices, and the verification
   command.

Emit data and rationale only. Do not write crawler code, install a fetch stack,
or add a vendor branch to retrieval or benchmarking. The model supplies site
meaning; the existing crawler supplies deterministic transport.

## Workflow

### 1. Probe before choosing

Fetch these four surfaces cheaply and record each final URL, HTTP status, and
content type:

- `<origin>/robots.txt`
- `<origin>/sitemap.xml`
- `<origin>/llms.txt`
- the supplied sample documentation page

Inspect the sample HTML for platform evidence, not brand names:

- GitBook: `__sitemaps/`, GitBook metadata, or a useful `llms.txt`;
- MadCap Flare: `data-mc-*`, `MadCap`, or `#mc-main-content`;
- Next.js: `/_next/` assets or `__NEXT_DATA__`;
- otherwise record `unknown` and rely on observed links/content structure.

HTTP 200 means only that a resource exists. It does not prove that the
resource indexes the documentation.

### 2. Pick the cheapest complete discovery rung

Try in this order and stop at the first independently verified complete rung:

1. `llms.txt` link index;
2. recursive `sitemap.xml`;
3. same-host link-follow BFS;
4. explicit seeds for a small documentation island.

For each candidate, classify its URLs before accepting it. Reject a healthy
index if it points mainly at marketing, product, account, ticker, or other
non-documentation pages.

Do not use `llms-full.txt` as a completeness source. It may be a partial
content aggregate even when it returns HTTP 200.

### 3. Verify with an independent count

Completeness verification is required. The count must come from a different
surface or method than the selected rung, for example:

- selected `llms.txt` links vs documentation navigation count;
- selected sitemap URLs vs a docs category/API count;
- BFS-discovered pages vs a sidebar/navigation inventory;
- explicit seeds vs the independently observed number of documentation
  islands or section headings.

Pre-register the expected count before crawling. Reject a rung below 90% of
that count. Never change the expected count to match crawler output.

Record both the selected-rung count and independent count in the rationale.
For indexed modes, run:

`node tests/assert-discovery-complete.js <corpus> --expect <independent-count>`

For BFS or explicit seeds, record why an indexed count file does not apply and
compare the manifest count to the independent inventory directly.

### 4. Design extraction as data

Start from the smallest schema that fits the evidence:

- required: `vendor`, `base_url`;
- discovery: `discovery.mode` (`llms`, `sitemap`, or `crawl`) and
  `discovery.index_url` for indexed modes;
- crawl mode: `seeds`;
- scope: `include_url_patterns`, `exclude_url_patterns`, `nav_paths`;
- extraction: `content_selectors`, `strip_tags`, `noise_class_re`;
- corpus identity: `url_rules`, `default_category`, `split_rules`;
- bounded concurrency: `fetch_workers` from 1 through 16;
- provenance-friendly `user_agent`.

Every site-specific selector, URL rule, and seed belongs in the config. Keep
`crawl.py` unchanged.

Use heading splits only when one fetched page contains multiple independently
retrievable topics. Use corpus-relative `mdPath` values as downstream identity;
URL layout and vendor name are not downstream contracts.

Before emission, fetch at least the first, middle, and last content URLs from
the selected index (or every explicit seed). Apply the proposed selector and
record each page's text size and H1 count. Reject the config if any sample has
zero content or anything other than one H1. A single convenient sample is not
evidence that a heterogeneous index shares one extraction shape.

### 5. Respect the browser reinstatement trigger

Use the existing HTTP/Python stack by default. A browser is justified only
when the same page is empty or materially incomplete over HTTP but populated
in a browser. A client-side navigation shell with server-rendered content does
not meet that trigger; use explicit seeds or heading splits instead.

Do not introduce crawl4ai, Docling, Chromium, torch, or model downloads.

### 6. Emit and verify

Write valid JSON to `crawl.config.json`. Write `crawl-plan-rationale.md` with:

- probe table;
- platform classification and evidence;
- candidate rung counts and rejection reasons;
- pre-registered independent count;
- selected rung;
- config-field rationale;
- exact crawl and gate commands.

Then run the emitted config unedited:

`python3 src/collect/crawl.py --config crawl.config.json --out <scratch-corpus>`

Require all applicable gates:

- `node tests/assert-crawler-contract.js <scratch-corpus>`
- `node tests/assert-corpus-shape.js <scratch-corpus>`
- indexed discovery:
  `node tests/assert-discovery-complete.js <scratch-corpus> --expect <count>`

If any gate fails, publish the failure before revising. A config repaired after
its first crawl is an iteration, not a holdout PASS.

## Worked shapes

Read only the matching example:

- GitBook plus complete `llms.txt`:
  `references/velixo.crawl.config.json`
- MadCap Flare with no trustworthy index:
  `references/jedox.crawl.config.json`
- Next.js content with SEO-only sitemap:
  `references/wisesheets.crawl.config.json`

The examples demonstrate schema shapes, not vendor defaults. Copying a
selector or URL rule without matching evidence is a failed classification.
