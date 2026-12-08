# Policy

This is how the mcpgrader leaderboard treats the servers it lists. It applies to the data and to the published site.

## What is graded

- Servers are graded with [mcpgrader](https://github.com/mcpgrader/mcpgrader), which tests, lints and grades MCP servers A to F. The method is described in [docs/grading.md](https://github.com/mcpgrader/mcpgrader/blob/main/docs/grading.md).
- Tools are never called. mcpgrader reads what a server publishes (the tool list and the other list calls) and nothing else.
- Each server is probed at most once a day, plus a re-grade when a maintainer asks for one. HTTP probes send an identifying `User-Agent` header that links to this repository.
- Servers that need a login or a key to list their tools are not run. They appear unranked as "Requires login: submit a snapshot".
- Servers whose grade is below D are not listed. Their maintainers are contacted privately first, and the server appears once it reaches D.

## Findings

- Every grade is reproducible. Each server page prints the exact command and the pinned version it was graded with.
- Security findings are heuristics. They say "suspicious", never "malicious".
- A finding is a statement about the server's published tool list at the time of the run. It is not a statement about the people who maintain the server.

## Disputes

- To dispute a finding, open a "Disagree with a finding" issue with the rule id and why it is wrong.
- We reply within 7 days.
- A confirmed false positive is fixed in mcpgrader, with a regression case, and the server is graded again.
- A report of a real vulnerability in a server does not belong in a public issue. Use the vendor's private security channel.

## Opting out

- The maintainer of a server can ask for it to be removed with a "Remove a server" issue. We ask for proof that you maintain it.
- An opt-out is honoured within 7 days.
- The entry stays in `servers.yaml` as `enabled: false, opted_out: true`, so nobody adds it again. Its data and pages are removed from the next build. The stored history is deleted on request.

## Servers that need a login

- A maintainer can submit a snapshot made with `mcpgrader snapshot`. It is graded with the current rules like any stored snapshot.
- A submitted snapshot is labelled as not independently verified: a snapshot cannot be proven genuine. The page says who submitted it, when it was captured and with which mcpgrader version.
- A submitted snapshot expires after 90 days, and a later probe of the same version overrides it.

## Adding a server

- Anyone can propose a server with a pull request or an "Add a server" issue. Vendor-maintained servers and widely used community servers are in scope.

## Licence

The data and the code in this repository are available under the same terms as mcpgrader: MIT or Apache-2.0, at your option (see `LICENSE-MIT` and `LICENSE-APACHE`).
