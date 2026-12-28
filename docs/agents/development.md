# Development Procedure

Read before specification work, implementation, tests, environment setup, or task recovery. Root [AGENTS.md](../../AGENTS.md) contains the always-applicable rules.

## Specifications and context

- Use small specs under `docs/specs/` as needed. Define a goal, scope/non-goals, observable acceptance criteria, and relevant failure cases before implementation. A brief task description is enough for a mechanical fix.
- Separate accepted requirements from proposals and unresolved questions. Update the affected spec when authorized behavior changes; do not silently expand scope or rewrite acceptance criteria to fit an implementation.
- Start implementation sessions with the relevant task, spec, and files. Avoid loading unrelated specs, archives, or entire conversation histories.
- Keep durable decisions in the relevant spec. Introduce a spec framework only when needed; do not delay implementation to compare frameworks exhaustively.

## Implementation and verification

- Keep patches small and follow established conventions. Use Python with `uv` as the initial environment direction; add reproducible dependencies and one verification command shared by local development and CI.
- Keep verified setup/test commands and implementation status in the README. Never claim unavailable commands or checks pass.
- Build deterministic unit and contract tests with fixed fixtures and synthetic feeds. Keep live-data integration checks separate and explicitly invoked; normal CI must not require production secrets or live services.
- Verify relevant acceptance criteria, failure cases, lint, formatting, and types as appropriate. Do not add tests that merely mirror implementation or trivial documentation changes.
- Judge completion using recorded results for the current changes. Intentional behavior changes must update both the spec and tests. Agent hooks may invoke verification but are not the sole completion gate.
- Bound automated retries and repair loops. On repeated failure, preserve changes and evidence, record the blocker, and stop rather than retry indefinitely.

## Recovery

- Save transient state and logs under ignored `.run/` at task boundaries: task/spec reference, branch and commit, unfinished changes, validation results, blocker, and next action. Never include secrets.
- Task records are `.run/tasks/<task>.md`. The first `Branch: <name>` and `Status: active|waiting|blocked` lines, written exactly so, tell the Stop hook whether the current branch may stop unverified.
- The hook skips Markdown-only changes, but Ruff also formats Python blocks in Markdown. Run `scripts/check.py` after adding or editing one.
- Distinguish completion, failure, usage-limit waiting, and decisions requiring user input. Resume from Git state and recorded evidence, not a narrative alone.

## Documents and data

- Keep the README focused on purpose, current status, usable features, verified commands, and data attribution as these become available. Distinguish plans from implemented behavior. Preserve exact Japanese names, inputs, and data values when relevant.
- Use UTF-8 without BOM and LF for Markdown, YAML, TOML, and JSON. Serialize JSON with four-space indentation and `ensure_ascii=False`.
- Commit only placeholder environment examples; never copy production credentials into fixtures or CI logs. Read existing KCB code and documentation as needed without modifying its files, data, or services.
- Distinguish timetable-based location estimates, measured realtime data, and crowd forecasts in outputs and tests. Never infer unprovided locker availability, facility equipment, opening hours, or walking accessibility. Published opening texts are read by [these rules](../specs/connected-data.md#published-opening-times).
- Check each data source's access and reuse conditions before integration. Record attribution, update information, and uncertainty; a public webpage alone does not establish permission to scrape or redistribute it.
