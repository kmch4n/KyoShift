# Review and Merge Procedure

Read before commits, pushes, issues, PRs, reviews, or merges. Root [AGENTS.md](../../AGENTS.md) contains the authorization boundaries.

## Git and GitHub

- Use PRs for code and executable configuration changes. Initial bootstrap and small documentation-only changes may go directly to `main` after verification.
- Before committing, inspect up to the last 10 available commit subjects, verify the Git identity belongs to the user, and invoke the `gitmoji` skill. Use `[gitmoji] English imperative subject`, at most 72 characters; list multiple logical changes in body bullets. Do not add AI attribution trailers.
- Verify the hosting account belongs to the user before pushing or creating GitHub content. Include only task-related changes and no secrets.
- PRs must explain the behavior change and relevant verification. Merge only when applicable checks pass for the current head, required reviews are satisfied, and conflicts and blocking findings are resolved. Pending, skipped, missing, or stale required checks do not count as passes.

## Branch cleanup

- After merging, synchronize local `main`, then remove the completed task's local and remote branches and prune stale remote-tracking refs. Include cleanup in task completion; no additional confirmation is needed for verified merged branches.
- Before deletion, confirm the branch has no open PR, active worktree, ongoing task, or unmerged/unpushed work. For squash/rebase merges, verify that the merged PR's head matches the branch tip and its merge commit is included in `main`; Git ancestry alone may not identify these branches as merged.
- Never delete the default branch, protected branches, or branches with uncertain ownership or outstanding work. Delete only the verified task branches, not all branches matching a naming pattern. Prefer normal deletion; force local deletion only after verifying integration for a squash/rebase merge.

## Independent audit

- Require an independent sub-agent audit for changes to authentication, secrets, permissions, CI/harness execution, dependency installation scripts, production configuration, destructive operations, or transit/time/availability calculations affecting user guidance. Also request one for broad changes or uncertain correctness.
- The auditor reviews the diff against acceptance criteria and test evidence, reports actionable correctness/security findings, and does not edit the implementation.
- Fix blocking findings and revalidate before merging. Request another review when a fix affects the audited behavior. If independent review is unavailable, leave the PR unmerged and record why.
- Routine, well-scoped changes may merge after self-review and applicable checks; do not require a sub-agent for every edit. Merge authorization does not authorize deployment.
