# servers.yaml schema

`servers.yaml` is the source list: one row per vendor product. It is edited by pull requests only. `scripts/validate.py` checks it and CI runs that check as the `validate` job. State that changes every day (last checked, last changed, detected version, grades) is not in this file. It lives on the `data` branch.

```yaml
servers:
- id: notion
  name: Notion
  maintainer: Notion
  official: true
  category: docs-knowledge
  homepage: https://developers.notion.com/docs/mcp
  repo: null
  transport: remote
  launch:
    url: https://mcp.notion.com/mcp
  args: []
  auth: oauth
  mode: requires-login
  enabled: true
  variants:
    - id: local
      name: Notion (local)
      transport: stdio
      launch:
        npm: "@notionhq/notion-mcp-server"
      args: []
      auth: api-key
      auth_env: [NOTION_TOKEN]
  popularity:
    score: 50.0
    evidence: "How the numbers were obtained, see SOURCES.md"
```

## Top-level settings

| Field | Required | Meaning |
|---|---|---|
| `min_public_grade` | no, default `D` | Lowest grade letter (`A` to `F`) that is published. A server graded below it is not shown anywhere and is not counted: no site row, page, social card, history, `index.json` entry or count. Its stored directory, including its history, is deleted, so the history starts again when the server reaches the minimum |
| `public_set` | no, default `full` | `demo` or `full`. In `demo` the published set is the graded servers whose current grade is at least `demo_min_grade`, minus `demo_exclude`, in rank order (`rank_key` in aggregate.py: unrounded score, then findings by severity, then tokens), cut to `demo_max`; servers tied with the last place on every signal are all included. It is never padded with lower grades. Requires-login, paused, failing and kept rows are not published (there is no 7-day keep in `demo`: one failed probe drops a server for that day, and it returns when it grades again). A server is also dropped unless it was checked in this run, so a run with `ids=` or a docker-launched server that is not planned drops everything it did not grade; the workflow therefore never pushes or deploys a run with `ids`. `demo_exclude` servers are never planned, so they are never probed. A server that leaves the set has its stored directory deleted, including `history.jsonl`: the file holds a published server's per-day grades only while it is in the set. The `data` branch is replaced by a single orphan commit on each push, so its git history is discarded too. In `full`, every server at or above `min_public_grade` is published as before |
| `demo_max` | no, default `10` | Most servers published in `demo` mode (a whole number, at least 1) |
| `demo_min_grade` | no, default `A` | Lowest grade letter that is published in `demo` mode |
| `grace_days` | no, default `0` (`servers.yaml` sets `3`) | Whole number from 0 to 14. In `demo` mode, a server that is already published and whose probe fails (install error, timeout, start failure, or an unresolvable version) stays published with its last good grade while its last good check is at most this many calendar days before today (days with no run count). Its row shows the date of the last good check, and nothing is added to its `history.jsonl`. Past that it is dropped and its directory deleted. A successful check starts the window again. A regrade below `demo_min_grade` drops it at once, and a server that is not already published never gets grace. `0` means no grace |
| `demo_exclude` | no, default none | Mapping of server id to a reason. An excluded server is never published in `demo` mode. The reasons are public |

The `data` branch holds only the public days of a server. The full per-day history of every graded server, including days outside the set, is kept in a private repository and is not part of this schema (see `docs/ops.md`, "Private history").

Grade artifacts hold the snapshot of every planned server until the `cleanup` job at the end of the run deletes them (a window of minutes). `cleanup` runs on success, failure and cancel (`if: always()`).

