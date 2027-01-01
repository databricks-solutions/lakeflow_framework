---
name: oss-sdlc
description: >-
  Orchestrates the Lakeflow Framework software delivery lifecycle, from an issue to a
  merged pull request and post-merge release, with two human gates (issue acceptance
  and pull request approval). Use when the user asks to work an issue, fix a
  bug, implement a feature request, or run the factory, or names an issue or
  change request to take through the pipeline, or asks to monitor, triage, or
  pick up the open issues, or to address review feedback on an open pull request.
---

# PR flow

This is the canonical procedure. Tool wrappers (`.cursor/agents/`, `.claude/agents/`) point here and do not repeat it.

Read [AGENTS.md](../../../AGENTS.md) first. It holds the standards and gate rules this flow enforces.

## Stages

Run the stages in order. Announce each stage name when you start it.

1. **assess** (`oss-issue`): if the request names no issue, run the intake in `oss-issue`: tell the human how many open issues need work, list them, and ask which one to accept. Otherwise read the named issue, apply the three principles, check for duplicates, record the regression origin and the prior-fix constraints, and produce an assessment.
   - **Gate 1 (human).** Stop and ask for acceptance, with any real-gap questions in the same prompt. Continue only on an explicit acceptance such as "accept #N" or "go ahead". A question or an exploratory comment is not acceptance. Carry the constraints and the answers forward to the later stages.
