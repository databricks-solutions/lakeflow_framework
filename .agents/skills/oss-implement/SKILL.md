---
name: oss-implement
description: >-
  Implements an accepted Lakeflow Framework issue on a new feature or fix
  branch cut from a fresh origin/main, with a minimal change and unit tests.
  Use after issue acceptance, or when the user asks to implement, fix, or add
  tests for an accepted issue. Does not commit; oss-pr commits.
---

# OSS implement

Implement an accepted issue. The issue must be accepted at Gate 1 before you start.

## Preconditions

- The issue is accepted (see `oss-issue`), and the root cause or scope is known.
- The working tree has no unrelated changes. Check with `git status --short`. If there are unrelated changes, stop and ask.

## Existing pull request

If an open pull request already covers one of the linked issues, do not widen its scope to cover another issue. Report the overlap in the output and stop. One pull request can cover two issues only when the same change fixes both, or when a human approves a coupled bug at the decision gate (see `oss-sdlc`).

## Coupled bugs found during the work

If you find a bug that is a prerequisite for a correct fix, or that sits in the lines you are changing for a different cause, do not fix it silently and do not drop it. Stop at the decision gate in `oss-sdlc` with your recommendation. Bugs unrelated to the change are drafted as separate issues and left alone.

## Reversing prior behaviour or design

Work from the prior-fix constraints in the Gate 1 assessment. Do not search the history again unless your change touches code the constraints do not cover. If the change would reverse a constraint (flip a default, change a config's meaning, remove or loosen a test assertion, contradict the docs or a merged change's intent, or break backwards compatibility), do not pick for the human. Stop at the decision gate in `oss-sdlc` with the options, what each undoes, and your recommendation. A change that only adds behaviour never triggers it.

## Steps

1. Fetch and branch:
   - `git fetch origin main`
   - Name the branch `fix/<slug>` for bugs or `feature/<slug>` for features. Use lowercase words separated by hyphens.
   - `git switch -c <branch> origin/main`. If the branch already exists locally or on `origin`, stop and ask.
2. Implement the minimal change. Follow [AGENTS.md](../../../AGENTS.md) for code standards, performance, and security.
   - Preserve every prior-fix constraint. Check `git blame` only for lines you touch that the constraints do not cover.
   - When you resolve a gap without asking, note it as an assumption for the pull request body.
   - Match the neighbouring code. Do not refactor unrelated code.
   - Keep changes backwards compatible unless the issue requires otherwise.
   - Reuse existing helpers. Do not add a helper that duplicates one.
3. Add unit tests under `tests/` that lock in the behaviour. Cover the happy path and the regression. If several issues share a cause, name them in the test docstring.
4. Assess the end-user skill under `skills/`. If the change alters user-facing spec schemas, config keys, templates, patterns, CLI or bundle layout, or documented features, update the end-user skill in the same pull request. Record whether it was updated or why no update was needed in the output.
5. Format the lines you added or changed with `yapf --style .style.yapf` (for example `--lines` ranges), if `yapf` is installed. The existing code is not yapf-clean, so do not run it over whole files: that rewrites unrelated lines. If `yapf` is not installed, say so in the summary.
6. Run the unit tests you added, with `pytest <paths> -q`, and fix failures before finishing.
7. Leave the changes uncommitted for `oss-pr`. Do not commit or push in this stage.

## Responding to critic findings

When `oss-critic` returns blocking findings, fix each one, re-run the affected tests, and report which finding each change addresses. Do not argue with a finding without evidence. If you disagree with a blocking security finding, stop and ask the human.

## Output

```markdown
## Implemented (uncommitted)
- Branch: `<branch>` from origin/main <sha>
- Changes: `path`: <what>
- Tests: `<command>`: pass/fail
- Assumptions: <decisions made without asking> | none
- Decisions: <decision gate picks> | none
- End-user skill: updated (<paths>) | no update needed (<reason>)
- Not done: commit, push, pull request (next stages)
```
