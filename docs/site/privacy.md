# Data and privacy

## What is stored

The leaderboard stores public data about public servers. No personal data is collected.

| Item | What it holds |
|---|---|
| Snapshots | The server's public tool metadata: name, version, tools and their schemas |
| Reports | The grade, score, findings and the reproduce command. For SEC006, SEC010 and SEC011 findings only the rule id, severity and count (see [Notice process](notice-process.html)) |
| History | One line per day for each published server: date, version, grade, score. Only the days the server was listed are public. The public file is deleted when the server leaves the published set |
| State | The last check, the detected version and the pinned package |

## Private history

The full grade history of every graded server is kept privately, for continuity: a server that leaves the list and comes back keeps its record. It is not published. Publicly, only the days a server was listed are shown. The private history is kept while the server is listed in `servers.yaml`. It is deleted when the server is removed from the list or opts out.

The full detail of a security finding held back for up to 90 days (see [Notice process](notice-process.html)) is kept in the same private place, for the notice to the maintainers. When the hold ends the detail is removed. Only the number of findings per rule that have been public is kept, so the same findings are not held back again. That number is deleted when the findings are fixed, and when the server is removed from the list or opts out.

## Where and for how long

- The data lives on the `data` branch of the [leaderboard repository](https://github.com/mcpgrader/leaderboard).
- Each update replaces the branch with one new commit, so git history is discarded. Only the latest state is kept, plus the per-day history lines described above.
- Each run uploads snapshots of every probed server as temporary artifacts. They exist only while the run is going, usually a few minutes, and a cleanup job deletes them when the run ends, including when it fails or is cancelled.
- Job names and script output can include server ids. They never show grades or scores.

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
