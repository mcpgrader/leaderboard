<!-- mcpgrader-report -->
## mcpgrader cli: eza eza - A modern, maintained replacement for ls grade A (100/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 1265 tokens, help tree 1265 tokens (o200k). Commands probed: 1; subcommands listed in help: 0.

### Findings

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