2. **settings prerequisite** (not a gate): runs immediately after Gate 1, before any branch is created or file is changed. Nothing later starts until it passes. It exists so the contributor learns up front everything the run will need, and does not walk away from a run that stops later for a missing value.
   1. Read the settings file (path and permissions in [AGENTS.md](../../../AGENTS.md#local-settings)).
   2. If the file is missing, or any key is missing or still a placeholder, ask for every missing key in one prompt, covering both groups: `github_account`, and the sample group (`databricks_profile`, `catalog`, `schema_namespace`, `compute`, `logical_env`). Offer "skip the sample group" as an option. For `databricks_profile`, run Setup step 1 of `lakeflow-sample-verify` and let the contributor pick from the listed names and URLs. Write the answers to the file explicitly. Never guess or write a placeholder.
   3. Validate now, even when the file was already complete: `gh api user --jq .login` equals `github_account`, and, when the sample group is present, Setup steps 2 and 3 of `lakeflow-sample-verify`. If a check fails, stop and tell the human what to fix.
   4. If the contributor skipped the sample group, record "sample end-to-end: not run (declined)" for the evidence block, and say so in the stage summary.
   5. End the stage with one line that lists which values were read from the file, which were just entered, and which were skipped. Do not print the values themselves.
3. **implement** (`oss-implement`): assign each accepted issue to the acceptor with `gh issue edit <N> --repo databricks-solutions/lakeflow_framework --add-assignee <github_account>`. If the issue already has a different assignee, stop and ask, because someone else may have it. If the account lacks permission to assign, say so in the stage summary and continue. Then create `feature/<slug>` or `fix/<slug>` from a fresh `origin/main`, make the minimal change, and add unit tests.
   - **End-user skill check.** Assess whether the change affects the end-user skill under `skills/` (for example, spec schemas, config keys, templates, patterns, CLI/bundle layout, or user-facing features). If it does, update the end-user skill in the same pull request. Record `end-user skill: updated` or `no update needed` in the stage summary.
   - **Design check (critic, behavioural or risky changes only).** Before writing code, when the sample scope is `risky` or the change alters runtime behaviour, send the assessment, the proposed approach, the assumptions, and the prior-fix constraints to the `oss-critic` subagent in design mode. Resolve each objection yourself. Escalate to the human only an objection that is a real gap (see the clarifying questions rule in [AGENTS.md](../../../AGENTS.md)). Skip this for docs, tooling, and trivial fixes.
   - **Decision gate (human, only when triggered).** Stop when either of these happens, and wait for the human to pick.
     - **Coupled bug.** Implementation or the critic finds a bug coupled to the change. Present: the finding, the coupling type (prerequisite for a correct fix, or same lines with a different cause), a recommendation to include or separate, the extra diff size, and any change to the `VERSION` bump. On "include", treat it as Gate 1 acceptance of that issue, assign it to the acceptor, and add `fixes #N` for it. On "separate", draft the issue in chat for the human to file, and continue with the original scope. Unrelated findings never trigger the gate. They are drafted as separate issues.
     - **Reversal of prior behaviour or design.** The change would flip a default or change what a config means, remove or loosen an existing test assertion, contradict the docs or a merged change's stated intent, or break backwards compatibility, including a change that would force running pipelines to full refresh (see [pipeline state compatibility](../../../AGENTS.md#pipeline-state-compatibility)). Present each option, what it undoes (cite the constraint), the cost of each, and a recommended option, then wait for the human to pick. Record the pick as a decision in the pull request body.
4. **critic** (`oss-critic`): run a read-only review of the change against `origin/main` through the `oss-critic` subagent when the tool supports it, or the skill directly otherwise. The subagent may not be able to run git, so export the full diff, including untracked files, to a gitignored patch file and pass its path.
   - Blocking findings go back to `oss-implement`. Trivial nits are fixed. Other nits go to deferred items. Coupled findings and unapproved reversals of a prior-fix constraint go to the decision gate.
   - The critic report must include the prior-fix constraints table. A constraint marked not preserved, without an approved decision, is blocking.
   - If the implementer disputes a blocking security finding, stop and ask the human. Do not continue.
   - Run the critic again after a fix. Stop after 2 critic rounds and report what remains.
   - The critic runs before any test tier that uses a sample environment, including sample end-to-end. Do not start a sample run on code the critic has not reviewed.
5. **verify** (`oss-verify`): run the test tiers that match the diff. Failures go back to `oss-implement`, at most 2 times, then stop and report.
   - Any change made to fix a verify failure, or after a sample run, goes back through the critic before the tests run again.
   - For runtime changes, verify includes the upgrade test (`framework-non-breaking-upgrade-verify`). A state break it finds goes back to `oss-implement`, or to the reversal decision gate when it is intended.
   - The final sample end-to-end runs only after the critic has passed the final code. A sample run made before the critic is a preliminary run, and its result does not replace the final one.
   - If a test or sample failure appears unrelated to the diff, reproduce the exact failing command or sample sequence on a clean `origin/main` worktree before reporting it as pre-existing on `main`, then stop with the baseline evidence for human confirmation.
6. **pr** (`oss-pr`): bump `VERSION` for release-bound changes, commit with the `Assisted-by` trailer, push, and open the pull request using the repository template, assigned to the acceptor and linked to each accepted issue. The verification evidence goes in the test plan. Then run the CI loop in `oss-pr`: wait for the checks, fix what you can reproduce locally, and push again, until the checks pass or a human decision is needed.
   - **Gate 2 (human).** Stop. A maintainer approves on GitHub, and the issue acceptor squash merges. The merge is the acceptor's sign-off. Do not merge.
7. **release** (`oss-release`): after the merge is confirmed, cut and push the `vX.Y.Z` tag on `main`, verify the `main-docs.yml` run is green, publish the GitHub release with release notes, and output reporter comment drafts in chat only.

Revise (`oss-revise`) is not a numbered stage. It runs any time after the pull request is open, when a human asks to address review feedback, a failed check that the CI loop handed back, or a direct instruction on the pull request. It loops back through critic and verify for the revision, and returns to Gate 2.

## Gate modes

- **Default.** Only Gate 1 and Gate 2 stop, plus the decision gate when a coupled bug is found or a prior behaviour or design would be reversed. Other stages run without asking.
- **`supervised`.** When the request contains `supervised`, also stop for confirmation before implementation starts, before the `VERSION` bump, before the release is published, and before any reporter comment is posted.
- A request may also ask to skip the critic or verify stages. Refuse, because those stages are not gates and cannot be skipped without a maintainer decision.

## Stop conditions

Stop and report to the human, rather than guessing, when:

- The issue is not accepted at Gate 1, or the acceptance is ambiguous.
- The settings prerequisite fails validation, or the contributor does not provide a required value.
- The branch name already exists on `origin`, or the working tree has unrelated changes.
- A blocking security finding is disputed.
- Verification still fails after 2 fix rounds.
- A CI check fails for a reason the CI loop classifies as human, or still fails after 3 CI fix rounds.
- Review feedback conflicts with a prior-fix constraint or with other feedback, or the same thread is repeated after a fix (see `oss-revise`).
- A review was given before a CI fix would need to be pushed. Stop and ask.
- The `gh` account cannot push or open a pull request, or lacks maintainer rights for the release step.
- The change needs a breaking change, a new dependency, or changes to a `CODEOWNERS` path. Those need maintainer coordination first.

## Outputs

Each stage ends with a short summary: what was done, the artifacts (branch, paths, pull request URL, evidence), and the question for the next gate, if any.

Never write secrets, workspace hosts, or profile names into any tracked file, comment, or pull request. Personal settings are read from the user-level agent settings file, and missing values are asked for and saved there. See [AGENTS.md](../../../AGENTS.md#local-settings).
