<!-- mcpgrader-report -->
## mcpgrader cli: ruff 0.17.7 grade A (100/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 437 tokens, help tree 5821 tokens (o200k). Commands probed: 11; subcommands listed in help: 10.

### Findings

#### CLI302 (Performance, info)
- `ruff`: Help tree: 5,821 tokens (o200k) across 11 commands probed. Most expensive: check (1,435), format (1,086), analyze graph (625), ruff (437), server (345)

#### CLI403 (Agent, info)
- `ruff`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| check | 1435 | 100 | high confidence |
| format | 1086 | 100 | high confidence |
| analyze graph | 625 | 100 | high confidence |
| ruff | 437 | 100 | high confidence |
| server | 345 | 100 | high confidence |
| rule | 339 | 100 | high confidence |
| config | 328 | 100 | high confidence |
| analyze | 319 | 100 | high confidence |
| linter | 313 | 100 | high confidence |
| version | 305 | 100 | high confidence |
| clean | 289 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
