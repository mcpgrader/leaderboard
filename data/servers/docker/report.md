<!-- mcpgrader-report -->
## mcpgrader cli: Docker version 29.10.1, build c48360‍f grade A (97/100)

| Category | Score |
|---|---|
| Conventions | 100 |
| Quality | 90 |
| Security | 100 |
| Performance | 100 |

Root help 934 tokens, help tree 8533 tokens (o200k). Commands probed: 50; subcommands listed in help: 178.

### Findings

#### CLI009 (Conventions, info)
- `docker`: An unknown flag exits 125, not 2

Fix: Exit with 2 for a usage error such as an unknown flag.

#### CLI101 (Quality, warn)
- `manifest`: 1 of 6 listed commands have no description: docker

Fix: Give every command a one-line description in the help list.

#### CLI102 (Quality, warn)
- `docker`: 1 of 56 listed commands have a one-word or very short description: images
- `image`: 1 of 12 listed commands have a one-word or very short description: ls
- `stack`: 1 of 6 listed commands have a one-word or very short description: ls

Fix: Describe what each command does in a short sentence.

#### CLI105 (Quality, info)
- `diff`: The help layout was not recognised with confidence, so description checks were softened to info
- `pause`: The help layout was not recognised with confidence, so description checks were softened to info
- `port`: The help layout was not recognised with confidence, so description checks were softened to info
- `rename`: The help layout was not recognised with confidence, so description checks were softened to info
- `tag`: The help layout was not recognised with confidence, so description checks were softened to info
- `top`: The help layout was not recognised with confidence, so description checks were softened to info
- `unpause`: The help layout was not recognised with confidence, so description checks were softened to info
- `wait`: The help layout was not recognised with confidence, so description checks were softened to info

#### CLI302 (Performance, info)
- `docker`: Help tree: 8,533 tokens (o200k) across 50 commands probed. Most expensive: create (1,845), docker (934), builder build (526), build (525), container (318)

### Commands (most expensive first)

| Command | Tokens | Quality | Parsed |
|---|---|---|---|
| create | 1845 | 100 | high confidence |
| docker | 934 | 85 | high confidence |
| builder build | 526 | 100 | high confidence |
| build | 525 | 100 | high confidence |
| container | 318 | 100 | high confidence |
| ps | 241 | 100 | high confidence |
| manifest | 226 | 75 | high confidence |
| images | 218 | 100 | high confidence |
| history | 208 | 100 | high confidence |
| logs | 179 | 100 | high confidence |
| stats | 179 | 100 | high confidence |
| image | 167 | 85 | high confidence |
| cp | 161 | 100 | high confidence |
| events | 130 | 100 | high confidence |
| plugin | 127 | 100 | high confidence |
| inspect | 123 | 100 | high confidence |
| context | 120 | 100 | high confidence |
| service | 117 | 100 | high confidence |
| node | 116 | 100 | high confidence |
| load | 113 | 100 | high confidence |

### Skipped commands

- `run`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `exec`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `push`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `login`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `logout`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `kill`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `restart`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `rm`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `start`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `stop`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `update`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `builder prune`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `checkpoint rm`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container exec`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container kill`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container prune`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container restart`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container rm`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container run`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- `container start`: risky name, and the parent lists no \`help\` command, so it is only read through \`help &lt;name&gt;\`
- and 29 more

_CLI grading is experimental. It only runs help, version and unknown-flag invocations. See https://github.com/mcpgrader/mcpgrader/blob/main/docs/cli-grading.md_
