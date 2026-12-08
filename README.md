# mcpgrader leaderboard

A leaderboard of popular [MCP](https://modelcontextprotocol.io) servers, graded A to F by [mcpgrader](https://github.com/mcpgrader/mcpgrader). It covers about 100 vendor-maintained and widely used servers. Each is graded offline from what it publishes: its tool list and the other list calls. Tools are never called.

**Live demo: [mcpgrader.github.io/leaderboard](https://mcpgrader.github.io/leaderboard/).** It shows only a selection of servers that grade A on the latest daily run (06:00 UTC), not a full ranking. No grade below A is published. A full ranking is a later phase, and before it any grade below A gets a 14-day private notice to its maintainers. See [Methodology](https://mcpgrader.github.io/leaderboard/methodology.html) and [Maintainers and corrections](https://mcpgrader.github.io/leaderboard/maintainers.html).

## How grades are computed

The method, the rubric and every rule are in the mcpgrader documentation: [docs/grading.md](https://github.com/mcpgrader/mcpgrader/blob/main/docs/grading.md) and [docs/checks.md](https://github.com/mcpgrader/mcpgrader/blob/main/docs/checks.md). Each server page will print the exact command and the pinned version, so any grade can be reproduced.

## Policy

[POLICY.md](POLICY.md) is the short version:

- The leaderboard is a demo. It shows only servers that grade A on the latest run, the top 10 by score. No grade below A is published. When a later full ranking starts, any grade below A gets 14 days of private notice first.
- Findings are reproducible, and security findings say "suspicious", never "malicious".
- We aim to respond to disputes, re-grades and removal requests within 3 business days.
- A removal request from a maintainer is honoured, and kept as `opted_out` so the server is not added again.
- Tools are never called, and each server is probed at most once a day.
- Servers that need a login are not shown.

## Ask for something

Open an issue from the [templates](https://github.com/mcpgrader/leaderboard/issues/new/choose):

- **Request a re-grade**: you released a fix and want a new grade.
- **Dispute a finding or grade**: a finding or grade is wrong. Give the rule id if there is one, and why.
- **Add a server**: a pull request against `servers.yaml` is preferred.
- **Request removal of a server**: for maintainers, with proof of maintainership.

## What is in this repository

| Path | What |
|---|---|
| `servers.yaml` | The source list, one row per vendor product. Fields are in [docs/schema.md](docs/schema.md) |
| `SOURCES.md` | How the list was built |
| `docs/ops.md` | The design of the daily run, the data branch and the site |
| `scripts/` | The validator and the helpers the workflows use. All run locally |
| `.github/workflows/ci.yml` | `validate`, `workflow-lint` and `dry-run`, the required checks |
| `.github/workflows/daily.yml` | The grading run, daily at 06:00 UTC. A scheduled run pushes data and deploys only while the `PUBLISH_ENABLED` variable is `true` |

State (latest snapshot, report, history of each server) is written to a separate `data` branch by the run, never to `main`.

## Run it locally

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
.venv/bin/python scripts/validate.py
.venv/bin/python scripts/plan.py --ids ref-memory --out plan.json
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the rest.

## TODO: mcpgrader features this repository waits for

- (Done in mcpgrader 0.3.0: a 64 MiB snapshot size cap. `aggregate.py` keeps its own, smaller cap.)
- `batch --regrade` keeping note-only rows, and a top-level `toolsHash` in the report (`aggregate.py` covers both).

## Licence

Data and code are available under the same terms as mcpgrader: MIT or Apache-2.0, at your option. See [LICENSE-MIT](LICENSE-MIT) and [LICENSE-APACHE](LICENSE-APACHE).
