# Codex development log

The following excerpts come from the user's actual Codex instructions during this project. They are chronological excerpts, including separate instructions within the same message. The complete conversation supplies the surrounding context.

| Prompt excerpt | Effect on development |
|---|---|
| “First, confirm repository access and inspect the existing files.” | Checked the connected repository and its empty branch inventory before creating anything. |
| “Verify whether you have permission to create files, commit changes, and push to my connected GitHub repository.” | Checked the connected account's permissions separately from performing a write. |
| “Write deterministic tests with mocked API responses.” | Added test-only model fixtures and checked returned structures, citations, review rules and error handling offline. |
| “Do not stop the entire development process merely because an API key is missing.” | Built ingestion, persistence, approvals, the dashboard and the evaluation harness while Claude evaluations were blocked. |
| “Preserve Claude integration as an optional provider because the assignment requires it.” | Retained the Anthropic paths when Gemini became the development default. |

**A correction that changed the work.** The user reported that `python start.py` failed because the GitHub checkout lacked the launcher. The local working copy already contained a launcher and UI, but the remote branch contained only earlier milestones. That report changed the acceptance check to include a fresh checkout from GitHub, one-command startup and the local dashboard. The user also chose preparation of the benchmark without billable generation. Mocked outputs remain confined to tests.

**Applicant evidence.** Preserve the full Codex conversation for the reviewer. Add any personal rejection of a specific AI suggestion in your own words if the evaluator requires it. The launcher correction above records what actually occurred.

