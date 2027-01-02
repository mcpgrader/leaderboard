<!-- mcpgrader-report -->
## mcpgrader cli: starship 1.28.0 grade A (97/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 89 |
| Security | 100 |
| Performance | 100 |

Root help 205 tokens, help tree 2109 tokens (o200k). Commands probed: 13; subcommands listed in help: 12.

### Findings

#### CLI103 (Quality, warn)
- `init`: 1 of 2 listed options have no description: --print-full-init
- `statusline`: 1 of 11 listed options have no description: --profile &lt;PROFILE&gt;

Fix: Describe every option and flag in the help list.

#### CLI302 (Performance, info)
- `starship`: Help tree: 2,109 tokens (o200k) across 13 commands probed. Most expensive: prompt (325), statusline (303), module (299), timings (267), explain (266)

#### CLI401 (Agent, info)
- `starship`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI403 (Agent, info)
- `starship`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| prompt | 325 | 100 | high confidence |
| statusline | 303 | 80 | high confidence |
| module | 299 | 100 | high confidence |
| timings | 267 | 100 | high confidence |
| explain | 266 | 100 | high confidence |
| starship | 205 | 100 | high confidence |
| preset | 158 | 100 | high confidence |
| toggle | 66 | 100 | high confidence |
| print-config | 62 | 100 | high confidence |
| config | 53 | 100 | high confidence |
| init | 49 | 80 | high confidence |
| bug-report | 33 | 100 | high confidence |
| session | 23 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
