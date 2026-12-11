<!-- mcpgrader-report -->
## mcpgrader: grade A (95/100)

secure-filesystem-server 2.4.3 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 96 | 2 findings: 2 info |
| Security | 100 | no findings |
| Performance | 86 | 1 finding: 1 info |

Migration readiness for 2026-07-28: 8/8. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 4343 tokens (o200k), 4229 (cl100k), about 4652 (Claude, approximate), 19651 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | QUAL009 | list\_allowed\_directories | Tool takes no params but its schema allows any | Use {"type": "object", "additionalProperties": false} as inputSchema |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF004 |  | tool list costs 4343 tokens (o200k\_base); top: edit\_file (477), directory\_tree (393), search\_files (380), read\_media\_file (334), read\_text\_file (318) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |

<details>
<summary>All 3 findings (2 quality, 1 performance)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| info | QUAL009 | list\_allowed\_directories | Tool takes no params but its schema allows any | Use {"type": "object", "additionalProperties": false} as inputSchema |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF004 |  | tool list costs 4343 tokens (o200k\_base); top: edit\_file (477), directory\_tree (393), search\_files (380), read\_media\_file (334), read\_text\_file (318) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |

**Affected tools**

- QUAL013 (1 tool): read\_file

</details>

<sub>mcpgrader 0.4.8 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
