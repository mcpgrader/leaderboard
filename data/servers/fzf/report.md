<!-- mcpgrader-report -->
## mcpgrader cli: fzf 0.75.0 (c7bf2b‍8e) grade A (97/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 100 |
| Security | 100 |
| Performance | 86 |

Root help 2850 tokens, help tree 2850 tokens (o200k). Commands probed: 1; subcommands listed in help: 0.

### Findings

#### CLI105 (Quality, info)
- `fzf`: The help layout was not recognised with confidence, so description checks were softened to info

#### CLI301 (Performance, info)
- `fzf`: Root help is 2,850 tokens (o200k), which an agent pays every time it reads it

Fix: Keep root help short: list commands with one-line descriptions and move detail into per-command help.

#### CLI302 (Performance, info)
- `fzf`: Help tree: 2,850 tokens (o200k) across 1 commands probed. Most expensive: fzf (2,850)

#### CLI401 (Agent, info)
- `fzf`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI403 (Agent, info)
- `fzf`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| fzf | 2850 | 100 | low confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
