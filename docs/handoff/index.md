# Claude Code Handoff

Recorded 2026-12-22. Implementation baseline: `a0e9cd5` ([PR #2](https://github.com/kmch4n/KyoShift/pull/2)). This is a factual handoff, not a replacement for [AGENTS.md](../../AGENTS.md) or authorization to deploy, submit applications, or send personal information.

## Start with the minimum context

1. Read root `AGENTS.md`, then [project state](state.md).
2. Check `git status`, branch state, and recent commits; this snapshot can become outdated.
3. Read only the spec and agent procedure needed for the chosen task. Use [operational notes](operations.md) when setup, source refresh, GitHub, or session recovery requires them.

Do not ingest the complete data JSON, raw workbook, original conversation, or every document to start a task. [README](../../README.md) is the Japanese user/developer entry point; [development](../agents/development.md) and [review/merge](../agents/review-and-merge.md) are the working procedures.

## User decisions that must survive the tool change

- Claude Code is now the selected development tool, including documentation work. Use its subscription, not paid model APIs, extra credits, or cross-provider failover.
- Work in substantial verified batches using reasonable recommendations; avoid repeated approval requests for routine choices and long tooling/spec-framework comparisons. Questions and design discussions remain read-only unless implementation is authorized.
- API first, then Web UI. A reusable multi-source foundation is intentional; do not narrow it to a single screen or treat MCP as the product. Mobile/MCP and possible repository separation are later options.
- Luggage handling is a priority. A validated toilet dataset is the first available non-transit integration, not a replacement for that priority.
- Keep root files and always-loaded instructions minimal. Use concise English technical documents, Japanese README/user communication, and English GitHub artifacts. Preserve the single `AGENTS.md` entry point.

Detailed contracts and evidence are linked from the state document. Update those canonical documents when work changes; do not build a second competing specification in this handoff folder.
