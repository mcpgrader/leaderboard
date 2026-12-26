<!-- mcpgrader-report -->
## mcpgrader: grade A (95/100)

memory-server 2.2.4 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 100 | no findings |
| Security | 100 | no findings |
| Performance | 78 | 1 finding: 1 info |

Migration readiness for 2026-07-28: 8/8. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 3489 tokens (o200k), 3332 (cl100k), about 3665 (Claude, approximate), 15730 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | PERF004 |  | tool list costs 3489 tokens (o200k\_base); top: search\_nodes (579), read\_graph (540), open\_nodes (519), create\_relations (437), create\_entities (374) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |

<details>
<summary>All 1 finding (1 performance)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | PERF004 |  | tool list costs 3489 tokens (o200k\_base); top: search\_nodes (579), read\_graph (540), open\_nodes (519), create\_relations (437), create\_entities (374) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
