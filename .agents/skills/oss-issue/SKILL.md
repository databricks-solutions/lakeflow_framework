---
name: oss-issue
description: >-
  Assesses a Lakeflow Framework GitHub issue or feature request against the
  repository principles, checks for duplicates and shared root causes, and
  drafts a new issue from the repository templates. Use when the user asks to
  triage, assess, or accept an issue, or describes a new bug or feature to
  file. Stops at issue acceptance (Gate 1).
---

# OSS issue

Assess an issue. Do not change code, branches, or GitHub state.

## Inputs

- An issue number or URL, `gh issue view <N> --repo databricks-solutions/lakeflow_framework --json title,body,labels,author,comments,assignees`
- Or a plain description of a bug or feature, to draft as a new issue

## Intake (no issue named)

When the request does not name an issue, for example when you are asked to monitor the issues:

1. List open issues: `gh issue list --repo databricks-solutions/lakeflow_framework --state open --json number,title,labels,author,createdAt --limit 50`.
2. Drop issues that already have work in flight: an open pull request that references them, a branch on `origin` named for them, or an assignee. Mention the dropped ones in one line.
3. Tell the human how many issues are left, then show a table: number, title, labels, age, and a one-line first-pass verdict (accept, needs information, or decline, with the principle for a decline). Do the first pass at summary depth. For more than 10 issues, assess the 10 oldest and say how many were not assessed.
4. Ask which one to accept. Use the question tool when it is available, with one option per issue and a "none" option. Accept only one issue per run unless the human names several that share a root cause.
5. For the chosen issue, run the full steps below, show the assessment, and treat the human's choice as the Gate 1 acceptance only if the verdict is "accept". If the verdict is "needs information" or "decline", say so and ask for explicit confirmation before continuing.

Do not start any other stage during intake.

## Steps

1. Read the issue, including comments and linked pull requests.
2. Map the symptom or request to the code. Use `Grep` and `Read` to find the relevant framework path, and look at the existing tests. Where it is safe, reproduce the symptom read-only, for example by running an existing unit test or a read-only script. Do not edit files to do this.
3. Check git and pull request history for prior fixes, regressions, and design intent on the affected lines: `git log --oneline -n 15 -- <paths>`, `git log -S "<symbol_or_key>" --oneline`, and `gh pr list --repo databricks-solutions/lakeflow_framework --state merged --search "<keywords>"`. Read any prior pull requests or closed issues on the same path so the fix does not undo an earlier bug fix or repeat a reverted approach.
4. Check the principles in [AGENTS.md](../../../AGENTS.md):
   - Keep it simple: is the change the minimum needed?
   - Wrap, do not replicate: does the request belong in framework metadata, and does it avoid re-implementing a Databricks feature?
   - Does it avoid duplicating DABs resources such as pipelines, connectors, or jobs?
5. Check for duplicates and shared causes: `gh issue list --repo databricks-solutions/lakeflow_framework --search "<keywords>" --state all`. Note issues that share a root cause, because they should share one fix. Also check for work already in flight: `gh pr list --repo databricks-solutions/lakeflow_framework --search "<issue number or keywords>" --state open` and `git branch -a --list '*<keyword>*'`, which covers both local and remote branches. Local-only branches often hold unpushed fixes. An open pull request for the same fix, or an assignee other than the person accepting, means the verdict is "needs information", not a second implementation.
6. Check disclosure: if the request refers to unreleased or private-preview behaviour, flag it. Do not put those details in a public issue.
7. Classify sample end-to-end scope (`standard` vs `risky`) for runtime changes:
   - `risky` (`feature_samples` + all 4 `pattern_samples` runs, `--runs 4`): touches CDC/SCD (`cdc.py`, `flows/merge.py`), snapshot CDC (`cdc_snapshot.py`), stateful or multi-source streaming (`sources/delta_join.py`, `sources/delta.py`, `sources/cloud_files.py`), schema evolution (`schema.py`, `_ddl_parsing.py`), or core orchestration / spec engine (`dlt_pipeline_builder.py`, `dataflow/dataflow.py`, `dataflow/flow_group.py`, `dataflow_spec_builder/`).
   - `standard` (`feature_samples` + Day 1 `pattern_samples`, `--runs 1`): all other runtime changes.
   - `none`: docs, CI, tests, or tooling changes with no runtime effect.
8. Decide: accept, needs information, or decline. A decline must name the principle it fails.

## Output

```markdown
## Assessment
- Verdict: accept | needs information | decline
- Root cause or scope: <one or two sentences>
- Prior history / regressions: <prior PRs, commits, or closed issues on the same path, and any regression constraint> | none
- Principles: simple: pass/fail | wrap: pass/fail | DABs: pass/fail
- Sample scope: standard (--runs 1) | risky (--runs 4, <reason>) | none
- Related issues: #N (same cause) | none
- Disclosure: public-safe | needs approval (<reason>)

## Gate 1 (human)
Accept #N to continue to implementation? Reply "accept #N" to continue.
```

## Drafting a new issue

Use the matching template: [bug.yml](../../../.github/ISSUE_TEMPLATE/bug.yml) or [feature.yml](../../../.github/ISSUE_TEMPLATE/feature.yml). Fill every required field. Show the draft in chat. Create it with `gh issue create` only when the user asks to file it. Add `--assignee <github_account>` when the user files it to work on it themselves, and leave it unassigned when it is filed for triage.

## Gate behaviour

- Stop at Gate 1 every time. Acceptance must be explicit.
- Do not comment on issues unless the user asks.
- If the user accepts several issues that share a root cause, recommend one branch and one pull request.
