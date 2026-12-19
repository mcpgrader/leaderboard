# Leaderboard operations design

This document describes how the `mcpgrader/leaderboard` repository grades about 112 public MCP servers every day, stores the results, and publishes a static site. It is a design: nothing here is enabled until the approval gates in [Rollout](#rollout) are passed.

## Approval gates

Three actions need explicit approval from the maintainer before they happen. No workflow, script or contributor may do them on its own.

1. **Repository or environment secrets.** None exist in phases 1 to 4. Adding any secret (for example a vendor API key) is a separate decision.
2. **Enabling GitHub Pages** and the first deploy to it.
3. **The first scheduled run.** The `schedule:` trigger is not in any workflow file until the phase 4 pull request adds it.

Repository settings (branch rulesets, Actions settings) are changed by the maintainer by hand. Workflows never change settings.

## Goal and scope

In scope:
- A daily, unattended grade of every enabled server that can be graded without credentials.
- Stored state per server: latest snapshot and report, last checked, last changed, detected version, tools/list hash, grade history.
- A static site built with `mcpgrader site` from that state.
- A maintainer path: request a re-grade, dispute a finding, add, remove or opt out.

Out of scope:
- Calling tools. mcpgrader never sends `tools/call` here: there is no `--config` and so no `[[probe.fixture]]`.
- Building mcpgrader from source. The repository installs a released binary.
- Docker-launched servers (3 entries, all `api-key`). They need a Docker daemon inside the sandbox. They are listed, not run.
- Holding user OAuth tokens.

Done means: a scheduled run grades the enabled servers, commits state to the `data` branch, and (after approval) deploys the site, with no secrets and no write permission in any job that runs third-party code.

## Repository layout

### `main` branch (code and source list, protected)

```
servers.yaml                 source list (human-edited, PRs only)
SOURCES.md                   how the list was built
POLICY.md                    published policy (short version; pages in docs/site/)
mcpgrader.version            pinned release tag and sha256 of the linux x86_64 asset
schema/servers.schema.json   JSON Schema for servers.yaml
scripts/plan.py              servers.yaml -> matrix with pinned versions
scripts/stage.py             one-server batch TOML for a matrix entry
scripts/aggregate.py         validate artifacts, update state, write history
scripts/validate.py          schema plus cross-field rules for servers.yaml
submissions/<id>/<date>.json maintainer-submitted snapshots (see Auth)
.github/workflows/           ci.yml, daily.yml, grade-one.yml (reusable)
.github/ISSUE_TEMPLATE/      issue forms
docs/ops.md                  this document
```

Scripts use Python 3 from the runner with PyYAML installed from a hashed requirements file. They never import anything from an artifact directory.

### `servers.yaml` changes

The draft holds `last_checked`, `last_changed` and `detected_version` as `null`. Remove them: state lives on the `data` branch, and writing it to `main` would need a bot PR every day. Add these fields:

| Field | Default | Meaning |
|---|---|---|
| `enabled` | `true` | `false` keeps the entry listed but never run |
| `opted_out` | `false` | The maintainer opted out. Requires `enabled: false`. CI rejects a new entry with the same id, package or URL |
| `paused_reason` | none | Short public text shown when `enabled: false` |
| `mode` | from `auth` | `probe` (auth none), `anonymous` (graded without credentials), `snapshot` (needs a submitted snapshot) |
| `bin` | package name | Executable name when it differs from the package name |
| `network` | `false` | `true` lets the stdio server reach the network while it is graded. Reviewed per entry |
| `install_scripts` | `false` | `true` allows npm install scripts or PyPI source builds. Reviewed per entry |
| `env` | none | Fixed, non-secret variables for a graded stdio server. Only the exact names and values in `ENV_ALLOWED` (`scripts/common.py`); a new one is added there by a reviewed pull request |
| `anonymous_env` | none | Placeholder variables for `anonymous` servers that refuse to start without them, value `mcpgrader-no-credentials` |
| `vendor` | none | Groups rows of one vendor on the site (see open questions) |

### `data` branch (state, written only by the aggregate job)

An orphan branch, so its history never mixes with code:

```
data/meta.json                       last run: date, run id, mcpgrader version, rule versions
data/servers/index.json              batch index (input to `mcpgrader site`)
data/servers/<id>/snapshot.json      latest snapshot, stderr_tail blanked
data/servers/<id>/report.json        report from the pinned mcpgrader, private findings redacted
data/servers/<id>/report.md          the same, redacted
data/servers/<id>/error.txt          only while the last probe failed
data/servers/<id>/state.json         see below
data/servers/<id>/history.jsonl      one line per run
```

Findings of the rules in `PRIVATE_RULES` keep only their rule id, severity and count in `report.json` and `report.md` (see [Private security findings](#private-security-findings)).

`data/servers` is a valid batch directory, so `mcpgrader batch --regrade data/servers` and `mcpgrader site data/servers` work on it directly.

`state.json`:

```json
{"id":"playwright","status":"graded","source":"probe",
 "last_checked":"2026-12-09","last_changed":"2026-12-09",
 "detected_version":"0.0.86","server_version":"0.0.86",
 "pinned":{"npm":"@playwright/mcp","version":"0.0.86","integrity":"sha512-..."},
 "tools_hash":"sha256:...","grade":"B","score":84,
 "mcpgrader":"0.4.5","rules":{"rubric":"..","security":"..","performance":"..","migration":".."},
 "last_success":"2026-12-09","failing_since":null,
 "reproduce":"npx -y mcpgrader@0.4.5 -- npx -y @playwright/mcp@0.0.86"}
```

`history.jsonl`, one compact line per run per server (about 150 bytes, so about 6 MB a year for 112 servers):

```json
{"d":"2026-12-09","v":"0.0.86","g":"B","s":84,"t":"3f9a1c2e","m":"0.4.5","src":"probe","st":"ok"}
```

`st` is `ok`, `fail`, `skip` or `regrade`. `t` is the first 8 hex characters of `tools_hash`.

`snapshot.json`, `report.json` and `report.md` are rewritten only on a material change: a new detected version, a new tools hash, a new grade letter, a status change, or a new mcpgrader or rule version. Daily-only values (`last_checked`, score jitter) go to `state.json` and `history.jsonl`. This keeps diffs readable and the branch small.

### Site output

Built in the aggregate job into `site/` and uploaded as the Pages artifact. It is not committed anywhere. Pages serves it at `/leaderboard/`, so `--base-url /leaderboard/`.

### Where the data lives: decision

**Recommendation: a separate `data` branch.** Main requires pull requests and green CI. A daily bot PR does not fit that: a PR opened with `GITHUB_TOKEN` does not trigger workflows, so its required checks never report and it cannot merge. Making it work needs a GitHub App or a personal token (a secret), auto-merge, and a bypass on the ruleset, every day. A `data` branch keeps `main` fully protected and reviewable, needs only `contents: write` in one job, and is easy to roll back (`git revert` on the branch, or delete it and regrade). Its ruleset blocks force pushes and deletion; it does not require PRs.

## Installing mcpgrader

`mcpgrader.version` pins a tag and the sha256 of the `mcpgrader` binary extracted from `mcpgrader-x86_64-unknown-linux-gnu.tar.gz`. Each job downloads `install.sh` from that tag (not from `main`), runs `install.sh --version <tag> --dir "$RUNNER_TEMP/bin"`, then on linux x86_64 checks the installed binary against the pinned sha256. `install.sh` already checks the release's own `.sha256`; the pinned hash also protects against a replaced release asset. The GitHub Action is not used: it grades one server and posts PR comments, and has no `batch` mode.

Bumping the pin is a PR, and nothing opens it automatically: a new mcpgrader release reaches this site only once it is merged (steps in [CONTRIBUTING.md](../CONTRIBUTING.md#bump-the-mcpgrader-pin)). Its CI runs `batch --regrade` over a copy of the stored snapshots and puts a grade diff in the job summary, so rule changes are reviewed before they reach the site.

## Daily workflow

`daily.yml` has four jobs. Phase 2 has only `workflow_dispatch`; phase 4 adds the schedule.

```yaml
on:
  schedule: [{cron: "0 6 * * *"}]     # added in phase 4 only
  workflow_dispatch:
    inputs:
      ids: {type: string, default: ""}  # optional comma list, for re-grades
      publish: {type: boolean, default: false}
permissions: {}
concurrency: {group: leaderboard-daily, cancel-in-progress: false}
jobs:
  plan:      # contents: read. Resolves versions, emits the matrix
  grade:     # permissions: {}. uses ./.github/workflows/grade-one.yml, matrix, max-parallel 10
  aggregate: # contents: write. needs [plan, grade], if: always() && plan succeeded
  deploy:    # pages: write, id-token: write. environment github-pages
```

### 1. Plan (trusted, no third-party code)

`scripts/plan.py` reads `servers.yaml` from `main` and keeps entries with `enabled: true` and `mode` `probe` or `anonymous`. For each it resolves and pins the version for this run:

- npm: `npm view <pkg>@latest version dist.integrity deprecated --json`.
- PyPI: `https://pypi.org/pypi/<pkg>/json`: `info.version`, the wheel sha256, and whether a wheel exists.
- Docker: `docker buildx imagetools inspect` digest (recorded for listed entries, not run).
- Remote: nothing to resolve. The detected version is `serverInfo.version` from the snapshot.
- CLI release or image: nothing to resolve, the pins are in `servers.yaml` (see [CLI grading](#cli-grading)).

The output is a JSON matrix of `{id, subject, kind, package, version, integrity, url, bin, args, network, install_scripts, anonymous_env, env}` (a CLI entry adds `command`, and a release or image entry `sha256`, `archive`, `bin_path` or `image`). The aggregate job reads this plan output, never the artifact, for anything it trusts.

### 2. Grade (one job per server, untrusted)

Recommendation: a per-server matrix job, each running `mcpgrader batch` on a one-server TOML. Rejected: one `batch --jobs N` job for everything (one bad package can affect every other server in the same VM and filesystem) and `snapshot` plus `check` per server (more glue, same result; `batch` already writes `snapshot.json`, `report.json`, `report.md`, `error.txt` and an index row with `errorKind`).

Each matrix job runs on a fresh GitHub-hosted VM, which is the main isolation boundary. Steps:

1. Check out `main` with `persist-credentials: false`. No `actions/cache`, and no `cache:` option on any setup action.
2. Install the pinned mcpgrader binary.
3. Prepare `/tmp/example/fs` and a one-commit git repository at `/tmp/example/repo` on the host (needed by the reference filesystem and git servers), mounted read-only. The same directory holds `kubeconfig` (a dummy cluster, no credentials) and `k8s.toml` for `kubernetes-containers`.
4. **Install container** (network on): `npm install --ignore-scripts --no-audit --no-fund --prefix /pkg <pkg>@<version>`, or `uv pip install --no-build --target /pkg <pkg>==<version>`. Only npm or uv runs here; package code does not, because install scripts and source builds are off unless `install_scripts: true`.
5. `scripts/stage.py` writes the one-server TOML: `command` is the package's executable inside the container, `timeout = 90`, `args = { no_warmup = true }`. A remote gets `url` and `user_agent = "mcpgrader-leaderboard (+https://github.com/mcpgrader/leaderboard)"` (mcpgrader 0.3.0 and later; not treated as a credential).
6. **Grade container**, started with a plain `docker run` from a host step:

```bash
timeout 300 docker run --rm --network none --user 1001:1001 --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 512 --memory 2g --cpus 2 \
  -v "$PKG:/pkg:ro" -v "$BIN:/opt/mcpgrader:ro" -v "$CFG:/cfg:ro" -v "$OUT:/out" \
  -e HOME=/tmp "$IMAGE@$DIGEST" \
  /opt/mcpgrader/mcpgrader --no-interactive batch /cfg/one.toml --out /out
```

   `--network none` applies to stdio servers unless `network: true`; remotes need the network but only mcpgrader runs in that container. Images (`node:22-bookworm-slim`, a Python 3.12 slim image) are pinned by digest. Exit 0 and 2 are accepted; anything else, or 124 from `timeout`, marks the server failed.
7. Upload `out/<id>/` as artifact `grade-<id>`, the only way to hand it to `aggregate`. The `cleanup` job deletes it when the run ends.

Settings: `permissions: {}`, no `secrets:` passed to the reusable workflow, `timeout-minutes: 12` per job, `fail-fast: false`.

Why `docker run` and not a job `container:`: the runner mounts the host Docker socket into job containers, which gives the package root on the VM. A plain `docker run` without that mount keeps the package away from the runner process and its runtime token.

Why the direct executable and not `npx -y`: `npx` downloads at start, which needs the network, and is warmed up (started twice). The executable path is not a package-manager command, so there is no warm-up and no second download. The public reproduce command still uses `npx -y <pkg>@<version>` or `uvx <pkg>==<version>`; the methodology says the leaderboard measures a pre-installed start.

### 3. Change detection

In the aggregate job, after the trusted regrade:

- `tools_hash` = sha256 of the sorted `tools[].hash` values in the regenerated `report.json`. These are mcpgrader's canonical per-tool hashes (the ones `lock` uses), so no second canonicalisation is needed.
- `detected_version` = the pinned package version, or `serverInfo.version` for a remote.
- `last_checked` is set to today for every server that was probed. `last_changed` is set only when `detected_version` or `tools_hash` differs from the stored state, or on the first run.
- A grade change caused only by a new mcpgrader or rule version is not a server change. It writes a history line with `"src":"regrade"`.

Every enabled server is probed daily, even when its version is unchanged: the probe is cheap, remotes have no reliable version, and it keeps "last checked" honest.

### 4. Aggregate (trusted, never runs third-party code)

1. Check out `main` (scripts) and the `data` branch, both with `persist-credentials: false`.
2. Install the pinned mcpgrader.
3. If the pinned mcpgrader or any rule version differs from `data/meta.json`, run `mcpgrader batch --regrade data/servers` first. This regrades stored snapshots offline, including servers not probed today (submitted, paused, failing), without probing anyone again.
4. Download each `grade-<id>` artifact into its own directory and validate it (see [Untrusted artifacts](#untrusted-artifacts)).
5. Copy each valid `snapshot.json`, with `stderr_tail` set to `""`, into a staging batch directory and run `mcpgrader batch --regrade staging`. The job's own `report.json` and index row are discarded; the grade always comes from the trusted binary.
6. Compare with stored state; on a material change copy snapshot and reports into `data/servers/<id>/`. Write `state.json`, append `history.jsonl`.
7. A failed probe is not published. In demo mode a server that was already published stays for up to `grace_days` failed days (see [Grace period](#grace-period)), then drops out. The 7-day "kept" handling applies only to the full ranking.
8. Run `mcpgrader batch --regrade data/servers` to write `index.json`, then append rows for `snapshot`-mode and paused servers in the batch index shape with a `note` (regrade drops note-only rows).
9. `mcpgrader site data/servers --out site --title "MCP server leaderboard" --base-url /leaderboard/ --issues-url https://github.com/mcpgrader/leaderboard/issues/new --date <today>`.
10. With `LEADERBOARD_HISTORY_TOKEN` set, also append the day to the private history (see [Private history](#private-history)). Commit to `data` and push with `GITHUB_TOKEN` passed in that one step. Upload the Pages artifact only when `publish` is on and `PUBLISH_ENABLED` is `true`. No `site` or `plan` artifact: the plan reaches `aggregate` as a job output.

### Minimum public grade

`min_public_grade` in `servers.yaml` (default `D`) keeps servers graded below it out of everything the repository publishes or commits. There is no private store: everything committed to `data` is public. So a server is published only while it has stored evidence of a public grade, and a server with no stored public state gets no row, directory or count.

- `aggregate.py` regrades each snapshot. A server graded below the minimum has its `servers/<id>/` directory in the data checkout (history included) removed, and no state or history line is written. History starts again when the server reaches the minimum.
- A failed probe or an unresolved version of a server with no stored public state (new, or removed because it went below the minimum) writes nothing: no directory, state, history, `error.txt` or row, and no count. Only servers with a previous public grade get the failing and kept handling.
- Paused rows are emitted only for servers with stored public state. Never-graded paused servers are not listed. Requires-login rows come from `servers.yaml`, never have grades, and stay.
- `build_index` regrades every stored snapshot and fails the run if that regrade fails, so stale reports cannot pass through. Any stored directory whose `report.json` or `state.json` grade is below the minimum is removed, and any index row below the minimum is dropped.
- Counts (`graded`, `kept`, `failed`, `requires-login`, `paused`) come only from rows actually published. There is no "hidden" or "not probed" counter, and no id is printed.
- Guard: after the site is built, `aggregate.py` checks against an allowlist of published names (graded rows at or above the minimum, failing, kept and paused rows backed by stored public state, and requires-login rows). It fails the run, with a message that names no id, if the site has a `servers/<id>.html` or `og/<id>.png` outside it, the data dir has a `servers/<id>/` outside it, any index row is outside it, or any stored state, report or index row grades below the minimum. Nothing is committed or uploaded after a failure.
- `--site` is emptied before each build. `aggregate.py` refuses a `--site` that is the working directory, the repository, the data directory or a parent of them.
- Grade artifacts: `grade_one.py` uploads only `snapshot.json`, `error.txt` and an `index.json` reduced to error kinds. It no longer uploads `report.json` or `report.md`, and prints no grade or score. The grade is computed only in `aggregate`.
- Grade artifacts exist only while the run is going: the `cleanup` job deletes them when it ends (see [Artifacts](#artifacts)).
- Residual, accepted: `servers.yaml` is public, so anyone comparing it with the site can see which enabled, graded servers are missing.
- The `data` branch is replaced by one orphan commit on every push, so a server that later drops out is not visible in past commits (see [Demo mode](#demo-mode)).
- `tests/test_min_public_grade.py` runs `aggregate.py` against a stub mcpgrader (`tests/stub_mcpgrader.py`) and checks all of the above. CI runs it with `python -m unittest discover -s tests`.

### 5. Deploy

`deploy` runs only when `publish` is true (manual) or, for scheduled runs, when the repository variable `PUBLISH_ENABLED` is `true`. It uses the `github-pages` environment with required reviewers. Removing the reviewer requirement for unattended daily deploys is itself a maintainer decision after phase 4.

### Runtime and cost

- Matrix size: about 80 of 112 (42 `auth: none` plus the `api-key` stdio servers that pass the anonymous dry run). The 26 OAuth entries and 3 Docker entries are not run.
- Per job: VM start 15 to 30 s, image pull 15 to 30 s, install 10 to 90 s, probe 5 to 90 s. Typically 2 to 3 minutes, capped at 12.
- About 200 job-minutes a day. Standard GitHub-hosted runners are free for public repositories.
- Concurrency: the Free plan allows 20 concurrent jobs per account, shared by every repository in the organization, including mcpgrader's own CI. `max-parallel: 10` leaves room for it. Wall clock: about 25 to 35 minutes for grading plus about 5 for aggregate.
- A matrix allows up to 256 jobs, enough for growth to about 250 servers.
- Scheduled runs can start late at busy times; a minute past the hour start helps. GitHub disables schedules in public repositories after 60 days without repository activity, and bot pushes to `data` may not count, so the maintainer watches for that email.

## Safety

The daily run executes about 80 third-party packages. Treat it as arbitrary code execution.

### Isolation per server

- One fresh VM per server (matrix job) and, inside it, a non-root container with no capabilities, no Docker socket, a read-only root, memory, CPU and PID limits, and no network for stdio servers.
- The server process gets only `PATH`, `HOME` and `anonymous_env` placeholders; mcpgrader passes nothing else.
- No secrets anywhere in phases 1 to 4. Grading jobs have `permissions: {}`. Only the aggregate job has `contents: write`, and it never runs package code.
- No shared caches between servers or runs, so one package cannot poison what another job restores. CI fails if a workflow uses `actions/cache` or a `cache:` input.
- Every action is pinned by commit SHA; Dependabot proposes updates.

### Artifacts

Until launch, no third-party grade or gradeable data may stay downloadable from this public repository. Artifacts of a public repository can be downloaded by any signed-in GitHub user.

- `daily.yml` uploads only the `grade-<id>` artifacts (the snapshots `aggregate` needs) and, when publishing, the Pages artifact. A final `cleanup` job (`needs` every other job, `if: always()`, `actions: write`) deletes every artifact of the run through the REST API, retries, writes the number left to the job summary and fails if it is not 0. Artifacts are downloadable only while the run is going.
- `ci.yml` uploads nothing.
- `tests/test_workflow_artifacts.py` fails CI if `ci.yml` (or any new workflow) uploads an artifact, if a `site`, `plan` or `dry-run-site` artifact comes back, or if any uploading job in `daily.yml` is not awaited by that `cleanup` job.
- Residual: if a run is cancelled before `cleanup` can start (for example the runner is lost), its artifacts stay until their 1-day retention ends. Delete them by hand: `gh api repos/mcpgrader/leaderboard/actions/runs/<run>/artifacts --jq '.artifacts[].id' | xargs -I{} gh api -X DELETE repos/mcpgrader/leaderboard/actions/artifacts/{}`.

### Inspecting a run

Real results are never downloaded from a run. To look at them, reproduce the run locally (Docker and the pinned mcpgrader):

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
sh scripts/install-mcpgrader.sh .bin                    # the pinned version
.venv/bin/python scripts/plan.py --ids "" --out plan.json   # or --ids a,b for a few servers
jq -c '.entries[]' plan.json | while read -r e; do
  id="$(printf '%s' "$e" | jq -r .id)"; printf '%s' "$e" > entry.json
  python3 scripts/grade_one.py --entry entry.json --out "artifacts/grade-$id" --mcpgrader .bin/mcpgrader
done
.venv/bin/python scripts/aggregate.py --plan plan.json --artifacts artifacts --data local-data \
  --mcpgrader .bin/mcpgrader --site local-site --base-url /leaderboard/
python3 -m http.server -d local-site
```

Keep the output local, or share it through the private `mcpgrader/mcpgrader-dev` repository. Never attach it to an issue or PR here.

### Untrusted artifacts

Everything in `grade-<id>` is untrusted, including files the host step wrote, because a container escape would control the VM. The aggregate job:

- Uses the server id from the plan output, never a name from the artifact, and ignores artifacts it did not expect.
- Rejects symlinks, files outside the allow-list (`snapshot.json`, `report.json`, `report.md`, `error.txt`, `index.json`), any file over 5 MB, and more than 10 MB per server. mcpgrader's `load_snapshot` has no size cap of its own.
- Parses `snapshot.json` only through the pinned mcpgrader (typed deserialisation in `batch --regrade`). A snapshot that does not load counts as a failed probe.
- Uses `error.txt` only as text, cut to 400 characters; `errorKind` must be one of mcpgrader's known kinds or is dropped.
- Relies on `mcpgrader site`, which escapes HTML and runs `clean` on server text, and on `Report::new`, which cleans names, versions and findings.

Residual risk: a package that escapes the container could forge any artifact in its run. The impact is wrong data on the site for one day, not credential loss, because the VM holds no secrets.

### Network

GitHub-hosted runners have no built-in egress filter. What is practical:
- Package code runs with `--network none` unless `network: true` was reviewed.
- The install container needs the registry but runs only npm or uv, with install scripts and source builds off.
- Remote probing sends only what mcpgrader already sends: `initialize`, `tools/list` (timed 5 times plus a second list), the other list calls, the read-only raw session, and up to 5 `OPTIONS`. Never `tools/call` or `ping`, and never through `mcp-remote`.
- Optional in phase 2: an egress audit action in audit mode, to see what install steps reach.
- The entries below are the reviewed per-entry exceptions in `servers.yaml`. Keep this list in step with the file.

| Entry | Exception | Why |
|---|---|---|
| `svelte` | `network: true` | At start it fetches the public docs index `https://svelte.dev/docs/experimental/sections.json` and crashes (`fetch failed`) without it. No credentials are involved. The version is resolved fresh each day, so a new upstream release gets the same egress without a new review: re-check this entry when its version changes |
| `ref-git` | `env: GIT_PYTHON_REFRESH: quiet` | GitPython raises `ImportError` at start when no `git` executable exists, and the pinned Python image has none. Its tools are listed, never called |
| `kubernetes-containers` | `args: [--config, /tmp/example/k8s.toml]` | It exits at start without a kubeconfig context. The fixture is a dummy cluster with no credentials, written by `scripts/grade_one.py` |
| `motherduck` | `args: [--db-path, ":memory:", --read-write]` | An in-memory database is refused without `--read-write` |
| `xcodebuild` | `args: [mcp]` | The bare command prints help and exits 1. On Linux the `mcp` subcommand lists the tools available there (24 at 2.7.0); macOS-only tools are not offered, and no macOS runner is used |

Paused (`enabled: false`), because no safe setting makes them start in the sandbox. Each has a public `paused_reason`:

| Entry | Cause |
|---|---|
| `azure` | The .NET binary needs libicu and libssl, which `node:22-bookworm-slim` lacks. It aborts with a signal, which `@azure/mcp` reports as exit code 0 |
| `chroma` | `chroma-mcp` 0.2.6 pins `mcp` 1.6.0, which fails to import against the current pydantic (`cannot import name 'eval_type_backport'`) |
| `gcloud` | `gcloud executable not found`: it wraps the gcloud CLI, which the image lacks |
| `pulumi` | It creates `dist/.cache` inside its own package at start, and the package is mounted read-only |
| `serena` | `serena-agent` depends (through `pywebview`) on `proxy_tools`, which has no wheel, and installs use `--only-binary :all:` |

### Timeouts and pinning

`timeout = 90` per probe, `timeout 300` around `docker run`, `timeout-minutes: 12` per job, 60 for aggregate. `no_warmup = true` is set although the direct executable is never warmed up anyway. The pinned version, npm integrity or wheel sha256, image digest and mcpgrader version are recorded in `state.json` for every run.

### A package that turns malicious

1. Contained: no network, no secrets, no write token, a throwaway VM.
2. Detected: a new version, a tools hash change, new SEC findings, or a report from users.
3. Response: a one-line PR sets `enabled: false` and `paused_reason`. The row shows "Paused" with the reason and the last good date. Report the version to the registry and the vendor; for a security issue, use the vendor's private channel.
4. Kill switch: the maintainer can disable `daily.yml` from the Actions page.

## Servers that need auth

The list has 44 `api-key` and 26 `oauth` entries. Neither can run unattended with credentials without secrets.

| Option | Verdict |
|---|---|
| (a) Vendor API keys as environment secrets | Later, per vendor, only with approval |
| (b) Grade what is public | Default for `api-key` stdio servers that list tools without a key |
| (c) Maintainer-submitted snapshots via PR | The path for everything else |
| (d) List as "requires auth: submit a snapshot" | Default for the rest |

**Decided: (b) where it works, otherwise (d), with (c) as the way out of (d).** In `servers.yaml` this is `mode: graded` or `mode: requires-login` (see docs/schema.md); the `anonymous`/`snapshot` names below are the design-time terms for the same split. In phase 2 every `api-key` stdio server is tried once without credentials (network off, placeholders if needed). Those whose `tools/list` succeeds become `mode: anonymous` by a reviewed PR and are ranked with a "graded without credentials" label, because their tool list may differ when signed in. All others, all 26 OAuth entries, the one `api-key` remote and the 3 Docker entries are `mode: snapshot` and show in a separate, unranked "Requires credentials" table with a link to submit a snapshot.

### (c) Submitted snapshots

1. The server's maintainer runs `npx -y mcpgrader@<pinned> snapshot --out snapshot.json -- <their launch command>` (or a URL with `--header "Authorization: Bearer ${TOKEN}"`) and opens a PR adding `submissions/<id>/<YYYY-MM-DD>.json`.
2. CI (`validate-submission`, read-only, no network for grading): size under 2 MB; loads with the pinned `mcpgrader check --snapshot`; `target` matches the `servers.yaml` entry (exact URL, or the command names the package); `mcpgrader_version` is a released version no older than two minor releases; `errors` empty; `stderr_tail` empty; a secret-pattern scan over the whole file. The grade goes into the job summary.
3. A reviewer checks that the PR author is a public member of the vendor's GitHub organization or a listed maintainer of the server's repository, and records the login.
4. The aggregate job grades the newest submission with the current rules, like any stored snapshot.

A snapshot cannot be proven genuine. It is shown as such: a "Submitted by maintainer" marker in the table and, on the server page, "Submitted by `<login>`, captured `<date>`, with mcpgrader `<version>`. Regraded by the leaderboard, not independently verified." In the demo, submitted snapshots are on hold: they are not graded or shown, and the form stays open only so links keep working. When they are accepted again, submissions expire after 90 days and the row returns to "Requires credentials". If a later anonymous or keyed probe of the same version gives a different tools hash, the probe wins and the row is flagged.

### (a) Vendor keys, later

Only for a vendor-official package whose vendor supports key auth for MCP, with a free, minimal-scope account the maintainer creates. Keys go in a dedicated environment with required reviewers, available only to that server's job, passed through `env` with `${VAR}` and never in `args`. The job needs the network, so the container runs with it. `stderr_tail` is blanked before storage because a server may print its environment. This adds secrets and is an approval gate.

## Maintainer path

### Issue forms

- `regrade.yml`: request a re-grade (id, reason). A maintainer runs `daily.yml` with `ids`.
- `false-positive.yml`: "Dispute a finding or grade" (server, optional rule id, finding, why). It keeps the `false-positive` label and no `dispute` label exists. The file name is fixed: `mcpgrader site` appends `?template=false-positive.yml` to `--issues-url`.
- `add-server.yml`: add my server. The form asks for the same fields as `servers.yaml`; a PR is preferred.
- `remove-server.yml`: request removal of a server (label `opt-out`). Asks for proof of maintainership.
- `config.yml`: blank issues off; links to private vulnerability reporting, the published pages (maintainers, notice process, methodology) and `POLICY.md`.

PRs against `servers.yaml` run `validate` (schema plus cross-field rules) and `dry-run`.

### Published policy (`POLICY.md` and `docs/site/`)

`POLICY.md` is the short version. The full text is five pages in `docs/site/` (`methodology`, `disclaimer`, `maintainers`, `notice-process`, `privacy`). The site generator renders them and links them from the footer and every server page. Edit the Markdown, never the output. Links between them use `<slug>.html`.

- Every grade is reproducible: each server page prints the exact command with pinned versions.
- We aim to respond to disputes, re-grades and removal requests within 3 business days. A confirmed false positive is fixed in mcpgrader, with a regression case, and the server is regraded.
- A removal request from a maintainer is honoured, and the server is hidden within 24 hours (see [Hide a server now](#hide-a-server-now)) and stays hidden while it is reviewed; we reply within 3 business days. The entry stays as `enabled: false, opted_out: true` so it is not added again; its data and pages are removed from the next build, and history is deleted on request.
- Servers are probed at most once a day, with an identifying User-Agent on HTTP, and tools are never called.
- Security findings are described as "suspicious", never "malicious".
- Findings of the rules in `PRIVATE_RULES` are published with their rule id, severity and count only, and a new one is held back for up to 90 days (see [Private security findings](#private-security-findings)).

### Before the first public run

Each maintainer gets a preview before anything is published (phase 3): an issue in the server's repository with the grade, the report summary and the reproduce command, and 14 days to respond. If the report has a security error, or a finding of a rule in `PRIVATE_RULES`, contact goes through the vendor's private security channel first, never a public issue (see [Private security findings](#private-security-findings)). Progress is tracked in one checklist issue in this repository.

## Runbooks

Commands use the `gh` CLI. Repository settings are changed by the maintainer by hand (see [Approval gates](#approval-gates)).

### Demo mode

The leaderboard launches as a demo. Keys in `servers.yaml` (see [schema.md](schema.md)):

| Key | Meaning |
|---|---|
| `public_set` | `demo` publishes only the demo set. `full` publishes the full ranking |
| `demo_max` | Most servers shown, the top N by score. The list is never padded |
| `demo_min_grade` | Lowest grade shown in demo mode (`A`) |
| `grace_days` | Consecutive failed days a published server stays shown with its last good grade (`3`; `0` turns it off) |
| `demo_exclude` | Ids that are not probed at all. Today `microsoft-learn` and `deepwiki`, whose hosted-service terms have not been reviewed |

In demo mode only servers that grade A on today's run are published. Requires-login, paused and failing servers are not published, and a server that was not published before and fails its probe is not published (see [Grace period](#grace-period) for one that was). Submitted snapshots are on hold. No grade below A is published, so the 14-day notice does not apply yet.

CLI rows (`kind: cli`) are planned and graded only while the top-level `cli_public` is `true`. While it is `false` (the default) they are not planned at all, and `aggregate.py` would never publish one anyway: nothing published changes. With `cli_public: true` the demo set is chosen per kind (top `demo_max` MCP servers and top `demo_max` CLIs, same ties, grace and exclusion rules), and the site notice mentions command-line tools. See [CLI grading](#cli-grading) and [schema.md](schema.md#cli-rows).

### CLI grading

A `kind: cli` row is graded by a different mcpgrader command and rubric, and goes through the same plan, grade and aggregate jobs.

1. **Plan.** `plan.py` plans CLI rows only while `cli_public` is `true`. While it is `false` no CLI is planned, so it has no grade job, artifact name or log line, and it is not graded or kept in the private history until `cli_public` turns on. Every entry has `subject` (`mcp` or `cli`); `kind` is the launch type. `npm` and `pypi` are resolved from the registries. `release` uses the `version`, `url`, `sha256`, `archive` and `bin_path` pinned in `servers.yaml`: no network lookup, never "latest". `image` uses a digest-pinned image of `scripts/images.json`; its version is detected later (`cli.version`). The entry also holds `command`, the executable and fixed `args`.
2. **Install** (network on, in the grade job, before the isolated grade step):
   - `npm` and `pypi`: as for a server, in the install container, with install scripts and source builds off.
   - `release`: `grade_one.py` downloads the url with `urllib` (https only; the host must be `github.com`, a `RELEASE_HOSTS` host or GitHub's release CDN `objects.githubusercontent.com`, `release-assets.githubusercontent.com` or `github-releases.githubusercontent.com`; every redirect hop is re-checked before it is requested; size capped; 120 s wall-clock deadline), then compares the sha256 with the pin **before it extracts anything**. A mismatch, a failed download, an unsafe archive or a missing `bin_path` fails the server with error kind `install`.
   - `image`: nothing to install, the tool is in the image.
3. **Safe extraction** (`tar.gz`, `tar.xz`, `zip`; `raw` is the executable itself). Only files and folders are accepted. Every symlink, hardlink, device and fifo member fails the install (kind `install`), because a release needs none. Absolute paths, `..` parts, backslashes and control characters are rejected, and every folder and file write checks that the real path of its parent is inside the extraction folder. File ownership and `setuid` bits are not kept (files are 0755 or 0644). Entries (folders included) and uncompressed bytes are capped, counted as entries are read and as bytes are written, whatever sizes the archive declares. Only the file at `bin_path` is copied to `/pkg/bin/<name>`; the rest of the archive is discarded.
4. **Grade.** The same isolation as a server (`--network none --read-only --tmpfs /tmp -e HOME=/tmp`, the limits, `/pkg:ro`, the non-root user), without the example directory. `PATH` starts with `/pkg/bin:/pkg/node_modules/.bin`. The container runs `mcpgrader --no-interactive cli snapshot --out /out/<id>/snapshot.json -- <command>`, with the allowed `env` of the row passed as `--env KEY=VALUE` (and `PATH`, and `PYTHONPATH` for PyPI the same way). Images: `node` for npm, `python` for PyPI, `debian` for a release, the row's key for `image`. The artifact holds only `snapshot.json` or the error files, as for a server.
5. **Aggregate.** The snapshot must say `kind: cli` (a missing `kind` means `mcp`); a snapshot of the other kind fails the server. Because the artifact is untrusted, `command` and `name` in the snapshot are replaced by the command from the plan before `batch --regrade`, and the site target is the command from `servers.yaml`. A snapshot that mcpgrader refuses (`errorKind: invalid_snapshot`, forged or over its limits) is a failed probe. The report uses the pinned mcpgrader's CLI rubric (`rubric` in the report, e.g. `cli-v0`, `cli-v1`); the version is `cli.version` (else the pinned version, else empty); the content hash is made of the sorted command paths and the root help tokens. State and history lines of a CLI have `kind: cli` and `k: "cli"`. The reproduce command is `npx -y mcpgrader@<version> cli -- <command>`, which assumes the tool is already installed.
6. **Publishing.** `cli_public: false`: CLIs are not planned, so nothing is graded or recorded for them. If one reaches `aggregate.py` anyway (a hand-made plan), it is never stored in `data` or published, and its day is recorded in the private history with `k: "cli"` and `pub: false`. `cli_public: true`: CLIs are published like servers, per kind. The guard checks every published row's `kind` against `servers.yaml`, that no CLI row is public while `cli_public` is false, and that a CLI history line has exactly the public keys plus `k`.

Error kinds: those of mcpgrader, plus `install` (a release that could not be installed) and `invalid_snapshot`.

#### Grace period

A server that is already published and whose probe fails (install error, timeout, start failure, or an unresolvable version) stays published with its last good grade while its last good check is at most `grace_days` calendar days before today. This keeps one flaky night from emptying the list.

- The window is anchored on the last good check, not on the first failure. Days with no run count too, several runs on one day count once, and a failing re-run on a day that already succeeded changes nothing. Good on D0 and failing on D1 to D3 stays; the failure on D4 drops it. A date earlier than the last good check gets no grace.
- The row shows the date of the last good check, so after two days it carries the "Nd ago" stale marker, and the index row carries the `note` "The latest check didn't complete. Showing the last good result from <D Mon YYYY>." mcpgrader 0.4.5 does not render a `note` on a graded row; 0.3.4 will.
- Nothing is added to its public `history.jsonl` on those days. It keeps its rank by its last good report and counts toward `demo_max`, so better servers that graded today can push it out.
- Once it drops, its directory is deleted. A successful check starts the window again.
- A regrade below `demo_min_grade` (a new check or a rule change), `demo_exclude`, pausing or opting out drops it at once. A server that was never published gets no grace.
- The allowlist guard re-derives this from the stored state: a published server not checked today needs a public grade and a last good check inside the window.

- **Switch to full:** set `public_set: full` by PR. Before that, send the 14-day notices (see [Before the first public run](#before-the-first-public-run)).
- **Orphan data branch:** each push replaces `data` with one orphan commit, so git history is discarded. `history.jsonl` per published server is kept while it is in the set and deleted when it leaves. The branch does not exist until the first push, and no ruleset is set on it. If a ruleset is ever added, it must allow force pushes by GitHub Actions, or the push fails.
- **Cron gating:** the 06:00 UTC cron is on. Both the data push and the deploy need the `PUBLISH_ENABLED` variable, for scheduled and manual runs. A manual run also needs its `push_data` and `publish` inputs on.
- **Partial runs:** a run with `ids=` grades only those servers. Do not use it to push data or deploy, because the published set would be incomplete. Leave `ids` empty for those runs.
- **Artifacts:** grade artifacts hold snapshots of every probed server until the `cleanup` job deletes them at the end of the run, which is minutes. It runs on failure and cancel too.

### Private history

The public `history.jsonl` of a server is deleted when it leaves the published set, and the `data` branch has no git history. To keep a continuous record anyway, the run also stores the complete per-day history of every graded server in a private repository. It is never published.

- **Where:** the `leaderboard-history` branch of `mcpgrader/mcpgrader-dev` (private). The first run creates it. Unlike `data`, it is not orphaned on each push: every run adds a normal commit (`history: <date>`), so git history is kept.
- **Layout:** `history/<id>.jsonl`, one line per probed server per day. Each line is the public line (`d`, `v`, `g`, `s`, `t`, `m`, `src`, `st`) plus `"pub": true|false`: whether the server was published on that day. It covers days outside the demo set, below `demo_min_grade`, failed days and grace days. A grace day is `pub: true` with `st: fail`; it never reaches the public history. A same-day line is replaced. Lines the script cannot read are kept as they are. `pub` is `true` only when the run publishes its output (see **Deploying**); a run that does not records every line as `pub: false`.
- **Token and environment:** the secret `LEADERBOARD_HISTORY_TOKEN` is an environment secret, not a repository secret. The `aggregate` job runs in the environment `private-history` (no URL). The job env holds only `HAS_HISTORY_TOKEN`, whether the secret is non-empty. The token itself is passed only to the three steps that use it (the branch lookup, the private checkout and the push), never to the Aggregate step or `ci.yml`. The derived base64 credential is masked in the log. Setup, by the maintainer by hand:
  1. Create a fine-grained personal access token whose only repository is `mcpgrader/mcpgrader-dev`, with `Contents: Read and write`.
  2. In `mcpgrader/leaderboard`, Settings, Environments, create `private-history` (GitHub also creates it by itself the first time the job runs). Deployment branches: selected branches, `main` only. No required reviewers.
  3. Add the token as an environment secret named `LEADERBOARD_HISTORY_TOKEN` in that environment.
  Until then the secret is empty and the run skips the private history with the warning below.
- **Deploying:** `aggregate.py --deploying` tells the script that the run's output becomes public. The workflow passes it when the run is scheduled, or is a manual run with `ids` empty and `publish` or `push_data` on, and `PUBLISH_ENABLED` is `true`. Without it every line written that day is `pub: false`, so a run that does not publish records nothing as public. The guard still accepts today's ok line in such a run.
- **No token, or the branch cannot be read:** the run prints `::warning::private history skipped: LEADERBOARD_HISTORY_TOKEN is not set` (or `... could not read the leaderboard-history branch`) and continues without `--private-history`. Only `git ls-remote` exit code 2 means the branch does not exist yet; any other failure skips the private history and starts no new branch, so an outage cannot overwrite it. The deploy is not affected. The private repository is checked out just before Aggregate.
- **Push:** `scripts/push_private_history.sh private-history` runs on scheduled runs and on manual runs with `push_data` on and `ids` empty. It does not need `PUBLISH_ENABLED`, because the store is private. A partial `ids=` run never pushes it. The step has `continue-on-error`, so a failed private push shows as a warning and does not block the deploy. It logs only a count of changed files, never a line.
- **Never public:** the directory is not an artifact and is never printed. `aggregate.py --private-history DIR` refuses a `DIR` inside or around `--data` or `--site`. The guard fails the run if a public `history.jsonl` has a `pub` key. In demo mode, every public line must also be an object with exactly the public keys (`d`, `v`, `g`, `s`, `t`, `m`, `src`, `st`), `st: ok` and a grade at or above `demo_min_grade`, with or without the private store; with it, the line must also match a private line with `pub: true`, `st: ok` and the same `d`, `g` and `s`.
- **Re-entry:** when a server is published and its public `history.jsonl` is missing (it dropped out and came back), `aggregate.py` rebuilds that file from the private one, keeping only the lines with `pub: true` and `st: ok`, in the public format without `pub`. So the public page shows only the days it was listed, and none of the days it was out. The first run with no private file for a server imports its existing public `history.jsonl`; a day is marked `pub: true` only if it qualifies (demo mode: ok and at or above `demo_min_grade`), otherwise `pub: false`. A non-qualifying line left in a public file still stops the run at the guard.
- **Removal:** a server removed from `servers.yaml`, or opted out, has its private file deleted by the next run.
- **Embargo records:** the same checkout holds `embargo/<id>.json` for a server whose private security findings are under embargo (see [Private security findings](#private-security-findings)). `push_private_history.sh` commits `embargo/` with `history/`.
- **Inspect:** `git clone -b leaderboard-history git@github.com:mcpgrader/mcpgrader-dev.git /tmp/lb-history`, then for example `jq -c 'select(.pub|not)' history/<id>.jsonl` for the days a server was not shown. Do not copy it into the repository, an issue or an artifact.

### Private security findings

Some findings say where a listed server could be attacked. The tool list they come from is public and anyone can grade it again, so the aim is not secrecy: it is that the leaderboard does not publish a ranked list of servers with that detail. `PRIVATE_RULES` in `scripts/private_findings.py` is the one list of these rules: today SEC006 (an unconstrained shell, code or SQL-like string parameter, named with its tool and parameter), SEC010 (plain HTTP to a remote host) and SEC011 (a secret-looking parameter mirrored into an HTTP header). SEC001 to SEC005, SEC009 and CLI201 to CLI203 (tool poisoning, hidden instructions, Unicode tricks) protect the people who use a server, and SEC007 is hygiene, so they stay public. A rule is added to the list by a reviewed pull request that also names it in `POLICY.md`, `docs/site/methodology.md` and `docs/site/notice-process.md` (`tests/test_private_findings.py` checks this).

**Redaction.** After the stored snapshots are regraded, `aggregate.py` rewrites each `report.json` so that a private finding keeps only `id`, `severity` and `category` (and `deduction`, a number, when it has one); `tool`, `fix`, `specUrl` and `jsonPointer` are null, every other field is dropped, and `message` is "Security finding shared privately with the maintainers". Items of `caps`, `whyNotA` and `whyNotAParts` that name a private rule, quote a private finding or name its tool as a whole word are dropped. In `report.md` the table rows of these findings keep only the severity, the rule id and that message, and other lines that name them are dropped; if a message would still be there, the file is deleted. This happens before `mcpgrader site` runs, which reads only `report.json`, so the server pages and the social cards (counts only) never see the detail. The grade, the score and the rank are computed before redaction and are not changed: the count by severity, which ranks ties, is kept. `snapshot.json` stays as it is: it is the server's own public tool list.

**Guard.** After the site is built, the run fails, with a message that names no id, if a stored `report.json` holds a private finding that is not redacted, or if the message of one is in any file of `data/` other than `snapshot.json`, or in any site file other than images and fonts. Messages are compared after HTML tags, entities and Markdown escapes are removed.

**Embargo.** A server is under embargo when today's grade has more findings of some private rule than the last published report of it (read from the `data` checkout before anything changes, so none for a server that was not published). While under embargo:

- A server that was published keeps its last published state exactly: snapshot, report, `state.json` (so the last checked date stays), history and rank. Nothing is added to its public history. A server that was not published is not published.
- Today's private history line has `pub: false`.
- With the private store, `embargo/<id>.json` holds `state: embargo`, `since` (the first day it was seen), `until` (`since` plus 90 days), `last_seen`, the version, grade and score, the counts published and found, and the full private findings. This is the queue for the private notice: a maintainer of the leaderboard reads it and contacts the server's maintainers through their security or contact channel (see `docs/site/notice-process.md`).

It ends when a check no longer finds more (the server is published as usual), or on the 90th day after `since`, when the server is published with its current grade and the findings redacted. A failed probe changes nothing.

What is already public is remembered. The record keeps `released_counts`, the counts per private rule that have been public: those of every report a deployed run publishes (`--deploying`), and those whose window ended. A record with no open window is `{"state": "released", "released": <date or null>, "released_counts": {...}}`, with no findings. The baseline is the larger of the stored report and `released_counts`, rule by rule, so findings that were public are never held again: not when the server drops out of the published set (rank churn in demo mode deletes its directory) and comes back, and not when it was outside the set on the day its window ended. More findings than that open a new window, whose record carries `released_counts`. A check that finds fewer lowers them, so a finding that was fixed and comes back is new again; at zero the record is deleted. A run that is not published remembers nothing. Without the private store nothing is remembered, as below.

The window starts the first day a check finds the gain, whether or not the server is in the published set that day. A server outside the top N with a private finding is held all the same, so its window may be over by the time it first ranks, and it is then published at once.

When a rule change, or the regrade of a server kept in grace or under embargo, finds more private findings in a stored snapshot (including the state kept today for a server that went under embargo on today's probe), there is no earlier state to keep (the regrade is of that state), so the server is not published and is recorded as under embargo.

Why this mechanism: the `data` branch is public and is replaced by one orphan commit on every push, so it cannot hold an embargo, and any field in `state.json` would itself say that a server has one. The last published report is already there and its redacted findings still carry rule ids, so it is the baseline at no cost. Only the start of the window must be private, and the private history repository is already the private store with a token and a push step. Keeping the previous files is the same as the grace period, so no new public state is needed. Rejected: a separate embargo branch or repository (another token and push), and comparing tool or parameter names (they would have to be stored, and the counts are all the public can see anyway).

Limits, accepted:

- Without the private store (`LEADERBOARD_HISTORY_TOKEN` not set) the window cannot start, so an embargo lasts until a check clears it, and nothing is recorded. The run already warns that the private history was skipped.
- Without the private store, the baseline is only the stored report, so a server that leaves the published set and comes back with a private finding that was published before is treated as new.
- A failed push of the private history (the step is `continue-on-error`) loses that day's record changes, so a window that starts that day starts again on the next run that can push.
- A server under embargo shows an older "last checked" date, which can look stale.
- There is no automatic alert: the maintainer checks `embargo/` in the private repository (`ls embargo/` in the checkout under "Inspect" above).

### Add a server

1. Open a pull request that adds a row to `servers.yaml`. Fields are in [schema.md](schema.md).
2. Validate it locally:

   ```bash
   .venv/bin/python scripts/validate.py
   ```

3. CI runs `validate`, `workflow-lint` and `dry-run`. The `dry-run` job grades the three canaries and up to 5 entries the pull request adds or changes. It writes no data and publishes nothing.
4. Explain any `network: true` or `install_scripts: true` in the pull request. They are reviewed case by case.
5. After merge, the server is graded on the next daily run. For an earlier first grade, run `gh workflow run daily.yml -f ids=<id>`.

### Remove a server

1. Open a pull request that sets `enabled: false` and `opted_out: true` on the row. This is the usual route, because CI then rejects anyone who re-adds the same id, package or URL. Deleting the row also removes the server, but nothing stops it being added again.
2. After merge, the next daily run prunes its directory on the `data` branch and its page on the site.
3. To remove it from the site now, run the daily workflow by hand with publish on (see the takedown below). Leave `ids` empty so the whole site is rebuilt.

### Hide a server now

1. Open a pull request that adds the id to `demo_exclude`, or sets `opted_out: true` (with `enabled: false`) on its row. Merge it.
2. Run the daily workflow by hand with `push_data` and `publish` on, and `ids` empty:

   ```bash
   gh workflow run daily.yml -f push_data=true -f publish=true
   ```

   `PUBLISH_ENABLED` must be `true`. Approve the `github-pages` deployment.
3. Check that the page returns 404 and that `data/servers/<id>/` is gone. Do this within 24 hours of the request.
4. Reply to the requester within 3 business days. If the steps above cannot run, use the [takedown](#takedown-within-24-hours).

### Takedown within 24 hours

Use this when a maintainer asks for removal, or when something must come down at once.

1. Acknowledge the request. We aim to respond within 3 business days, and a takedown is faster.
2. Merge the pull request from [Remove a server](#remove-a-server). If checks hold it up and the request is urgent, merge with the maintainer's bypass.
3. Rebuild and deploy:

   ```bash
   gh workflow run daily.yml -f publish=true -f push_data=true
   ```

   `publish` also needs the repository variable `PUBLISH_ENABLED` to be `true`. Approve the deployment in the `github-pages` environment.
4. Check that `https://mcpgrader.github.io/leaderboard/servers/<id>.html` returns 404, and that `data/servers/<id>/` is gone from the `data` branch.
5. Last resort, if the deploy cannot run: set `PUBLISH_ENABLED` to false, then unpublish Pages (Settings, Pages, Unpublish site, or `gh api -X DELETE repos/mcpgrader/leaderboard/pages`). The whole site is down until Pages is enabled again and a run deploys.
6. Tell the requester when it is done. Copies elsewhere (caches, search engines, social cards) are not under our control.

### Pause publishing

- Set the repository variable `PUBLISH_ENABLED` to `false` (Settings, Secrets and variables, Actions, Variables). This stops both the Pages deploy and the push to the `data` branch, for scheduled and manual runs. Grading still runs.
- This does not take the live site down. To do that, unpublish Pages as in step 5 of the takedown.
- To stop grading too, disable `daily.yml` on the Actions page.
- To resume, set `PUBLISH_ENABLED` back to `true`.

## Rate and etiquette

- One probe series per server per day, plus re-grades a maintainer asks for.
- User-Agent for HTTP: the batch entry's `user_agent` (mcpgrader 0.3.0 and later). It goes on the rmcp requests, the raw POSTs and the `OPTIONS` baseline, is not a secret, and does not make a 401 read as rejected credentials.
- stdio servers make no HTTP request on mcpgrader's behalf; package downloads use npm's and uv's own User-Agents.
- OAuth remotes are not probed: they answer 401 and would only add noise to their logs.

## Site

Per server the site should show: grade, "last checked `<date>`, version `<x>`", last changed, the source (probed, graded without credentials, submitted by maintainer), a history table or sparkline, the reproduce command, and links to the methodology and `POLICY.md`.

What `mcpgrader site` does today: index table (rank, grade, scores, tools, tokens, era, migration), server pages (caps, scores, migration, token cost, findings, tools, target, versions), a "Not graded" table with error or note, a methodology section with rule versions, the dispute link, HTML escaping and cleaning, and removal of pages for servers that left the batch.

Follow-up work in the mcpgrader repository (needed before phase 4, except where noted):

1. `site`: render optional per-row fields from `index.json`: display name, `lastChecked`, `lastChanged`, `detectedVersion`, `source` and provenance text, `reproduce`.
2. `site`: render an optional `history` array as a table and an inline SVG sparkline (no script).
3. `site`: a distinct "Requires credentials" section, separate from failures and skips.
4. `site`: `--policy-url` and a configurable issue template name.
5. Probe: default User-Agent and `--user-agent`, not counted as credentials in auth messages. (Done in 0.3.0.)
6. `check --snapshot` and `batch --regrade`: a size cap when loading a snapshot (defence in depth; the aggregate job already enforces one).
7. `batch --regrade`: keep note-only rows from the old index (nice to have; the aggregate re-adds them).
8. Report: a top-level `toolsHash` (nice to have; the aggregate computes it from `tools[].hash`).

## Branch protection and CI

`main` ruleset: pull request required, required checks `validate`, `workflow-lint` and `dry-run`, no force push or deletion, squash merges. Required approvals: 1 if there is a second reviewer, otherwise 0 with checks still required. CODEOWNERS on `.github/`, `scripts/` and `mcpgrader.version`.

`data` ruleset: no deletion, no force push.

Actions settings: default `GITHUB_TOKEN` read-only, Actions may not create or approve PRs, approval required for workflows from all outside collaborators.

`ci.yml` jobs (these names are the required checks):

- `validate`: JSON Schema over `servers.yaml`, then `scripts/validate.py`: unique ids matching `[a-z0-9-]+`, exactly one launch key, `https` for remotes, `opted_out` implies `enabled: false`, no re-added opted-out entry, no state fields, `network` and `install_scripts` changes flagged in the summary for review. Also `validate-submission` when `submissions/` changes.
- `workflow-lint`: actionlint and zizmor over `.github/workflows`, plus the no-cache rule.
- `dry-run`: the reusable `grade-one.yml` on three fixed canaries (`ref-time`, PyPI; `ref-memory`, npm; `deepwiki`, remote) and on up to 5 entries the PR adds or changes. No data writes, no publish, and no artifacts: the canaries are real servers.

## Rollout

### Phase 1: bootstrap

Commit `servers.yaml` (state fields removed, new fields added), schema, scripts, `ci.yml`, issue forms, `POLICY.md`, this document and `mcpgrader.version`. The maintainer sets the rulesets and Actions settings. Done when a PR shows all three required checks and cannot merge without them.

### Phase 2: dry run (manual dispatch, no publish)

Add `daily.yml` and `grade-one.yml` with `workflow_dispatch` only and no `deploy` job. The aggregate job builds the site and data but uploads neither, and does not push to `data`. Run it a few times; classify `api-key` servers into `anonymous` or `snapshot` by PR; set `network` and `install_scripts` exceptions; tune timeouts. Logs and artifacts of a public repository are visible to anyone, so the job summary shows counts only, not grades. Done when two consecutive runs finish under 45 minutes with no unexplained failures.

### Phase 3: maintainer outreach

Ship the mcpgrader follow-ups 1 to 5, bump the pin. Send previews (above), wait 14 days, handle opt-outs and disputes. Done when every contacted maintainer has had 14 days.

### Phase 4: publish and schedule (approval gate)

With explicit approval: enable Pages with source "GitHub Actions", add required reviewers to `github-pages`, set `PUBLISH_ENABLED`, and merge the PR that adds the `schedule:` trigger and the `deploy` job. The first scheduled run is watched and its deploy approved by hand.

### Phase 5 (optional): vendor keys (approval gate)

Option (a) for specific vendors, one environment and one secret per vendor, each approved separately.

## Risks

- **Grade flapping from PERF.** Runner timing varies, so a server near a threshold may change letter daily. History makes it visible; a follow-up could use the median of the last 3 runs.
- **Anonymous tool lists differ from signed-in ones.** Labelled on the site; maintainers can submit a snapshot.
- **Public dry-run logs.** Server ids and pass or fail are visible before outreach.
- **Shared concurrency** with mcpgrader's CI on the same organization.
- **Schedule auto-disable** after 60 days without repository activity.
- **Forged data after a container escape.** Bounded to one day of wrong data, no credential loss.
- **Submitted snapshots cannot be verified.** Labelled, expiring, overridden by any later probe.

## Open questions for the maintainer

1. **Duplicate vendor rows** (remote plus local for GitHub, Notion, Sentry, Supabase, HubSpot, monday.com, PayPal; four Cloudflare servers). Recommendation: keep separate rows, because they are different software and grade differently, grouped by a `vendor` key.
2. **The 26 OAuth servers before any snapshot exists.** Recommendation: list them in the unranked "Requires credentials" table from the first publish, with neutral wording and the submit link. The alternative is to hide them until a snapshot arrives.
3. **Cron time.** Decided: `0 6 * * *` (06:00 UTC), enabled only in phase 4.
4. **Phase 2 visibility.** Accept public logs with counts only, or run phase 2 in a private mirror (about 200 private-repo minutes per run).
5. **Approvals on `main`** when there is one maintainer.
6. **Submission expiry** of 90 days, and the minimum mcpgrader version accepted for submissions.
7. **Ranking of "graded without credentials" rows** in the main table, or in their own table.
