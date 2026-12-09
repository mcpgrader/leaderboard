# Testing

The suite is `unittest` with the standard library and PyYAML. No test uses the network, Docker, npm or pip: registries, Docker and the grader are replaced by fakes. CI runs it as the `Unit tests` step of the `validate` job.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes --only-binary=:all: -r scripts/requirements.txt
.venv/bin/python -m unittest discover -s tests          # about 40 s
.venv/bin/python -m unittest discover -s tests -p 'test_plan.py' -v   # one module
```

Also run the site golden test against a real mcpgrader (0.3.2 or later). Without `MCPGRADER` it is skipped, and says so:

```bash
MCPGRADER=/path/to/mcpgrader .venv/bin/python -m unittest discover -s tests
```

Other checks CI runs and the suite does not: `python3 scripts/validate.py servers.yaml`, `python3 -m py_compile scripts/*.py`, `shellcheck scripts/*.sh` and `actionlint`.

## Coverage

`coverage` is a developer tool and is not in `scripts/requirements.txt`. The scripts are mostly run as subprocesses, so `.coveragerc` turns on `patch = subprocess` (coverage 7.10 or later).

```bash
.venv/bin/pip install coverage
.venv/bin/coverage run -m unittest discover -s tests     # about 2.5 minutes under coverage
.venv/bin/coverage combine -q && .venv/bin/coverage report -m
```

| File | Before (30 tests) | After (298 tests) | Lines still not run |
|---|---|---|---|
| `scripts/aggregate.py` | 84% | 99% | 239, 388, 420, 424 (defensive `continue`s for rows that vanish between steps) |
| `scripts/check_site_links.py` | new | 99% | 147 |
| `scripts/common.py` | 80% | 100% | none |
| `scripts/grade_one.py` | 0% | 98% | 147-148 (a git failure in `prepare_examples`), 217 (`__main__`) |
| `scripts/plan.py` | 55% | 100% | none |
| `scripts/stage.py` | 0% | 97% | 95-96, 109 (an unreadable `.package-lock.json`), 206 (`__main__`) |
| `scripts/validate.py` | 0% | 99% | 167, 339, 344, 431 (a variant name check, two `check_unique` guards, `__main__`) |
| Total | 39% | 99% (1367 statements, 16 missed) | |

`scripts/push_data.sh` is a shell script and is not measured; `tests/test_push_data.py` runs it against a temporary bare remote. The golden test adds no coverage of its own.

## Feature to test

| Feature | Tests |
|---|---|
| `servers.yaml` schema: required and unknown fields, enums, launch and transport, auth and mode rules, opted-out and paused rules, secrets, variants, popularity, duplicate ids and launch targets | `tests/test_validate.py` (`EntrySchemaTest`, `FieldRulesTest`) |
| Top-level settings: `min_public_grade`, `public_set`, `demo_max`, `demo_min_grade`, `grace_days`, `demo_exclude` | `TopLevelSettingsTest` |
| `env` allowlist (`ENV_ALLOWED`) | `EnvAllowlistTest` |
| CLI rows (`kind: cli`): each launch form, release url host and pins, `image` keys, fields a CLI cannot have, `env`, ids unique across kinds, `cli_public`; sample rows in `tests/fixtures/servers_cli.yaml` | `CliRowsTest` |
| `plan.py` plans CLI rows only while `cli_public` is true (`subject: cli`) and pins each install form: npm, PyPI, release (no lookup), image | `SelectionTest`, `CliPlanTest` in `tests/test_plan.py` |
| `aggregate.py` never publishes a CLI row while `cli_public` is false | `CliWithheldTest` in `tests/test_aggregate.py`, `CliPublicTest` in `tests/test_cli_aggregate.py` |
| CLI release install: sha256 checked before extraction (`install` error kind), safe extraction (`..`, absolute path, every symlink and hardlink, chained link escape, devices, zip links), member and size caps (decompression bomb), allowed hosts, per-hop redirect check, download deadline, executable copied to `/pkg/bin` | `ReleaseInstallTest`, `SafeExtractionTest` in `tests/test_cli_grade_one.py` (`urllib` patched) |
| CLI grade command: `cli snapshot`, `--network none`, read-only root, `PATH`, `--env`, image per install form, only `snapshot.json` uploaded; `stage.cli_launch` checks | `CliGradeCommandTest`, `CliLaunchTest` |
| Per-kind demo sets (top N per kind, ties, tokens tie-break, no padding, one kind empty, exclusion), `full` mode, `cli_public` true and false, notice text | `PerKindDemoSetTest`, `CliPublicTest`, `NoticeTest` in `tests/test_cli_aggregate.py` |
| CLI failures: kind mismatch, refused snapshot (`invalid_snapshot`), `install` kind, unresolved; snapshot `command` and `name` replaced from the plan | `FailureTest`, `CliPublicTest` |
| CLI grace, private history `k` and `pub: false`, public history rebuild and first import with `k` | `GraceAndHistoryTest`, `CliPublicTest` |
| Guard: CLI row while `cli_public` is false, wrong row or report kind, history `k` | `GuardTest` in `tests/test_cli_aggregate.py` |
| `--base`: opt-out cannot be undone, `network`, `install_scripts` and `env` diffs in stdout and the job summary | `BaseComparisonTest` |
| The repository's own `servers.yaml` is valid | `RepositoryFileTest` |
| `plan.py` selection: `--ids`, paused, opted-out, requires-login, docker, `demo_exclude` in demo only, `--changed-from`, `--max-changed` | `tests/test_plan.py` (`SelectionTest`, `ChangedFromTest`), `tests/test_demo_set.py` |
| `plan.py` version pinning, unresolved entries, registry response limits (registry mocked) | `PinningTest`, `FetchJsonTest` |
| `stage.py` TOML for npm, PyPI and remote, `user_agent` for remotes, integrity, version, `bin` and path-escape checks | `tests/test_stage.py` |
| `grade_one.py` sandbox: `--network none` unless `network: true`, read-only root, only the documented mounts, no capabilities, install scripts off | `tests/test_grade_one.py` (`SandboxArgvTest`, argv captured with `subprocess.run` patched) |
| `grade_one.py` error kinds: install failure, grading failure, timeouts, missing docker, bad package, bad entry | `ErrorKindsTest` |
| `grade_one.py` uploads only `snapshot.json`, `error.txt` and the reduced `index.json`; no grade or score is printed; symlinks are not followed | `UploadedFilesTest` |
| `aggregate.py` min public grade in full mode, and the demo set (top N, A only, exclusion, no padding, ties, drop-out on a grade fall) | `tests/test_min_public_grade.py`, `tests/test_demo_set.py`, `tests/test_aggregate.py` (`DemoRulesTest`, `FullModeTest`) |
| `aggregate.py` demo grace period: stays for `grace_days` failed days then drops, recovery, regrade and low grade drop at once, unresolved counts, never-published gets none, `grace_days: 0`, history untouched, the guard | `tests/test_grace.py` |
| `aggregate.py` paused and requires-login rows in full and demo | `FullModeTest`, `DemoRulesTest` |
| `aggregate.py` failures: 7-day keep, failing since, bad artifacts, symlinks | `FailureHandlingTest` |
| `aggregate.py` `history.jsonl` append and same-day replacement, `last_checked`, `last_changed`, snapshot rewrite rules | `HistoryAndStateTest` |
| `aggregate.py` arguments passed to `mcpgrader site` (`--notice`, `--page`, `--site-url`, `--policy-url`, ...) | `SiteArgumentsTest` |
| `aggregate.py` `--site` refusal | `SiteRefusalTest`, `tests/test_min_public_grade.py` |
| `aggregate.py` allowlist guard: every failure path, and no id in its message | `GuardTest` |
| A real site from a real mcpgrader: policy pages, links resolve, no hidden id anywhere, notice in demo, the stale "last checked" marker for a server in grace | `tests/test_site_golden.py` (needs `MCPGRADER`) |
| `check_site_links.py` | `tests/test_check_site_links.py`; also run on the dry-run site in `ci.yml` |
| `aggregate.py --private-history`: non-public days recorded (below A, out of set, failed, grace), public history rebuilt from public ok days on re-entry, grace day kept out of the public file, same-day replacement, first import (only qualifying lines marked public), `--deploying` (nothing public without it), unreadable lines kept, removal from `servers.yaml`, output scan for private-only dates and grades, guard (foreign line, changed grade, `pub` key, with and without the private store), refusal inside `--data` or `--site`, no private-only data in the site or data | `tests/test_private_history.py` |
| `push_private_history.sh`: normal commits kept, unchanged skips, refuses without `HISTORY_TOKEN`, prints no content | `PushPrivateHistoryTest` |
| Private history workflow: steps need the token, no artifact includes `private-history`, `ci.yml` never uses the secret, no push on partial runs, the `private-history` environment, late checkout, masked credential, exit code 2 only means a missing branch, `DEPLOYING` expression | `PrivateHistoryWorkflow` in `tests/test_workflow_artifacts.py` |
| `push_data.sh`: one parentless commit holding only `data/`, unchanged tree skips, first push, token handling | `tests/test_push_data.py` |
| Workflows: artifacts deleted by `cleanup`, publish gates, schedule, pinned actions, link check wired in | `tests/test_workflow_artifacts.py` |

## Known gaps

- Docker is never started. The sandbox tests check the command line that would be run, not what Docker does with it.
- Real registries are not contacted. The npm and PyPI response shapes are what the fakes return.
- `scripts/install-mcpgrader.sh` has no test (it downloads). CI runs shellcheck only.
- The golden test is skipped unless `MCPGRADER` is set, and `ci.yml` does not set it. The binary the dry-run job installs is used for the link check, not for the golden test.
- The CLI parts are tested only against the stub mcpgrader, which emulates the 0.4.1 contract (`cli snapshot`, `batch --regrade` of CLI snapshots, `invalid_snapshot`). The real `cli snapshot` command, its `--env` option and its snapshot and report field names (`command`, `name`, `commands[]`) are untested until 0.4.1 ships.
- The stub mcpgrader used by most `aggregate.py` tests reports only a grade, a score, tools and a version. Rules that depend on real report fields (rubric and rule versions, `regrade` history lines) are covered only by the golden test and not asserted there.
- `push_data.sh` is tested against a local remote, which ignores the `http.extraheader` credential, so the GitHub token exchange itself is untested. The script uses `base64 -w0` (GNU); the test puts a shim for it on `PATH` so it also runs on macOS.
- The link checker looks at `href` and `src` only: not `srcset`, CSS `url()`, `<meta>` image URLs or `<base>`. It does not fetch external links.
- Timeouts are simulated with `subprocess.TimeoutExpired`; no test waits for a real one.
- Concurrent runs (the `concurrency` group in `daily.yml`) and a real `git push` race are not tested.
- `actionlint` and `zizmor` run in CI only. The tests read the workflow YAML; they do not run the workflows.

## Bugs the tests found

Each has a regression test and a minimal fix.

- `common.is_public_grade("")` returned true: an empty string is `in "ABCDF"`, and `"".index` is 0, so an empty grade counted as an A. `None` and non-strings were also true. The docstring says unreadable grades are not public. Fixed in `scripts/common.py`.
- `plan.py` crashed for every server when one registry response was not a JSON object (or had wrong nested types), instead of listing that one server under `unresolved`. Fixed in `fetch_json` and the `except` in `main`.
- `validate.py` ended in a traceback instead of a problem list when a variant was not a mapping or had no `launch`, and `--base` crashed on a row without `launch`. Fixed in `targets()`.
- `push_data.sh` (moved out of `daily.yml`): `set -u` does not stop a pipeline inside `$(...)`, so a missing `GITHUB_TOKEN` was silently an empty token. The script now stops before the push. The token handling is otherwise unchanged.
