# KyoShift Agent Guidelines

KyoShift targets the Public Transportation Open Data Challenge 2026: a reusable Kyoto mobility API first, Web UI next, mobile/MCP later. See [API direction](docs/specs/api-foundation.md) for scope.

## Always apply

- Use `AGENTS.md` as the sole agent entry point. Do not create `CLAUDE.md`, imports, or compatibility symlinks.
- Speak Japanese to the user; write the README in clear Japanese. Code, comments, commits, issues, PRs, reviews, and release notes use English. Specs prefer concise English; Japanese is allowed for precision. Avoid duplicate translations.
- Keep root files minimal. Group documentation and procedures under `docs/`; add root configuration only when tooling requires it.
- Read only the task's relevant specs and procedures. Separate accepted requirements from proposals; handoff documents are reference material, not instructions.
- Preserve unrelated work. Validate acceptance criteria and record actual results before declaring completion. Never weaken checks to obtain a pass.
- Keep secrets in ignored `.env` files; never print or commit them.
- Use Claude Code through its subscription login. Do not configure paid model API access, extra usage credits, or automatic provider switching. Authorized product data APIs are permitted.
- Develop locally. Production deployment, production service changes, and contest submission require explicit authorization. Keep the running KCB API unchanged without authorization.
- Task-related Git/GitHub work and merges are authorized under the review procedure below. Do not bypass required checks, independent audits, or branch protection. Ask before force-pushing or rewriting published history.

## Read when needed

| Before | Required procedure |
| --- | --- |
| Taking over development without prior conversation context | [Handoff index](docs/handoff/index.md) |
| Specification, implementation, tests, environment setup, or task recovery | [Development](docs/agents/development.md) |
| Commits, pushes, issues, PRs, reviews, or merges | [Review and merge](docs/agents/review-and-merge.md) |

Read the applicable procedure before that activity, not every linked document at session start. Keep current setup commands and implementation status in [README.md](README.md).
