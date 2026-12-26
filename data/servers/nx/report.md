<!-- mcpgrader-report -->
## mcpgrader: grade A (92/100)

Nx MCP 0.0.1 · protocol 2025-11-25

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 74 | 1 finding: 1 info |
| Security | 100 | no findings |
| Performance | 100 | no findings |
| Migration | n/a | 3 findings: 3 info |

Migration readiness for 2026-07-28: 2/5. Migration readiness is tracked separately and does not affect the grade.

tools/list = 148 tokens (o200k), 147 (cl100k), about 162 (Claude, approximate), 676 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | QUAL011 | nx\_docs | Tool is missing title | Add a `title` and `annotations` (readOnlyHint, destructiveHint, idempotentHint, openWorldHint) |

<details>
<summary>All 4 findings (1 quality, 3 migration)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | QUAL011 | nx\_docs | Tool is missing title | Add a `title` and `annotations` (readOnlyHint, destructiveHint, idempotentHint, openWorldHint) |
| info | MIG001 |  | No working \`server/discover\` (method not found or not answered) | Implement `server/discover`, which 2026-07-28 requires of every server |
| info | MIG002 |  | Server needs the \`initialize\` handshake, which 2026-07-28 removes | Answer requests statelessly: read the protocol version and client capabilities from each request's `_meta` |
| info | MIG009 |  | Server advertises \`logging\`, which is deprecated in 2026-07-28 but not removed | Plan to move off protocol logging eventually; write logs to stderr or your own telemetry |

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
