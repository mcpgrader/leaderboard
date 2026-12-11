<!-- mcpgrader-report -->
## mcpgrader cli: kind version 0.33.0 grade A (98/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 92 |
| Security | 100 |
| Performance | 100 |

Root help 191 tokens, help tree 2489 tokens (o200k). Commands probed: 19; subcommands listed in help: 18.

### Findings

#### CLI009 (Conventions, info)
- `kind`: An unknown flag exits 1, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI101 (Quality, warn)
- `load`: 1 of 2 listed commands have no description: image-archive

Fix: Give every command a one-line description in the help list.

#### CLI302 (Performance, info)
- `kind`: Help tree: 2,489 tokens (o200k) across 19 commands probed. Most expensive: build node-image (331), create cluster (205), kind (191), delete cluster (174), delete clusters (171)

#### CLI401 (Agent, info)
- `kind`: No JSON output option found in the probed help (\`--json\`, \`--format json\`, \`--output json\`)

Fix: Offer \`--json\` (or \`--format json\`) so agents can read results without scraping text.

#### CLI402 (Agent, info)
- `delete`: Destructive-sounding command whose help shows no \`--dry-run\`, \`--yes\`, \`--force\` or \`--confirm\`

Fix: Offer \`--dry-run\` to preview and \`--yes\` or \`--force\` to skip prompts, so agents can use it safely.

#### CLI403 (Agent, info)
- `kind`: No machine-readable description of the command tree (a \`schema\`, \`describe\`, \`spec\` or \`manifest\` command, or \`--help-json\`)

Fix: Offer a command that prints the command tree as JSON, so agents need not parse help text.

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| build node-image | 331 | 100 | high confidence |
| create cluster | 205 | 100 | high confidence |
| kind | 191 | 100 | high confidence |
| delete cluster | 174 | 100 | high confidence |
| delete clusters | 171 | 100 | high confidence |
| get | 123 | 100 | high confidence |
| export | 119 | 100 | high confidence |
| export kubeconfig | 118 | 100 | high confidence |
| load | 117 | 75 | high confidence |
| get nodes | 114 | 100 | high confidence |
| load docker-image | 109 | 100 | high confidence |
| load image-archive | 109 | 100 | high confidence |
| delete | 103 | 100 | high confidence |
| create | 99 | 100 | high confidence |
| build | 97 | 100 | high confidence |
| get kubeconfig | 92 | 100 | high confidence |
| export logs | 91 | 100 | high confidence |
| get clusters | 64 | 100 | high confidence |
| version | 62 | 100 | high confidence |

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
