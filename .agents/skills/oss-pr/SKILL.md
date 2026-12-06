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
   - Body: summary, `fixes #N` for each accepted issue, the evidence block, deferred items, and the AI disclosure checkbox.
   - If nothing was run in a tier, write "not run" and the reason. Do not hide it.
5. To update an existing pull request, read it with `gh pr view <N> --json title,body,commits,url`. Rewrite the title and body from the template and the new evidence block, keeping the `fixes #N` lines and the disclosure checkbox. Apply with `gh pr edit <N> --title "<title>" --body-file <file>`. Gate 2 is the review, so no separate approval is needed before the edit.
6. Report the pull request URL.

## Gate 2 (human)

Stop here. The reviewer approves and squash merges on GitHub. Do not merge, enable auto-merge, or approve the pull request yourself.

After the merge, the next stage is `oss-release`.

## Output

```markdown
## Pull request ready for review
- URL: <url>
- Branch: `<branch>` targeting `main`
- VERSION: <old> to <new> | unchanged (<reason>)
- Commit: <sha> with Assisted-by trailer
- Evidence: <summary of tiers>
- Gate 2 (human): review and squash merge on GitHub.
```
