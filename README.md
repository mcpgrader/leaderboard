# mcpgrader leaderboard

A leaderboard of popular [MCP](https://modelcontextprotocol.io) servers, graded A to F by [mcpgrader](https://github.com/mcpgrader/mcpgrader). It covers about 100 vendor-maintained and widely used servers. Each is graded offline from what it publishes: its tool list and the other list calls. Tools are never called.

**Status: not published yet.** There is no site and no scheduled run. The repository holds the source list, the policy and the workflows that will build the site, and a maintainer starts every run by hand. Servers have not been told about their grades, and nothing is public until they have had time to respond.

## How grades are computed

The method, the rubric and every rule are in the mcpgrader documentation: [docs/grading.md](https://github.com/mcpgrader/mcpgrader/blob/main/docs/grading.md) and [docs/checks.md](https://github.com/mcpgrader/mcpgrader/blob/main/docs/checks.md). Each server page will print the exact command and the pinned version, so any grade can be reproduced.

## Policy

[POLICY.md](POLICY.md) is the short version:

- Findings are reproducible, and security findings say "suspicious", never "malicious".
- Disputes get a reply within 7 days.
- An opt-out is honoured within 7 days and kept as `opted_out` so the server is not added again.
- Tools are never called, and each server is probed at most once a day.
- Servers that need a login are listed unranked, as "Requires login: submit a snapshot". Their maintainers can submit a snapshot, which is labelled as not independently verified.

## Ask for something

Open an issue from the [templates](https://github.com/mcpgrader/leaderboard/issues/new/choose):

- **Request a re-grade**: you released a fix and want a new grade.
- **Disagree with a finding**: a finding is wrong. Give the rule id and why.
- **Add a server**: a pull request against `servers.yaml` is preferred.
- **Remove a server (opt out)**: for maintainers, with proof of maintainership.

## What is in this repository

| Path | What |
|---|---|
| `servers.yaml` | The source list, one row per vendor product. Fields are in [docs/schema.md](docs/schema.md) |
| `SOURCES.md` | How the list was built |
| `docs/ops.md` | The design of the daily run, the data branch and the site |
| `scripts/` | The validator and the helpers the workflows use. All run locally |
| `.github/workflows/ci.yml` | `validate`, `workflow-lint` and `dry-run`, the required checks |
| `.github/workflows/daily.yml` | The grading run. Manual only for now: the schedule is commented out until it is approved |

State (latest snapshot, report, history of each server) is written to a separate `data` branch by the run, never to `main`.

## Run it locally

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
.venv/bin/python scripts/validate.py
.venv/bin/python scripts/plan.py --ids ref-memory --out plan.json
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the rest.

## TODO: mcpgrader features this repository waits for

- A default `mcpgrader/<version>` User-Agent and a `--user-agent` flag that is not treated as a credential. Until then the batch file sets a `User-Agent` header for remotes (`scripts/stage.py`).
- `mcpgrader site`: per-row fields (display name, category, official, `mode` (set only on requires-login rows), last checked, last changed, detected version, source, reproduce command), a history table with a sparkline, a separate "Requires credentials" section, `--policy-url`, and a configurable issue template name. `scripts/aggregate.py` already writes these fields into the index rows. The site ignores them for now, so requires-login servers show in the "Not graded" table.
- A size cap when `check --snapshot` and `batch --regrade` load a snapshot. `aggregate.py` enforces one meanwhile.
- `batch --regrade` keeping note-only rows, and a top-level `toolsHash` in the report (`aggregate.py` covers both).

## Licence

Data and code are available under the same terms as mcpgrader: MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT) and [LICENSE-APACHE](LICENSE-APACHE).
