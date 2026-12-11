<!-- mcpgrader-report -->
## mcpgrader cli: k9s \\x1b\[36m \_\_\_\_ \_\_ \_\_\_\_\_\_\_\_ \\x1b\[0m grade A (98/100)

| Category | Score |
|---|---|
| Conventions | 94 |
| Quality | 100 |
| Security | 100 |
| Performance | 100 |

Root help 576 tokens, help tree 651 tokens (o200k). Commands probed: 3; subcommands listed in help: 2.

### Findings

#### CLI006 (Conventions, warn)
- `k9s`: ANSI escape sequences in the output of k9s although NO\_COLOR=1 and there is no terminal

Fix: Colour only when stdout is a terminal, and never when NO\_COLOR is set.

#### CLI009 (Conventions, info)
- `k9s`: An unknown flag exits 1, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI302 (Performance, info)
- `k9s`: Help tree: 651 tokens (o200k) across 3 commands probed. Most expensive: k9s (576), version (45), info (30)

#### CLI401 (Agent, info)
- `k9s`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI403 (Agent, info)
- `k9s`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| k9s | 576 | 100 | high confidence |
| version | 45 | 100 | high confidence |
| info | 30 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
