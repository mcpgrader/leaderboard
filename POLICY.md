# Policy

This is how the mcpgrader leaderboard treats the servers it lists. The pages below are published on the site and are the full text. This file is the short version.

The leaderboard is a demo. It shows only servers that grade A on the latest daily run, the top 10 by score. Servers that need a login, and submitted snapshots, are not shown. No grade below A is published.

| Topic | Page |
|---|---|
| What is graded, the rubric, how to reproduce a grade | [Methodology](https://mcpgrader.github.io/leaderboard/methodology.html) |
| What a grade is and is not | [Disclaimer](https://mcpgrader.github.io/leaderboard/disclaimer.html) |
| Disputes, re-grades, claiming a server, removal | [Maintainers and corrections](https://mcpgrader.github.io/leaderboard/maintainers.html) |
| Private notice before any grade below A | [Notice process](https://mcpgrader.github.io/leaderboard/notice-process.html) |
| What is stored and for how long | [Data and privacy](https://mcpgrader.github.io/leaderboard/privacy.html) |
| Reporting a vulnerability | [SECURITY.md](SECURITY.md) |

The source of these pages is in [docs/site](docs/site).

## In short

- **Offline and read-only.** Servers are graded once a day, from what they publish. Tools are never called. Only public endpoints that need no login and open-source packages pinned by version are graded.
- **Reproducible.** Each server page prints the exact command and the pinned mcpgrader version (see `mcpgrader.version`).
- **Neutral wording.** Heuristic findings are "suspicious patterns". A grade is an automated assessment, not an audit, certification or endorsement.
- **Replies.** We aim to respond to disputes, re-grade requests and removal requests within 3 business days. Removal is faster: the server is hidden within 24 hours.
- **Removal.** A removal request from a maintainer is honoured. The server is hidden within 24 hours and stays hidden while the request is reviewed. The entry stays in `servers.yaml` as `enabled: false, opted_out: true`, so it is not added again.
- **Private notice.** No grade below A is published during the demo. When a later full ranking starts, any grade below A gets 14 days of private notice to the maintainers before it is published.
- **Security.** Security-relevant findings go to the maintainers privately first. No exploit detail is ever published.
- **Data.** The `data` branch keeps only the latest state, with one history line per day for each published server. No personal data is collected.

## Licence

The data and the code in this repository are available under the same terms as mcpgrader: MIT or Apache-2.0, at your option (see `LICENSE-MIT` and `LICENSE-APACHE`).