## Fields

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique, `a-z0-9` with single dashes, at most 60 characters. Used for file names, page names and issue forms |
| `name` | yes | Display name |
| `vendor` | no | Slug that groups rows of one vendor (for example the four Cloudflare servers). Not shown on the site; the site shows `maintainer` |
| `maintainer` | yes | Who maintains the server. The site shows it as the vendor name, so use the project's own name for itself |
| `official` | yes | `true` when the vendor itself maintains it |
| `category` | yes | Lowercase slug, for example `database` |
| `homepage` | yes | https link |
| `repo` | no | https link or `null` |
| `transport` | yes | `stdio` or `remote` |
| `launch` | yes | Exactly one key: `npm`, `pypi`, `docker` or `url`. A remote uses `url` (https, no userinfo, no query string). A stdio server uses `npm`, `pypi` or `docker` |
| `args` | yes | Command line arguments for a stdio server, strings. Empty for a remote |
| `auth` | yes | `none`, `api-key` or `oauth`: what listing the tools needs |
| `auth_env` | no | Names of the environment variables the server reads for `api-key` auth. Names only, never values |
| `mode` | yes | `graded` or `requires-login` (see below) |
| `enabled` | no, default `true` | `false` keeps the entry listed but never runs it |
| `opted_out` | no, default `false` | The maintainer opted out. Requires `enabled: false`. CI rejects a new entry that re-adds its id, package or URL |
| `paused_reason` | when `enabled: false` | Short public text shown on the site. Not needed for an opted-out entry |
| `bin` | no | Executable name when the package has several, or it differs from the package name |
| `network` | no, default `false` | `true` lets a stdio server reach the network while it is graded. Reviewed per entry |
| `install_scripts` | no, default `false` | `true` allows npm install scripts and PyPI source builds. Reviewed per entry |
| `env` | no | Fixed, non-secret settings for a graded stdio server, a mapping of name to value. Only the exact names and values listed in `ENV_ALLOWED` in `scripts/common.py` are accepted (today `GIT_PYTHON_REFRESH: quiet`). A new variable is added there by a reviewed pull request, with a reason |
| `anonymous_env` | no | Names of variables set to the placeholder `mcpgrader-no-credentials` for a graded `api-key` server that refuses to start without them |
| `variants` | no | Other ways to run the same product, see below |
| `popularity` | yes | How the entry was selected and ranked, see `SOURCES.md` |

Not allowed: `last_checked`, `last_changed`, `detected_version`. They moved to the `data` branch.

`popularity` holds `score` (number) and `evidence` (text), and optionally `npm_weekly`, `pypi_weekly`, `github_stars` and `registry`.

## mode

- `graded`: the server is probed every day and ranked. Every `auth: none` server is `graded`.
- `requires-login`: the server needs a login or a key to list its tools, so it is not run. The site shows it unranked as "Requires login: submit a snapshot". The maintainer of the server can submit a snapshot.

Rules the validator enforces: `oauth` is always `requires-login`, `none` is always `graded`, and a `docker` launch is always `requires-login` (listed, not run). An `api-key` stdio server may be switched to `graded` by a reviewed pull request after it listed its tools without a key. The site labels it "graded without credentials", because its tool list may differ when signed in.

## variants

A vendor has one row. When it offers an official remote server and also a local package, the remote is the row and the local package is a variant. Where a vendor has only a local package, that is the row. A variant is documentation: it is not graded and not ranked.

A variant has `id` (unique inside its row), `transport`, `launch`, `args` and `auth`, with the same rules as the row, and optionally `name` and `auth_env`.

Servers of one vendor that are different software with different tools (the four Cloudflare servers: API, Docs, Workers Bindings and Observability) stay separate rows, joined by `vendor`.

## Checks (`scripts/validate.py`)

- `min_public_grade`, when present, is one letter from `A` to `F`.
- `public_set` is `demo` or `full`, `demo_max` is a whole number of at least 1, `demo_min_grade` is one letter from `A` to `F`, and `grace_days` is a whole number from 0 to 14, and every `demo_exclude` key is an id in `servers` with a non-empty reason.
- Unique ids, matching `a-z0-9` with single dashes. No duplicate YAML keys.
- Required fields, known fields only, and the enums above.
- `launch` has exactly one key, and it matches `transport`. Names match the npm, PyPI and Docker naming rules.
- `variants` are valid and their ids are unique inside the row. No package or URL appears twice.
- `opted_out` implies `enabled: false`. With `--base`, an opted-out entry cannot be removed, and its package or URL cannot be re-added under another id.
- No value that looks like a secret: token prefixes, private keys, `Bearer` values, URLs with a user name or password, long token-like strings in `launch` or `args`.
- `env` names and values follow the rules above, and `env` only applies to graded stdio servers.
- With `--base`, changes to `network`, `install_scripts` and `env` are listed in the job summary for review.

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
.venv/bin/python scripts/validate.py
```
