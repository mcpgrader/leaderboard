<!-- mcpgrader-report -->
## mcpgrader: grade A (92/100)

secure-filesystem-server 3.0.0 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 97 | 1 finding: 1 info |
| Security | 100 | no findings |
| Performance | 72 | 2 findings: 1 warn, 1 info |

Migration readiness for 2026-07-28: 8/8. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 5220 tokens (o200k), 5094 (cl100k), about 5603 (Claude, approximate), 23606 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF004 |  | tool list costs 5220 tokens (o200k\_base); top: edit\_file (534), search\_files (425), directory\_tree (409), read\_text\_file (403), read\_media\_file (398) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF005 |  | tool list is 23606 bytes: descriptions 7412 bytes (31%), schemas 12560 bytes (53%) |  |

<details>
<summary>All 3 findings (1 quality, 2 performance)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | PERF004 |  | tool list costs 5220 tokens (o200k\_base); top: edit\_file (534), search\_files (425), directory\_tree (409), read\_text\_file (403), read\_media\_file (398) | Shorten descriptions, drop unused parameters and trim schema boilerplate, or split rarely used tools into a separate server. |
| info | QUAL013 | × 1 tool | 1 tools do not say what they return: read\_file | Say what the tool returns, e.g. the fields or the shape of the result |
| info | PERF005 |  | tool list is 23606 bytes: descriptions 7412 bytes (31%), schemas 12560 bytes (53%) |  |

**Affected tools**

- QUAL013 (1 tool): read\_file

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
