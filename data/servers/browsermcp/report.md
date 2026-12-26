<!-- mcpgrader-report -->
## mcpgrader: grade A (96/100)

Browser MCP 2.5.0 · protocol 2025-11-25

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 100 | no findings |
| Security | 100 | no findings |
| Performance | 82 | 1 finding: 1 warn |
| Migration | n/a | 2 findings: 2 info |

Migration readiness for 2026-07-28: 2/4. Migration readiness is tracked separately and does not affect the grade.

tools/list = 333 tokens (o200k), 322 (cl100k), about 354 (Claude, approximate), 1168 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF002 |  | tools/list took 556 ms; if the list is built per request, consider caching it | If the tool list is built on every request, build it once and reuse it. |

<details>
<summary>All 3 findings (1 performance, 2 migration)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF002 |  | tools/list took 556 ms; if the list is built per request, consider caching it | If the tool list is built on every request, build it once and reuse it. |
| info | MIG001 |  | No working \`server/discover\` (method not found or not answered) | Implement `server/discover`, which 2026-07-28 requires of every server |
| info | MIG002 |  | Server needs the \`initialize\` handshake, which 2026-07-28 removes | Answer requests statelessly: read the protocol version and client capabilities from each request's `_meta` |

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
