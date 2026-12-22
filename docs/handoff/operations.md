# Operational Notes

> **Superseded for transit:** KyoShift no longer uses KCB API. It reads the official feeds itself; see [transit data](../specs/transit-data.md) and the [plan](../plans/mvp.md). KCB statements below are history, and the KCB service must still be left unchanged.

Observed 2026-12-22. These notes explain verified setup and past failures; inspect current state before reusing them. Policies remain in [development](../agents/development.md) and [review/merge](../agents/review-and-merge.md).

## Local development

- Workspace: `/home/kmch4n/dev/KyoShift` on a continuously running Ubuntu 26.04.1 server. Commands and local start instructions are in [README](../../README.md); use loopback port **8092**. Ports 8082/8083 were already occupied; do not stop their owners to run KyoShift.
- Shared verification: `uv run --locked --no-env-file python scripts/check.py`. Normal tests use fixtures/mocked KCB and need no keys/live sources. Setup may download dependencies. Run the relevant checks after changes; avoid redundant full reruns for unchanged documentation.
- `--no-env-file` disables uv's dotenv injection, not the application's own settings loader. [Settings](../../src/kyoshift/settings.py) intentionally reads the local `.env` using `KYOSHIFT_` names; tests supply isolated settings.
- Runtime HTTP client is **httpx2**. The installed Starlette deprecated plain httpx in TestClient; use the package already locked. Openpyxl typing stubs and the typed Pydantic mypy plugin are part of strict verification; keep real model validation rather than adding type ignores to bypass it.
- CI pins **ubuntu-24.04** because the initial `ubuntu-latest` resolved to 26.04 without the chosen Python distribution. Do not casually switch it back. Actions are SHA-pinned and CI needs no project secrets. Node 20 action deprecation annotations were nonblocking; a future action upgrade should be its own reviewed change.

## Existing KCB service

- Sibling checkout: `/home/kmch4n/dev/kcb_api`, checked commit `928c2230b1d9c40303d89603fd8ada25f5e95220`. Read its own `AGENTS.md`, `main.py`, and API documentation before integrating additional endpoints.
- `kcb_api.service` was active at handoff; unit file `/etc/systemd/system/kcb_api.service`. It runs the sibling `.venv` Uvicorn process on loopback, configured through its own environment. KyoShift's default upstream URL is `http://127.0.0.1:8081/kcb_api/`.
- Only `/health` and `/info` were checked without authentication. Production code, data, credentials, and services were left unchanged. Reuse through the HTTP adapter; do not import the sibling application into KyoShift or rely on its mutable GTFS files for CI.
- The KCB software license is separate from the ODPT data license. Preserve the three end-user notice strings. Its trip position is timetable-based estimation, not measured location or delay.
- Keep 京都市バス and 京都バス distinct when adding feeds; future realtime data must match the operator, not just the Kyoto name.

## Toilet refresh and provenance

- Current licensed resource: [20314](https://data.city.kyoto.lg.jp/resource/?id=20314). The official page uses an HTTP download form (POST), not a visible direct XLSX anchor. Use its normal download flow; no login/personal information was needed.
- The workbook contains an obsolete first sheet. Import only `公衆・観光トイレ`; current coverage is 136 records. Preserve opening text and unknown flags. Reject boolean coordinates and duplicate normalized map IDs.
- Source acquisition is `2026-12-22T05:08:26.200262Z`, not conversion time. `--retrieved-at` must describe actual acquisition and include a timezone; omit it for unknown acquisition. Preserve `updated_on` separately and supply the real source date to the importer.
- Current original SHA-256: `f1b6518b529bf179886dea2eb2d1e2bf0a0ed143d5bd23c72554d00200b57b63`. The snapshot stores this digest, attribution, transformations, and timestamps. New source data will legitimately change coverage/digest tests; update them from independently checked evidence, not just to make tests pass.
- Host-only artifacts currently include `.run/source-audit/toilets.xlsx` and `download.json`; they are ignored and absent from a fresh clone. Do not depend on them for normal tests. Public normalized records and durable evidence belong in the tracked package/specs; transient HTML/logs remain ignored.

## GitHub lessons

- Repository/account: `kmch4n/KyoShift`, `kmch4n`. Verify identities again before writes. Default remote is HTTPS.
- The installed gh OAuth token lacked `workflow` scope, so it could not push a new workflow. Existing SSH authenticated as the same user. After verifying that identity, a one-command push URL override succeeded without changing global auth/remotes:

  ```bash
  git -c remote.origin.pushurl=git@github.com:kmch4n/KyoShift.git push -u origin HEAD
  ```

  GitHub's `ssh -T` can exit with status 1 while reporting successful authentication and no shell access; verify the named account in the message rather than treating that exit code alone as failed authentication.

- `gh` 2.46.0 `pr edit` failed on deprecated Projects Classic fields. A REST `gh api` PATCH with a JSON input file updated the PR successfully. Generate JSON with `indent=4`, `ensure_ascii=False`; do not interpolate multiline bodies into shell commands.
- PRs #1/#2 were squash-merged. Branch tips are therefore not necessarily ancestors of `main`; verify the merged PR head/tip and reachable merge commit before cleanup. See the canonical cleanup procedure; never bulk-delete by branch-name pattern.

## Claude startup and recovery

- CLI version checked: **2.1.337**. No project `CLAUDE.md` or compatibility symlink exists. An existing global `~/.claude/CLAUDE.md` belongs to the user and was left untouched; global instructions can load alongside repository instructions.
- Prior official-documentation research confirmed AGENTS fallback support in this version family. Actual instruction loading was not tested through a model request. In the first interactive session inspect `/context all` and confirm the root `AGENTS.md` is loaded; do not create a duplicate CLAUDE file as a shortcut.
- Prior research found opt-in retry-watchdog settings in [Claude's error reference](https://code.claude.com/docs/en/errors#tune-retry-behavior). They have **not** been configured or exercised here. Recheck the installed version's behavior and test controlled interruption/resumption before relying on it. Plan-limit recovery, transient network retry, process crash recovery, and pending human decisions are different states.
- Continue using subscription authentication. Do not read/export auth files, buy credits, add paid model API keys, or launch a second provider to work around usage limits. No Claude inference request was made solely to validate this handoff.
