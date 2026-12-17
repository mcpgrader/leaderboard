# Maintainers and corrections

This page is for the people who maintain a server on the leaderboard. We aim to respond to every request within 3 business days. A removal request is acted on sooner: the server is hidden within 24 hours.

## Dispute a finding or a grade

Use [Dispute a finding or grade](https://github.com/mcpgrader/leaderboard/issues/new?template=false-positive.yml). Give the server, the rule id if there is one, and why you think it is wrong. A link to the source helps.

Every grade can be reproduced with the command on the server page. A confirmed false positive is fixed in mcpgrader with a regression case, and the server is graded again.

## Ask for a re-grade

Servers are graded once a day. If you released a fix and do not want to wait, use [Request a re-grade](https://github.com/mcpgrader/leaderboard/issues/new?template=regrade.yml).

## Claim maintainership

Use [I maintain this server](https://github.com/mcpgrader/leaderboard/issues/new?template=maintainer.yml). Say how you are connected to the server and how you want to be reached about findings. Opening the issue from a GitHub account that is listed as a maintainer is enough. Maintainers are contacted first about re-grades, disputes and notices. See [Notice process](notice-process.html).

## Ask for removal

Use [Remove a server](https://github.com/mcpgrader/leaderboard/issues/new?template=remove-server.yml). We ask for proof that you maintain it.

- A removal request from a maintainer is honoured.
- The server is hidden from the site within 24 hours of the request, and stays hidden while the request is reviewed.
- The entry stays in `servers.yaml` as opted out, so it is not added again.
- You can ask for the stored data of the server to be deleted too.

## Servers that need a login

During the demo, servers that need a login are not shown, and submitted snapshots are on hold. The [snapshot form](https://github.com/mcpgrader/leaderboard/issues/new?template=snapshot.yml) stays open, but we do not promise that a snapshot will be graded or shown now.

## Add a server

Open a pull request that edits `servers.yaml`. The fields are in [docs/schema.md](https://github.com/mcpgrader/leaderboard/blob/main/docs/schema.md). Or use [Add my server](https://github.com/mcpgrader/leaderboard/issues/new?template=add-server.yml). Only public endpoints that need no login and open-source packages pinned by version can be graded.

## Security findings

If a finding looks security-relevant, we contact the maintainers privately first. No exploit detail is ever published. For SEC006, SEC010 and SEC011 the site shows only the rule id, the severity and the count, and a new one is held back for up to 90 days: see [Notice process](notice-process.html).

- To report a vulnerability in a server, use that server's own security channel.
- To report a vulnerability in the leaderboard itself, use [private vulnerability reporting](https://github.com/mcpgrader/leaderboard/security/advisories/new). See [SECURITY.md](https://github.com/mcpgrader/leaderboard/blob/main/SECURITY.md).
- Do not put exploit detail in a public issue.

See also [Disclaimer](disclaimer.html) and [Methodology](methodology.html).
