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

## Try a grade locally

```bash
python3 scripts/plan.py --ids ref-memory --out plan.json
jq -c '.entries[0]' plan.json > entry.json
python3 scripts/grade_one.py --entry entry.json --out out/grade-ref-memory \
  --mcpgrader "$(command -v mcpgrader)" --isolation none
```

`--isolation none` runs without Docker. The default runs the install and the probe in containers, as the workflows do.
