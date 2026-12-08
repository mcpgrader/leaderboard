# Notice process

The leaderboard is a demo and shows only servers that grade A. During the demo, no grade below A is published, so no notice is sent for one. The notice below applies when grades below A are published, which is the later full-ranking phase.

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

A notice never contains exploit detail.

## What you can do

- Dispute a finding or ask for a re-grade. Both are on [Maintainers and corrections](maintainers.html).
- Release a fix. A new grade replaces the old one before anything is published.
- Opt out. A maintainer can ask for the server to be removed, and then no grade is published. See [Maintainers and corrections](maintainers.html).

## Templates

The outreach templates are kept privately.

See also [Methodology](methodology.html) and [Disclaimer](disclaimer.html).
