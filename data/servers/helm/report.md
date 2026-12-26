<!-- mcpgrader-report -->
## mcpgrader cli: helm version.BuildInfo{Version:"v4.3.3", GitCommit:"cd79a8‍946f4c14b5c153fe988f14d0b2fe32f11c", GitTreeSt… grade A (99/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 94 |

Root help 1668 tokens, help tree 38155 tokens (o200k). Commands probed: 46; subcommands listed in help: 53.

### Findings

#### CLI009 (Conventions, info)
- `helm`: An unknown flag exits 1, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI301 (Performance, info)
- `helm`: Root help is 1,668 tokens (o200k), which an agent pays every time it reads it

Fix: Keep root help short: list commands with one-line descriptions and move detail into per-command help.

#### CLI302 (Performance, info)
- `helm`: Help tree: 38,155 tokens (o200k) across 46 commands probed. Most expensive: install (2,716), upgrade (2,403), template (1,891), helm (1,668), list (1,130)

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| install | 2716 | 100 | high confidence |
| upgrade | 2403 | 100 | high confidence |
| template | 1891 | 100 | high confidence |
| helm | 1668 | 100 | high confidence |
| list | 1130 | 100 | high confidence |
| pull | 1019 | 100 | high confidence |
| history | 997 | 100 | high confidence |
| package | 951 | 100 | high confidence |
| rollback | 942 | 100 | high confidence |
| dependency | 922 | 100 | high confidence |
| search repo | 831 | 100 | high confidence |
| show values | 830 | 100 | high confidence |
| lint | 818 | 100 | high confidence |
| search hub | 818 | 100 | high confidence |
| show all | 817 | 100 | high confidence |
| show crds | 817 | 100 | high confidence |
| show readme | 815 | 100 | high confidence |
| show chart | 814 | 100 | high confidence |
| uninstall | 810 | 100 | high confidence |
| version | 759 | 100 | high confidence |

### Skipped commands

- `dependency update`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `plugin install`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `plugin uninstall`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `plugin update`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `registry login`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `registry logout`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `repo remove`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `repo update`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
