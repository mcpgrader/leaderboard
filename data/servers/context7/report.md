<!-- mcpgrader-report -->
## mcpgrader: grade A (91/100)

Context7 4.9.20 · protocol 2026-07-28

| Category | Score | Findings |
|---|---|---|
| Spec | 100 | no findings |
| Quality | 83 | 2 findings: 2 warn |
| Security | 100 | no findings |
| Performance | 84 | no findings |

Migration readiness for 2026-07-28: 8/8. Migration findings count under Spec for a server that claims 2026-07-28, so they affect the grade.

tools/list = 1300 tokens (o200k), 1299 (cl100k), about 1429 (Claude, approximate), 5895 bytes

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | QUAL004 | resolve-library-id | Description is 1864 characters long | Shorten the description to the essentials. Long descriptions cost tokens on every request |
| warn | QUAL004 | query-docs | Description is 1055 characters long | Shorten the description to the essentials. Long descriptions cost tokens on every request |

<details>
<summary>All 2 findings (2 quality)</summary>

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | QUAL004 | resolve-library-id | Description is 1864 characters long | Shorten the description to the essentials. Long descriptions cost tokens on every request |
| warn | QUAL004 | query-docs | Description is 1055 characters long | Shorten the description to the essentials. Long descriptions cost tokens on every request |

</details>

<sub>mcpgrader 0.4.14 · rubric v3 · security rules v6 · migration rules v4 · performance rules v5</sub>
