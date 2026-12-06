---
name: oss-pr
description: >-
  Commits a verified Lakeflow Framework branch with an Assisted-by trailer,
  bumps VERSION for release-bound changes, pushes, and opens a pull request
  from the repository template with the verification evidence. Use after
  oss-verify passes, or when the user asks to open or update a pull request.
  Stops at pull request approval (Gate 2).
---

# OSS PR

Open the pull request. Requires a passing evidence block from `oss-verify`. Do not run the tests again here.

## Preconditions

- An evidence block from `oss-verify` with no failed tier. Tiers marked "not run" must have a reason.
- The branch is `feature/*`, `fix/*`, or `chore/*`, cut from `origin/main`.
- The branch was not already merged, and no pull request is already open for it. If one is open, update it instead of creating a second.

## Steps

1. Version bump, if release-bound:
   - Read `VERSION` on `origin/main` (`git show origin/main:VERSION`).
   - `feature/*`: bump MINOR and reset FIX to 0. `fix/*`: bump FIX. `chore/*` and docs-only changes that do not ship: leave `VERSION` unchanged.
   - Write the new value as `vMAJOR.MINOR.FIX` and stage `VERSION`.
   - Verify with `bash scripts/ci/check_version_bump.sh origin/main "$(git branch --show-current)"`. Run it again after every rebase. If CI reports that the base moved, rebase, re-bump, and push.
   - See [dev-git](../../../docs/source/contributors/dev-git.rst) for the policy.
2. Commit. Use a conventional subject such as `fix(nodespec): qualify MV flow targetTable`. Add the trailer `Assisted-by: <tool> (<model>)` when AI assistance was used. Do not use `--no-verify`.
3. Confirm that `gh api user --jq .login` equals `github_account` in the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)). Then push with `git push -u origin <branch>`. Never push to `main`.
4. Open the pull request with `gh pr create --base main --head <branch>`, using the title and body from [pull_request_template.md](../../../.github/pull_request_template.md):
   - Title: outcome focused, for example `fix: allow typed template parameter defaults`. When the pull request closes several issues, name the shared outcome, not the first symptom.
   - Body: summary, `fixes #N` for each accepted issue, the evidence block, the assumptions the agent made and any decision gate picks (omit when none), deferred items, and the AI disclosure checkbox.
   - If nothing was run in a tier, write "not run" and the reason. Do not hide it.
   - Assign the pull request to the acceptor: `gh pr edit <N> --add-assignee <github_account>`. If the account lacks permission to assign, report it and continue.
   - Confirm the link: `gh pr view <N> --json closingIssuesReferences --jq '.closingIssuesReferences[].number'` must list every accepted issue. If one is missing, fix the `fixes #N` line in the body with `gh pr edit`. Do not add a comment to the issue, because the closing reference already shows the pull request on the issue.
5. To update an existing pull request, read it with `gh pr view <N> --json title,body,commits,url`. Rewrite the title and body from the template and the new evidence block, keeping the `fixes #N` lines and the disclosure checkbox. Apply with `gh pr edit <N> --title "<title>" --body-file <file>`. Gate 2 is the review, so no separate approval is needed before the edit.
6. Report the pull request URL, then run the CI loop below.

## CI loop

Run after the pull request is open, and again after each push. It stops at green, or at a human decision.

1. **Wait.** Run `gh pr checks <N> --watch --interval 30` until every check has finished. If the checks have not finished after 45 minutes, stop and report.
2. **Green.** If every check passed or was skipped, go to Gate 2.
3. **Read the failures.** For each failed check, list the runs with `gh run list --branch <branch> --json databaseId,name,conclusion,headSha`, then read the failing log with `gh run view <run-id> --log-failed`. Record the job name and the first error line.
4. **Classify each failure:**
   - **Fix:** a test, lint, docs, sample or version-check failure that you can reproduce locally. Hand it to `oss-implement`, re-run the matching tier with `oss-verify`, commit with the `Assisted-by` trailer, and push to the same branch.
   - **Rebase:** the version-check job reports that `origin/main` moved. Rebase on `origin/main`, run `scripts/ci/check_version_bump.sh` again, re-bump `VERSION`, and push.
   - **Human:** the failure needs something you cannot change. Examples: JFrog or OIDC sign-in, a runner group, a missing secret, a permission error, a GitHub outage, a change under `.github/workflows/` or another CODEOWNERS path, a failure that does not reproduce locally after one attempt, or a disputed expected behaviour. Stop and report the run URL.
5. **Before any push.** Read `gh pr view <N> --json reviewDecision`. If it is `APPROVED`, or any human review exists, stop and ask. A push dismisses stale reviews.
6. **Limit.** Allow at most 3 fix rounds. After that, stop and report the failing run URL.
7. **Fork pull requests.** The JFrog-backed checks skip for fork pull requests, so there is no CI signal to act on. Report "CI not run (fork)" and stop.
8. **Record.** Update the pull request body with the final check status and run URL, using `gh pr edit <N> --body-file <file>`.

Never push to `main`, and never force push.

## Gate 2 (human)

Stop here. A maintainer other than the author approves on GitHub, and the issue acceptor squash merges. That merge is the acceptor's sign-off. Do not merge, enable auto-merge, or approve the pull request yourself.

After the merge, the next stage is `oss-release`.

## Output

```markdown
## Pull request ready for review
- URL: <url>
- Branch: `<branch>` targeting `main`
- VERSION: <old> to <new> | unchanged (<reason>)
- Commit: <sha> with Assisted-by trailer
- Evidence: <summary of tiers>
- CI: all passing | fixed in <N> rounds | needs human (<run URL>) | not run (fork)
- Gate 2 (human): review and squash merge on GitHub.
```
