<!-- mcpgrader-report -->
## mcpgrader cli: jq-1.8.2 grade A (100/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 652 tokens, help tree 652 tokens (o200k). Commands probed: 1; subcommands listed in help: 0.

### Findings

#### CLI302 (Performance, info)
- `jq`: Help tree: 652 tokens (o200k) across 1 commands probed. Most expensive: jq (652)

#### CLI403 (Agent, info)
- `jq`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| jq | 652 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
