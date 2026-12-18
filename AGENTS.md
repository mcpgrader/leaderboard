# AGENTS.md

Guidance for AI coding agents and human contributors working on the **mcpgrader leaderboard**: a daily run that grades public MCP servers with a pinned mcpgrader release and publishes a static site to https://mcpgrader.github.io/leaderboard/. [README.md](README.md) says what is here, [CONTRIBUTING.md](CONTRIBUTING.md) how to change it, [docs/ops.md](docs/ops.md) how the run works, and [docs/testing.md](docs/testing.md) how to test.

## Rules that matter

- **The site and the grades come from the pinned mcpgrader, not the latest one.** `mcpgrader.version` holds a release tag and the sha256 of the extracted linux x86_64 `mcpgrader` binary. Nothing updates it automatically. A change merged or released in [mcpgrader/mcpgrader](https://github.com/mcpgrader/mcpgrader), including any change to `mcpgrader site` output, is not live here until a "Pin mcpgrader X.Y.Z: ..." PR is merged and the next daily run has deployed. Follow [Bump the mcpgrader pin](CONTRIBUTING.md#bump-the-mcpgrader-pin), and check a page the release added on the live site before saying a change is live.
- **Everything goes through a pull request.** `main` is protected. State from the daily run is written to the `data` branch, never to `main`.
- **Publish only what the policy allows.** [POLICY.md](POLICY.md) and the guard in `scripts/aggregate.py` decide which servers and findings may appear on the site. Never weaken the guard or publish a grade or finding it keeps private.
- **Workflows:** pin every action by commit SHA, do not use the Actions cache, and pass inputs through `env:`, never with `${{ }}` inside a `run:` script.
- **Tests:** `.venv/bin/python -m unittest discover -s tests` and `.venv/bin/python scripts/validate.py` (setup in [docs/testing.md](docs/testing.md)).
- **Naming:** roadmap milestones are called "phases" in PRs, commits and docs.
