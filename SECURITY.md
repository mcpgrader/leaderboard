# Security policy

## A vulnerability in the leaderboard

This covers the code, workflows and data in this repository, and the site built from it.

Report it with [private vulnerability reporting](https://github.com/mcpgrader/leaderboard/security/advisories/new). On the repository page, open **Security**, then **Report a vulnerability**. Please do not open a public issue or pull request for it.

Include what you found, how to reproduce it and what it could affect. We aim to respond within 3 business days.

## A security-relevant finding about a graded server

The leaderboard grades what a server publishes. A finding is a suspicious pattern, not proof of a flaw. See the [disclaimer](https://mcpgrader.github.io/leaderboard/disclaimer.html).

- Security-relevant findings go to the server's maintainers privately first, through the vendor's security or contact channel. See the [notice process](https://mcpgrader.github.io/leaderboard/notice-process.html).
- No exploit detail is ever published, on the site, in an issue or in this repository. For SEC006, SEC010 and SEC011 the site and the `data` branch show only the rule id, the severity and the count; a new one is held back for up to 90 days while the maintainers are told. See [POLICY.md](POLICY.md).
- If you found a real vulnerability in a server, report it to that server's maintainers through their own security channel. A public issue here is not the place.
- If you think a finding is wrong, use the [dispute form](https://github.com/mcpgrader/leaderboard/issues/new?template=false-positive.yml).

## Supported versions

Only the current `main` branch and the current site are supported.
