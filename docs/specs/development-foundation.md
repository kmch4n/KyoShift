# Development Foundation

Status: accepted implementation scope for the first API-foundation step.

## Goal

Provide a reproducible Python/uv environment and one command that verifies the API skeleton locally and in CI without production secrets or live data services.

## Scope

- Pin the development Python version and commit `uv.lock`; locked setup and verification must reject stale dependency declarations.
- Use a `src/kyoshift/` package and keep HTTP code under `api/`. Create domain and adapter modules only when their first functionality is implemented.
- Provide a minimal FastAPI application factory. `GET /health` returns HTTP 200 with `{"status": "ok"}` as JSON, without credentials or external requests. It reports process liveness, not data freshness or source readiness.
- Publish the health route in the generated OpenAPI schema for direct contract inspection.
- Run Ruff lint, Ruff format checking, strict mypy, and pytest through one shared non-mutating command. Return a nonzero exit code when any stage fails; stop at the failed stage.
- Run that same command for pull requests and pushes to `main` using GitHub-hosted runners, read-only repository permissions, and no project secrets.

## Non-goals

Business endpoints, source ingestion, UI, MCP, agent loops/hooks, production deployment, and changes to the running KCB service are outside this step.

## Acceptance

- A fresh checkout can install the locked dependencies and run verification using documented commands.
- Health and OpenAPI tests run in-process. Health works in an empty working directory with KCB credentials unset.
- Lint, formatting, type, and test failures each cause verification to fail; demonstrate this with temporary faults and restore them before committing.
- Verification and the health tests pass without contacting KCB, ODPT, or model APIs. Setup may download Python and packages.
- README instructions match verified behavior. Independent review and the PR CI check pass before merging.
