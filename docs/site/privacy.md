# Data and privacy

## What is stored

The leaderboard stores public data about public servers. No personal data is collected.

| Item | What it holds |
|---|---|
| Snapshots | The server's public tool metadata: name, version, tools and their schemas |
| Reports | The grade, score, findings and the reproduce command |
| History | One line per day for each server: date, version, grade, score |
| State | The last check, the detected version and the pinned package |

## Where and for how long

- The data lives on the `data` branch of the [leaderboard repository](https://github.com/mcpgrader/leaderboard).
- The branch keeps only the latest state, as a single squashed commit. No history of past grades is kept beyond what the site shows.
- Run artifacts are deleted at the end of every run.
- Logs show counts only. They name no server and show no grade.

## What is probed

- Only public endpoints that need no login, and open-source packages pinned by version.
- Packages run in an isolated container with no network. Tools are never called.
- Hosted servers get a handful of protocol requests once a day, at 06:00 UTC. They send the User-Agent `mcpgrader-leaderboard (+https://github.com/mcpgrader/leaderboard)`. You can use it to find and filter these requests in your logs.
- No credentials, cookies or tokens are used or stored.

## GitHub

GitHub hosts the repository and the site. Its own logging and privacy terms apply to anyone who visits.

## Removal

A maintainer can ask for a server to be removed and for its stored data to be deleted. See [Maintainers and corrections](maintainers.html).

See also [Methodology](methodology.html).
