<!-- mcpgrader-report -->
## mcpgrader: grade A (92/100)

secure-filesystem-server 2.6.0 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 96 | 2 findings: 2 info |
| Security | 100 | no findings |
| Performance | 72 | 2 findings: 1 warn, 1 info |

Migration readiness for 2026-07-28: 8/8. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 5046 tokens (o200k), 4920 (cl100k), about 5412 (Claude, approximate), 22758 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF004 |  | tool list costs 5046 tokens (o200k\_base); top: edit\_file (507), read\_text\_file (398), directory\_tree (393), read\_media\_file (382), search\_files (380) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |
| info | QUAL009 | list\_allowed\_directories | Tool takes no params but its schema allows any | Use {"type": "object", "additionalProperties": false} as inputSchema |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF005 |  | tool list is 22758 bytes: descriptions 7311 bytes (32%), schemas 11813 bytes (51%) |  |

<details>
<summary>All 4 findings (2 quality, 2 performance)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF004 |  | tool list costs 5046 tokens (o200k\_base); top: edit\_file (507), read\_text\_file (398), directory\_tree (393), read\_media\_file (382), search\_files (380) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |
| info | QUAL009 | list\_allowed\_directories | Tool takes no params but its schema allows any | Use {"type": "object", "additionalProperties": false} as inputSchema |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF005 |  | tool list is 22758 bytes: descriptions 7311 bytes (32%), schemas 11813 bytes (51%) |  |

**Affected tools**

- QUAL013 (1 tool): read\_file

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
