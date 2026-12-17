# Notice process

The leaderboard is a demo and shows only servers that grade A. During the demo, no grade below A is published, so no notice is sent for one. The 14-day notice below applies when grades below A are published, which is the later full-ranking phase. The 90-day hold for security findings applies now, in the demo too.

## Security findings: 90 days

Three rules point at a place where a listed server could be attacked:

| Rule | What it finds |
|---|---|
| SEC006 | A string parameter that looks like a shell command, code, a script or SQL, with no `enum` or `pattern` |
| SEC010 | Plain HTTP to a remote host |
| SEC011 | A parameter that looks like a secret, copied into an HTTP header by `x-mcp-header` |

For these, nothing public names the tool or the parameter. The site, the social cards and the `data` branch show only the rule id, the severity and how many there are, as "Security finding shared privately with the maintainers". The grade and the score are not changed.

When a daily check finds one of them that a server did not have when it was last published (or finds more of them):

- The server keeps its last published result: the same grade, page and data as before. A server that was not published is not shown at all.
- The maintainers are told privately, through the vendor's security or contact channel, with the tool, the parameter and the fix.
- This lasts 90 days from the day the finding was first seen, or until a later check no longer finds it, whichever comes first.
- After 90 days the server is shown with its current grade, and the finding is shown like the others: rule id, severity and count only.

The tool list a finding comes from is public, and anyone can run mcpgrader on it. The leaderboard just does not publish a ranked list of where to look.

## The rule

When the full ranking starts, no grade below A is published until the maintainers have had 14 days of private notice. The 14 days start when the notice is sent. Nothing about the grade is public in that time.

## Who is contacted, in order

1. The route the maintainer chose in the [maintainer form](https://github.com/mcpgrader/leaderboard/issues/new?template=maintainer.yml).
2. For security-relevant findings, the vendor's security or contact channel. This comes before any public route.
3. A GitHub issue in the server's own repository, only for grades of A to D. Never for an F.

We do not open a public issue for an F or for a security-relevant finding.

## What the notice contains

- The grade and the score.
- The version and the date it was graded.
- The findings that cost the most points, with rule ids.
- The exact command to reproduce the grade.
- The 14-day date, and links to this page and to [Maintainers and corrections](maintainers.html).

A notice names the finding and how to fix it. It never contains exploit detail.

## What you can do

- Dispute a finding or ask for a re-grade. Both are on [Maintainers and corrections](maintainers.html).
- Release a fix. A new grade replaces the old one before anything is published.
- Opt out. A maintainer can ask for the server to be removed, and then no grade is published. See [Maintainers and corrections](maintainers.html).

## Templates

The outreach templates are kept privately.

See also [Methodology](methodology.html) and [Disclaimer](disclaimer.html).
