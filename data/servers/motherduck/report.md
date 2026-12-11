<!-- mcpgrader-report -->
## mcpgrader: grade A (92/100)

mcp-server-motherduck 1.1.1 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 99 | 1 finding: 1 info (incl. 1 migration) |
| Quality | 90 | 1 finding: 1 info |
| Security | 85 | 1 finding: 1 warn |
| Performance | 100 | no findings |

Migration readiness for 2026-07-28: 8/9. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 655 tokens (o200k), 641 (cl100k), about 705 (Claude, approximate), 2914 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | SEC006 | execute\_query | Unconstrained SQL parameter `sql` accepts any string | Add an `enum` or `pattern` to the parameter, or accept structured arguments instead of free text. |
| info | QUAL013 | × 3 tools | 3 tools do not say what they return: list\_databases, list\_tables, list\_columns | Say what the tool returns, e.g. the fields or the shape of the result |
| info | MIG009 |  | Server advertises \`logging\`, which is deprecated in 2026-07-28 but not removed | Plan to move off protocol logging eventually; write logs to stderr or your own telemetry |

<details>
<summary>All 3 findings (1 spec incl. 1 migration, 1 quality, 1 security)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | SEC006 | execute\_query | Unconstrained SQL parameter `sql` accepts any string | Add an `enum` or `pattern` to the parameter, or accept structured arguments instead of free text. |
| info | QUAL013 | × 3 tools | 3 tools do not say what they return: list\_databases, list\_tables, list\_columns | Say what the tool returns, e.g. the fields or the shape of the result |
| info | MIG009 |  | Server advertises \`logging\`, which is deprecated in 2026-07-28 but not removed | Plan to move off protocol logging eventually; write logs to stderr or your own telemetry |

**Affected tools**

- QUAL013 (3 tools): list\_databases, list\_tables, list\_columns

</details>

<sub>mcpgrader 0.4.8 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
