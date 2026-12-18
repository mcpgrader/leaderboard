# Contributing

Everything in this repository goes through a pull request. `main` is protected and needs the `validate`, `workflow-lint` and `dry-run` checks.

## Change the server list

Edit `servers.yaml` (fields in [docs/schema.md](docs/schema.md)) and run the validator:

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
.venv/bin/python scripts/validate.py
```

- One row per vendor product. A local package of a vendor that has an official remote server goes under `variants:`.
- Never put a token, key or password in this file. Keep `auth_env` to variable names.
- `network: true` and `install_scripts: true` are reviewed case by case: say why in the pull request.
- Opting a server out is a pull request that sets `enabled: false` and `opted_out: true`, never a deletion.

## Change a script or a workflow

- Python 3 standard library plus PyYAML. Scripts never import anything from a grading result.
- Pin every action by commit SHA. Do not use the Actions cache. Pass inputs through `env:`, never with `${{ }}` inside a `run:` script.
- `.github/workflows/daily.yml` has no schedule on purpose. Enabling it, GitHub Pages, secrets and repository settings are decisions for the maintainer (see [docs/ops.md](docs/ops.md)).

## Bump the mcpgrader pin

The site and the grades come from the mcpgrader release pinned in `mcpgrader.version`. Nothing updates it automatically, so a new mcpgrader release, even one that changes the site, is not live here until the pin is bumped.

1. Branch from the latest `main`.
2. Download the linux x86_64 tarball and check it against the release's own `.sha256`:

   ```bash
   gh release download vX.Y.Z -R mcpgrader/mcpgrader -p 'mcpgrader-x86_64-unknown-linux-gnu.tar.gz*'
   shasum -a 256 -c mcpgrader-x86_64-unknown-linux-gnu.tar.gz.sha256
   ```

3. Extract it and take the sha256 of the `mcpgrader` binary inside, not of the tarball. That is what `scripts/install-mcpgrader.sh` compares:

   ```bash
   tar -xzf mcpgrader-x86_64-unknown-linux-gnu.tar.gz
   shasum -a 256 mcpgrader-x86_64-unknown-linux-gnu/mcpgrader
   ```

4. Set `tag=vX.Y.Z` and `binary_sha256_linux_x86_64=<that hash>` in `mcpgrader.version`. Title the PR "Pin mcpgrader X.Y.Z: <what changes>" and say what the release changes on the site or in grading. Review the grade diff its CI puts in the job summary before merging.
5. The next daily run (06:00 UTC) deploys the site with the new version; start `daily.yml` by hand to deploy sooner. Check a page the release added on https://mcpgrader.github.io/leaderboard/ before calling it live.

## Try a grade locally

```bash
python3 scripts/plan.py --ids ref-memory --out plan.json
jq -c '.entries[0]' plan.json > entry.json
python3 scripts/grade_one.py --entry entry.json --out out/grade-ref-memory \
  --mcpgrader "$(command -v mcpgrader)" --isolation none
```

`--isolation none` runs without Docker. The default runs the install and the probe in containers, as the workflows do.
