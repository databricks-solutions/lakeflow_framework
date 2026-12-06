---
name: oss-sdlc
description: >-
  Orchestrates the Lakeflow Framework software delivery lifecycle, from an issue to a
  merged pull request and post-merge release, with two human gates (issue acceptance
  and pull request approval). Use when the user asks to work an issue, fix a
  bug, implement a feature request, or run the factory, or names an issue or
  change request to take through the pipeline.
---

# PR flow

This is the canonical procedure. Tool wrappers (`.cursor/agents/`, `.claude/agents/`) point here and do not repeat it.

Read [AGENTS.md](../../../AGENTS.md) first. It holds the standards and gate rules this flow enforces.

## Stages

Run the stages in order. Announce each stage name when you start it.

1. **assess** (`oss-issue`): read the issue, apply the three principles, check for duplicates, and produce an assessment.
   - **Gate 1 (human).** Stop and ask for acceptance. Continue only on an explicit acceptance such as "accept #N" or "go ahead". A question or an exploratory comment is not acceptance.
2. **implement** (`oss-implement`): create `feature/<slug>` or `fix/<slug>` from a fresh `origin/main`, make the minimal change, and add unit tests.
   - **Scope gate (human, only when triggered).** If implementation or the critic finds a bug coupled to the change, stop and present: the finding, the coupling type (prerequisite for a correct fix, or same lines with a different cause), a recommendation to include or separate, the extra diff size, and any change to the `VERSION` bump. On "include", treat it as Gate 1 acceptance of that issue and add `fixes #N` for it. On "separate", draft the issue in chat for the human to file, and continue with the original scope. Unrelated findings never trigger the gate. They are drafted as separate issues.
3. **critic** (`oss-critic`): run a read-only review of the change against `origin/main` through the `oss-critic` subagent when the tool supports it, or the skill directly otherwise. The subagent may not be able to run git, so export the full diff, including untracked files, to a gitignored patch file and pass its path.
   - Blocking findings go back to `oss-implement`. Trivial nits are fixed. Other nits go to deferred items. Coupled findings go to the scope gate.
   - If the implementer disputes a blocking security finding, stop and ask the human. Do not continue.
   - Run the critic again after a fix. Stop after 2 critic rounds and report what remains.
4. **verify** (`oss-verify`): run the test tiers that match the diff. Failures go back to `oss-implement`, at most 2 times, then stop and report.
5. **pr** (`oss-pr`): bump `VERSION` for release-bound changes, commit with the `Assisted-by` trailer, push, and open the pull request using the repository template. The verification evidence goes in the test plan. Then run the CI loop in `oss-pr`: wait for the checks, fix what you can reproduce locally, and push again, until the checks pass or a human decision is needed.
   - **Gate 2 (human).** Stop. A maintainer approves on GitHub, and the issue acceptor squash merges. The merge is the acceptor's sign-off. Do not merge.
6. **release** (`oss-release`): after the merge is confirmed, confirm the `tag-release.yml` workflow tagged `vX.Y.Z` on `main`, publish the GitHub release, verify the `main-docs.yml` run is green, and output reporter comment drafts in chat only.

## Gate modes

- **Default.** Only Gate 1 and Gate 2 stop, plus the scope gate when a coupled bug is found. Other stages run without asking.
- **`supervised`.** When the request contains `supervised`, also stop for confirmation before implementation starts, before the `VERSION` bump, before the release is published, and before any reporter comment is posted.
- A request may also ask to skip the critic or verify stages. Refuse, because those stages are not gates and cannot be skipped without a maintainer decision.

## Stop conditions

Stop and report to the human, rather than guessing, when:

- The issue is not accepted at Gate 1, or the acceptance is ambiguous.
- The branch name already exists on `origin`, or the working tree has unrelated changes.
- A blocking security finding is disputed.
- Verification still fails after 2 fix rounds.
- A CI check fails for a reason the CI loop classifies as human, or still fails after 3 CI fix rounds.
- A review was given before a CI fix would need to be pushed. Stop and ask.
- The `gh` account cannot push or open a pull request, or lacks maintainer rights for the release step.
- The change needs a breaking change, a new dependency, or changes to a `CODEOWNERS` path. Those need maintainer coordination first.

## Outputs

Each stage ends with a short summary: what was done, the artifacts (branch, paths, pull request URL, evidence), and the question for the next gate, if any.

Never write secrets, workspace hosts, or profile names into any tracked file, comment, or pull request. Personal settings are read from the user-level agent settings file, and missing values are asked for and saved there. See [AGENTS.md](../../../AGENTS.md#local-settings).
