<!-- mcpgrader-report -->
## mcpgrader cli: eza grade A (98/100)

| Category | Score |
|---|---|
| Conventions | 94 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 1265 tokens, help tree 1265 tokens (o200k). Commands probed: 1; subcommands listed in help: 0.

### Findings

#### CLI003 (Conventions, warn)
- `eza`: No version form prints a version on stdout and exits 0. Tried \`--version\` (exit 0).

Fix: Support \`--version\` and print the version to stdout, e.g. \`name 1.2.3\` or \`name build 4521\`.

#### CLI302 (Performance, info)
- `eza`: Help tree: 1,265 tokens (o200k) across 1 commands probed. Most expensive: eza (1,265)

#### CLI401 (Agent, info)
- `eza`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI403 (Agent, info)
- `eza`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| eza | 1265 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
