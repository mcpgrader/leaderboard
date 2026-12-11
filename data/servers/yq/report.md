<!-- mcpgrader-report -->
## mcpgrader cli: yq (htt‍ps:\//github.com/mikefarah/yq/) version v4.54.3 grade A (100/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 1494 tokens, help tree 4432 tokens (o200k). Commands probed: 3; subcommands listed in help: 2.

### Findings

#### CLI009 (Conventions, info)
- `yq`: An unknown flag exits 1, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI302 (Performance, info)
- `yq`: Help tree: 4,432 tokens (o200k) across 3 commands probed. Most expensive: yq (1,494), eval-all (1,491), eval (1,447)

#### CLI403 (Agent, info)
- `yq`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| yq | 1494 | 100 | high confidence |
| eval-all | 1491 | 100 | high confidence |
| eval | 1447 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
