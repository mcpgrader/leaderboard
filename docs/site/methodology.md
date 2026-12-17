# Methodology

This page says what the leaderboard grades, how a grade is computed and how to reproduce one.

## What is graded

- Only public endpoints that need no login, and open-source packages pinned to an exact version.
- The leaderboard reads what a server publishes: its tool list and the other list calls (resources, resource templates, prompts). Tools are never called.
- Packages run in an isolated container with no network. The reviewed exceptions are listed in the repository's [operations notes](https://github.com/mcpgrader/leaderboard/blob/main/docs/ops.md).
- Hosted servers get a handful of protocol requests: `initialize`, `tools/list` five times, the other list calls and up to 5 `OPTIONS` requests. They carry the User-Agent `mcpgrader-leaderboard (+https://github.com/mcpgrader/leaderboard)`. See [Data and privacy](privacy.html).

## Demo mode

The leaderboard is a demo. It shows only servers that grade A on the latest daily run, the top 10 by score. The list is never padded, so it can be shorter than 10.

- Servers that need a login are not shown. Paused servers and servers whose probe failed that day are not shown either.
- A server that drops below A drops out of the list on the next run.
- A server whose check does not complete keeps its last grade, marked with the date of its last check, until that check is more than 3 days old.
- A server whose check finds a new SEC006, SEC010 or SEC011 finding keeps its last published result for up to 90 days (see [Security findings shared privately](#security-findings-shared-privately)).
- The top 10 are picked in rank order (below). Servers tied with the 10th on every signal share its rank, so the list can then be longer than 10.

## Rank order

Servers are ranked by these signals, in order. Each one only matters when all the earlier ones are equal.

1. Higher unrounded score: the weighted category scores before rounding to the whole number shown.
2. Fewer findings by severity: fewer errors, then fewer warnings, then fewer info findings.
3. Lower token cost: fewer tokens (o200k) in the `tools/list` response.

Servers equal on all three share a rank, shown as "=3", and the next rank is 5. Within a shared rank they are listed by name, but the name does not decide the rank. Popularity is never used. When a tie-break decided a server's position, its page says which signal decided it.
- No grade below A is published during the demo. A full ranking is a later phase. When it starts, any grade below A gets a 14-day private notice to its maintainers first. See [Notice process](notice-process.html).

## How often, and which version

- Every server is graded once a day at 06:00 UTC.
- Grades come from the mcpgrader version pinned in [`mcpgrader.version`](https://github.com/mcpgrader/leaderboard/blob/main/mcpgrader.version), and the MCP rubric of that version (v3 from mcpgrader 0.4.5). The rubric used is printed on each server page and in the site footer.
- The date on each page is the date of the run that built it. A grade describes one version of a server at one time.

## The rubric

The overall score is a weighted sum of four categories:

| Category | Weight | What it looks at |
|---|---|---|
| Security | 30% | Suspicious patterns in names and descriptions, plain HTTP, tool definitions that change between calls |
| Quality | 30% | Descriptions, parameter documentation, naming, annotations |
| Performance | 25% | Token cost of `tools/list`, startup and list latency |
| Spec | 15% | Valid tool names and schemas, failed list calls |

```
overall = round(0.30 * Security + 0.30 * Quality + 0.25 * Performance + 0.15 * Spec)
```

A server with no tools has no Quality score. The other weights are scaled to add to 1.

How each category scores:

- **Security** loses 40 points per error, 15 per warning (at most 30 per rule) and 3 per info finding (at most 6 per rule).
- **Quality** is share-based. Each rule costs `1.45 x weight x sqrt(share of tools it affects)`. A problem on every tool costs far more than one on a single tool.
- **Spec** loses 20 per error, 6 per warning and 1 per info finding.
- **Performance** starts from a band on the token count of `tools/list`, then loses points for a high average cost per tool and for slow responses.

Findings about migration readiness for MCP 2026-07-28 count only for a server that claims that version. For all others they are information and never change the grade.

## Grade bands

| Score | Grade |
|---|---|
| 90 and up | A |
| 80 to 89 | B |
| 70 to 79 | C |
| 60 to 69 | D |
| below 60 | F |

## Token bands

Tokens are counted on the compact `tools/list` tools array with the `o200k_base` tokenizer.

| Tokens | Performance start score |
|---|---|
| up to 1,500 | 100 |
| up to 3,000 | 94 |
| up to 5,000 | 86 |
| up to 10,000 | 72 |
| up to 20,000 | 52 |
| over 20,000 | 30 |

An average over 600 tokens per tool takes off 16 points, and over 300 takes off 8.

## Caps

A cap can lower a grade. It never raises one.

| Condition | Highest grade |
|---|---|
| One error-severity finding | B |
| Two or more errors | C |
| Any Security error | D |
| An SEC001 error | F |
| `tools/list` over 20,000 tokens | C |
| `tools/list` failed | F |

## Security findings shared privately

Three rules point at a place where a listed server could be attacked: SEC006 (an unconstrained shell, code or SQL-like parameter), SEC010 (plain HTTP to a remote host) and SEC011 (a secret-looking parameter copied into an HTTP header). Their findings count toward the grade and the score like any other. On the site, the social cards and the `data` branch, each one shows only its rule id and severity, as "Security finding shared privately with the maintainers". The tool, the parameter and the fix go to the maintainers privately.

When a check finds one of them that a server did not have when it was last published, the server keeps its last published result, or is not shown if it was not published, for 90 days or until a later check no longer finds it. See [Notice process](notice-process.html). Running mcpgrader yourself, as below, shows the full findings.

## Measured and heuristic rules

Some rules check a fact, such as a missing description or the token count. Others are heuristics that look for suspicious patterns in text and can be wrong. The heuristic rules are SEC004, SEC005, SEC006, SEC007, QUAL003, QUAL007, QUAL010, QUAL012, QUAL013 and QUAL015.

A grade of F must rest on measured facts. If a grade would be F only because of heuristic findings, it is D instead, and the report says so.

## Command-line tools (experimental)

The leaderboard can also grade command-line tools (CLIs). CLI grading is experimental, and a tool is shown only when it is published.

- **What is run.** Only parser-level invocations: the help forms, a version form, one unknown flag and, for a tool with subcommands, no arguments. Subcommands are read through `help <name>` or `<name> --help`. The tool runs in the same isolated container as a server, with no network, a throwaway home folder and working directory, and no input. It is a pinned version: an npm or PyPI package, a release file whose checksum is checked before it is unpacked, or a pinned container image.
- **Rubric.** CLIs are graded with the experimental CLI rubric (`cli-v0`, `cli-v1` and so on), which is separate from the MCP rubric and may change. Each report shows the rubric version it was graded with. Every daily run regrades all listed CLIs with the same mcpgrader version, so the list never mixes rubric versions.
- **Ranks per kind.** MCP servers and CLIs are ranked separately, never against each other. Each kind has its own top 10 in demo mode, picked with the rank order above.
- **Token tie-break.** For a CLI the third signal is the size of its root help text (`--help` output) in tokens (o200k) instead of the `tools/list` size.

## Reproduce a grade

Each server page shows the exact command. It has this form:

```
npx -y mcpgrader@<version> -- <launch command>
```

`<version>` is the pinned version in [`mcpgrader.version`](https://github.com/mcpgrader/leaderboard/blob/main/mcpgrader.version) and `<launch command>` is how the server starts, with its version pinned. Results can differ slightly in Performance, because timing depends on the machine. For a command-line tool the command is `npx -y mcpgrader@<version> cli -- <tool> [args]`, with the tool installed at the version shown.

## Full rules

- [How grading works](https://github.com/mcpgrader/mcpgrader/blob/main/docs/grading.md)
- [Every check](https://github.com/mcpgrader/mcpgrader/blob/main/docs/checks.md)

See also [Disclaimer](disclaimer.html) and [Maintainers and corrections](maintainers.html).
