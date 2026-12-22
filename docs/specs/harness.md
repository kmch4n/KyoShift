# Development Harness

Status: accepted by the user on 2026-12-22; M0 is implemented; see the [plan](../plans/mvp.md). Depends on the rules in [development](../agents/development.md) and [review and merge](../agents/review-and-merge.md).

## Goal

Once a spec is approved, Claude Code takes each task from failing test to merged PR without the user prompting every step, and stops with evidence when it cannot. The value is in trustworthy checks, not in orchestration: a repair loop is only as good as the judge it repairs against.

Considered and rejected: a headless loop that relaunches `claude -p` unattended (harder to observe, easy to burn the subscription limit, more code to maintain), and an external agent framework (setup cost against a three-week deadline). The chosen form is an ordinary Claude Code session, project hooks, and scripts.

## Parts

| Part | Purpose |
| --- | --- |
| `scripts/check.py` | Lint, format, types and tests of the Python code and the web page. Its groups run at the same time and all must pass. Offline, no secrets. Used locally, by the hook and in CI. |
| `tests/reference/` | The reference journey search and the network generator. It scans every connection plainly, favours clarity over speed, and shares no code with the product search. |
| `scripts/accept.py` | Real-data acceptance from the transit and journey specs. Needs local feeds. Prints a summary and writes details to `.run/acceptance/`. |
| `.claude/settings.json` | Registers the Stop hook, `scripts/stop_hook.py`. Permissions are not widened. |
| `.run/tasks/<task>.md` | Task record: spec reference, branch, attempts, results, next action. |

Speed budget: `check.py` within 60 seconds. `accept.py` splits independent parts across processes, targets about 2 minutes, and leaves at least half the CPU cores free. Coverage is not reduced to meet a budget; an overrun is reported.

## Task cycle

1. Take the next task from the approved plan. Branch from current `main`.
2. Write tests from the spec and see them fail for the expected reason.
3. Implement, then run `check.py`. For feed or journey changes also run `accept.py`.
4. On failure, find the cause, fix it, and return to step 3.
5. Open a PR. Get an independent audit where the review procedure requires it. Every journey, service-date and harness change does.
6. Merge when CI passes on the current head and findings are resolved. Clean up the branch and start the next task.

## Stopping

- The same check failing for the same cause after 3 repair attempts stops the task: keep the branch, record the evidence and hypotheses, and move to a task that does not depend on it. If none exists, ask the user.
- A usage limit is recorded as waiting, not as failure. No paid fallback is configured.

## Stop hook

- Compares the branch and working tree with the merge base on `main`. It runs the gate when code, tests, scripts or project configuration differ and this exact content has not already passed.
- A failing gate is turned into the blocking result Claude Code expects, with a short excerpt of the failure. The gate's own exit code does not block by itself.
- After 3 consecutive blocks it lets the session end and shows the failure. The counter and the last passing content hash live under `.run/hook/`; a pass resets the counter.
- It lets the session stop when the task record is marked `waiting` (a question to the user) or `blocked`.
- It uses the existing `.venv`, `web/node_modules` and installed Chrome directly, so nothing is downloaded. Apart from `.run/` and ignored build output, it edits nothing and never commits.
- Hook behavior is checked against the installed Claude Code version and its documentation before it is written.

## Guardrails

The agent may not make a check pass by deleting or skipping tests, loosening an expected value, widening a threshold, or excluding files. When a test contradicts the spec, the spec wins and the PR explains it. When the spec itself looks wrong, stop and ask.

These always need the user: changing accepted behavior or scope, deployment, contest submission, contacting anyone, touching the KCB service, new accounts or paid services, and force-pushing.

`main` currently has no branch protection. Requiring the `Verify` check on GitHub would enforce the merge rule outside the agent. It changes a repository setting, so it needs explicit approval.

## Acceptance

Seeded faults must be caught by the intended part, then removed.

- **M0:** a lint error and a type error are caught. The hook blocks on a failing gate, passes on a clean one, skips documentation-only changes and parked tasks, and releases after the third consecutive failure. `accept.py` fails clearly when feeds are missing or expired and never reports a skipped check as a pass.
- **M1:** an ignored calendar exception is caught. One real task completes the whole cycle without a prompt from the user.
- **M2:** a wrong transfer minimum and an off-by-one at midnight are caught.
