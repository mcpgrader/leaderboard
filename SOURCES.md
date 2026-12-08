# Sources and method for servers.yaml

Collected 2026-12-08 from free sources only (no Apify, no paid services). Scripts were throwaway (kept outside the repo); every number below was fetched live on that date.

## What is in the list
The first draft had 112 entries, ranked by the score below (highest first), 95 vendor-maintained (`official: true`). After merging one row per vendor product (see below) `servers.yaml` has 105 rows and 7 variants. The candidate pool was ~170 hand-assembled names (the brief's must-consider list plus popular vendor and community servers I knew of). Each was verified before inclusion. The official MCP Registry has no popularity ranking and no vendor-official filter, so it was used as a cross-check (see below), not as a ranking source.

## Verification (an entry is included only if all of these held)
- npm entries: `https://registry.npmjs.org/<pkg>/latest` returned 200 (version recorded; `deprecated` field must be absent).
- PyPI entries: `https://pypi.org/pypi/<pkg>/json` returned 200.
- Repo (if any): `gh api repos/<owner>/<repo>` succeeded, `archived` false, `pushed_at` recorded. The `repo:` field uses the canonical `full_name` GitHub returned (some repos were renamed, e.g. getsentry/sentry-mcp is now getsentry/toolkit).
- Remote entries: an unauthenticated JSON-RPC `initialize` POST to the URL. OAuth servers answered 401 (most with a `WWW-Authenticate` header carrying `resource_metadata`) and `/.well-known/oauth-protected-resource` returned 200 for almost all of them (exceptions noted below). `auth: none` remotes answered `initialize` 200 anonymously; `tools/list` anonymously was confirmed for Cloudflare Docs, AWS Knowledge, Google Developer Knowledge, Jina, DeepWiki, Clerk. Microsoft Learn and Hugging Face answered `initialize` 200 but my hand-rolled `tools/list` follow-up failed on session/Accept handling, so their `none` is from the 200 plus vendor docs, not a confirmed tool listing.
- Registry cross-check: for each entry I searched `https://registry.modelcontextprotocol.io/v0/servers?search=<term>&limit=100` and looked for a server whose `packages[].identifier` equals the npm/PyPI/docker name or whose `remotes[].url` equals the endpoint. 50 of 112 matched; matches are noted in each `evidence`. Absence from the registry is not a negative signal (many vendors never published there, and my search term is a simple substring).

## Popularity score (formula)
`score = 10*log10(1 + weekly_downloads) + 10*log10(1 + github_stars) + 8*official + 10*log10(1 + code_hits)`
- `weekly_downloads`: npm `api.npmjs.org/downloads/point/last-week/<pkg>` (window 2026-11-30..2026-12-06) or `pypistats.org/api/packages/<pkg>/recent` `last_week`. 0 for docker/remote entries.
- `github_stars`: from `gh api repos/...` for the associated repo (0 if none). For monorepos (modelcontextprotocol/servers, awslabs/mcp, cloudflare/mcp-server-cloudflare, github/github-mcp-server) all servers in the repo share the repo's stars, which inflates them.
- `official`: 1 for vendor-maintained, else 0.
- `code_hits`: remote entries only. GitHub code search `total_count` for the endpoint host (or the full URL for shared hosts: gitlab.com/api/v4/mcp, huggingface.co/mcp, learn.microsoft.com/api/mcp). It counts files that mention the endpoint, so it is a usage proxy, not users. Remote-only vendors have no download counts, so this is the only free adoption signal; it is on the same log scale but is not comparable to downloads, which is why remote servers rank below heavily downloaded stdio ones. Treat the order of remote vs stdio entries as approximate.
- CLI-bundled servers (angular, firebase, shadcn, snyk): npm downloads and stars are for the whole CLI, so they are ignored and replaced by a flat 25 (these four fell below the cut-off and are not in the list).
- Pinned entries: the brief's must-consider vendors (if real) are kept even below the cut-off. Everything else was cut at 108 ranked entries.
- Ties/rounding: score rounded to 1 decimal; list order is by score descending.

## Limits and data gaps
- GitHub code search is limited to 10 requests/minute; I paced at 7 s per query and had no failures. No npm, PyPI, pypistats, registry or `gh api` rate-limit errors were hit.
- Docker-launched entries (github-local, grafana, elastic, terraform) and docker images were NOT pulled or checked against a container registry; existence is inferred from the GitHub repo and docs. `docker.elastic.co/mcp/elasticsearch` in particular is unverified, and Elastic's README may steer users to a newer product, so treat it as the least certain entry.
- `auth` for remote servers is measured (401 vs 200). `auth` and `auth_env` for stdio servers come from vendor docs/READMEs and my knowledge, were not executed, and may be wrong in either direction (does listing tools need the credential, or only calling them?). Treat stdio `auth` as unverified; `auth_env` lists the commonly documented variable names only.
- AWS Labs servers: `auth: api-key` is a stand-in for "needs AWS credentials (AWS_PROFILE or keys)"; only the documentation server and the Knowledge remote are anonymous.
- `popularity.registry` for remote/docker entries is true only if the exact URL or image matched a registry record.
- Smithery, PulseMCP and Glama were not used (not attempted; no free no-login API was confirmed, and the registry/npm/GitHub signals were enough).
- Remote URLs I did not find evidence for were not added (e.g. Plaid below). Some other vendor remotes exist that I did not probe.
- Per-endpoint `oauth-protected-resource` metadata 404 (but a real 401 challenge): Atlassian Rovo (401 with `invalid_token` challenge; URL was in the brief), Slack (200 only at the origin level), Semgrep (origin level only).
- Per-entry run exceptions (`network`, `env`, extra `args`) and the entries paused because they cannot start in the sandbox are listed in docs/ops.md, section Network. They come from the first dry run (all nine servers that failed to start were reproduced in the sandbox image).
- `last_checked`, `last_changed` and `detected_version` were removed from `servers.yaml`: that state is written to the `data` branch by the daily run (docs/ops.md).

## Entries that are variants of the same vendor
One row per vendor product. Where a vendor has an official remote server and also a maintained local package, the remote is the row and the local package is a `variants:` entry (not graded, not ranked): GitHub (remote, with the Docker server as a variant), Notion, Sentry, Supabase, HubSpot, monday.com and PayPal. Neon, Stripe, Box and PagerDuty are remote only. The Cloudflare servers (API, Docs, Workers Bindings, Observability) are different software with different tools, so they stay separate rows joined by `vendor: cloudflare`. Other vendors with several rows (Microsoft, Google, AWS Labs, Vercel, Sentry's XcodeBuildMCP) offer unrelated products and were not merged.

## Rejects (verified problem)
- `stripe` (Stripe (local)): npm @stripe/mcp is deprecated by Stripe ('No longer maintained'); remote kept as stripe-remote
- `box` (Box): PyPI mcp-server-box: only 18 weekly downloads and repo box-community/mcp-server-box is archived; remote kept as box-remote
- `neon` (Neon (local)): npm @neondatabase/mcp-server-neon is deprecated; remote kept as neon-remote
- `pagerduty` (PagerDuty): PagerDuty/pagerduty-mcp-server repo is archived; remote kept as pagerduty-remote
- `snowflake` (Snowflake): Snowflake-Labs/mcp repo is archived (2026-05)
- `databricks-managed` (Databricks (managed)): PyPI databricks-mcp is a helper library (no author/repo metadata), not a standalone server; Databricks managed MCP URLs are workspace-specific and cannot be probed generically
- `google-maps-grounding` (Google Maps Platform Code Assist): npm @googlemaps/code-assist-mcp deprecated and repo not found
- `old-server-github` (GitHub (old)): @modelcontextprotocol/server-github: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-slack` (Slack (old)): @modelcontextprotocol/server-slack: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-puppeteer` (Puppeteer (old)): @modelcontextprotocol/server-puppeteer: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-postgres` (Postgres (old)): @modelcontextprotocol/server-postgres: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-brave-search` (Brave Search (old)): @modelcontextprotocol/server-brave-search: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-gdrive` (Google Drive (old)): @modelcontextprotocol/server-gdrive: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-server-redis` (Redis (old)): @modelcontextprotocol/server-redis: deprecated on npm and repo modelcontextprotocol/servers-archived is archived
- `old-sqlite` (SQLite (old)): PyPI mcp-server-sqlite: archived reference server (servers-archived)
- `browserbase` (Browserbase): repo browserbase/mcp-server-browserbase archived (2026-07) and npm package deprecated
- `semgrep` (Semgrep): PyPI semgrep-mcp: repo semgrep/mcp archived (2025-10); hosted remote kept as semgrep-remote
- `circleci` (CircleCI): npm @circleci/mcp-server-circleci is deprecated
- `dynatrace` (Dynatrace): repo dynatrace-oss/dynatrace-mcp archived (2026-08) and npm package deprecated
- `plaid` (Plaid): URL https://api.dashboard.plaid.com/mcp/sse returns 401 without OAuth metadata and no vendor doc page was fetched; could not verify
- `cloudinary` (Cloudinary): npm @cloudinary/asset-management-mcp: ~871 weekly downloads, repo shows 0 stars; too little evidence of use
- `todoist` (Todoist): npm @doist/todoist-ai is deprecated
- `sanity` (Sanity): npm @sanity/mcp-server is deprecated
- `elevenlabs` (ElevenLabs): repo elevenlabs/elevenlabs-mcp archived (2026-08)
- `e2b` (E2B): repo e2b-dev/mcp-server archived and npm package deprecated
- `sequential-thinking-community` (mcp-installer etc): not an MCP server (@smithery/cli)
- `storybook` (Storybook): repo storybookjs/mcp archived (2026-09)
- `mcp-remote` (mcp-remote): not an MCP server (OAuth proxy utility)
- `inspector` (MCP Inspector): not an MCP server (debugging client)

## Verified but cut for list size or low popularity
- `aws-core` (AWS Core): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-cdk` (AWS CDK): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-diagram` (AWS Diagram): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-terraform` (AWS Terraform): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-cost-analysis` (AWS Cost Analysis): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-postgres` (AWS Aurora PostgreSQL): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-lambda-tool` (AWS Lambda Tool): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-nova-canvas` (AWS Nova Canvas): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-iam` (AWS IAM): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-frontend` (AWS Frontend): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-git-repo-research` (AWS Git Repo Research): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-s3-tables` (AWS S3 Tables): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-cfn` (AWS CloudFormation): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-amazon-sns-sqs` (AWS SNS/SQS): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `aws-healthomics` (AWS HealthOmics): verified but dropped for low popularity (<10k weekly PyPI downloads) to keep list near 100
- `terraform` (Terraform): verified but below the cut-off for the ~100-110 list (score 39.9)
- `gitlab-remote` (GitLab): verified but below the cut-off for the ~100-110 list (score 39.7)
- `square` (Square): verified but below the cut-off for the ~100-110 list (score 39.6)
- `postman` (Postman): verified but below the cut-off for the ~100-110 list (score 39.1)
- `webflow` (Webflow): verified but below the cut-off for the ~100-110 list (score 38.9)
- `amplitude` (Amplitude): verified but below the cut-off for the ~100-110 list (score 38.7)
- `miro` (Miro): verified but below the cut-off for the ~100-110 list (score 38.2)
- `wix` (Wix): verified but below the cut-off for the ~100-110 list (score 36.7)
- `docker-mcp-gateway-sonarqube` (SonarQube): verified but below the cut-off for the ~100-110 list (score 36.4)
- `honeycomb` (Honeycomb): verified but below the cut-off for the ~100-110 list (score 36.1)
- `mixpanel` (Mixpanel): verified but below the cut-off for the ~100-110 list (score 35.7)
- `jina` (Jina AI): verified but below the cut-off for the ~100-110 list (score 35.4)
- `semgrep-remote` (Semgrep (remote)): verified but below the cut-off for the ~100-110 list (score 35.2)
- `devin` (Devin): verified but below the cut-off for the ~100-110 list (score 35.1)
- `newrelic` (New Relic): verified but below the cut-off for the ~100-110 list (score 34.8)
- `clerk` (Clerk): verified but below the cut-off for the ~100-110 list (score 34.6)
- `ramp` (Ramp): verified but below the cut-off for the ~100-110 list (score 33.9)
- `firebase` (Firebase): verified but below the cut-off for the ~100-110 list (score 33.0)
- `snyk` (Snyk): verified but below the cut-off for the ~100-110 list (score 33.0)
- `angular` (Angular CLI): verified but below the cut-off for the ~100-110 list (score 33.0)
- `shadcn` (shadcn/ui): verified but below the cut-off for the ~100-110 list (score 33.0)
