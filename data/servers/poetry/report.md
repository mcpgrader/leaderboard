<!-- mcpgrader-report -->
## mcpgrader cli: Poetry (version 2.5.3) grade A (100/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 329 tokens, help tree 330 tokens (o200k). Commands probed: 1; subcommands listed in help: 0.

### Findings

#### CLI009 (Conventions, info)
- `poetry`: An unknown flag exits 1, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI302 (Performance, info)
- `poetry`: Help tree: 330 tokens (o200k) across 1 commands probed. Most expensive: poetry (329)

#### CLI401 (Agent, info)
- `poetry`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI403 (Agent, info)
- `poetry`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| poetry | 329 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
