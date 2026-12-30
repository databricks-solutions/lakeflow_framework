---
name: oss-verify
description: >-
  Automatic test gate for a Lakeflow Framework branch before a pull request is
  opened. Selects test tiers from the diff, runs them, retries fixes up to two
  times, and writes an evidence block for the pull request. Use after the
  critic stage, or when the user asks to run tests or verify a branch.
---

# OSS verify

An automatic gate. Do not ask the human for input. It blocks pull request creation on failure.

## Select tiers from the diff

Use `git diff --name-only origin/main` and `git status --short` (for untracked files) to decide. Follow the table in [AGENTS.md](../../../AGENTS.md).

| Diff touches | Run |
|--------------|-----|
| Always | Unit: `pytest tests/ -m "not integration and not spark" -q` |
| `src/`, schemas, or `samples/` | Integration: `pytest tests/ -m integration -q`. Validate each affected bundle with `python scripts/validate_dataflows.py <path>` |
| `docs/` | `bash scripts/ci/docs_spelling_check.sh` and `bash scripts/ci/docs_html_check.sh 19` |
| Runtime behaviour in `src/lakeflow_framework/` | Sample end-to-end, when the sample group of the agent settings is present (collected at the settings prerequisite in `oss-sdlc`). If the contributor skipped it there, record "sample end-to-end: not run (declined)". Do not ask again in this stage |
| Runtime behaviour in `src/lakeflow_framework/` | Upgrade test (no full refresh), under the same sample group condition. If it was skipped, record "upgrade test: not run (declined)" |

Install dependencies from the lockfiles in `requirements-dev.lock` (and `requirements-docs.lock` for docs) when the environment is not ready. If installation is not possible, report the tier as "not run" with the reason. Do not mark it passed.

Environment notes:

- `yapf`, `ruff`, and `bandit` are not in the dev requirements. If they are not installed, report them as "not run".
- Sandboxed agent shells can crash when importing numpy or pyspark (exit 139). Re-run the tier outside the sandbox before reporting a failure.
- For docs, install `requirements-docs.txt` into a throwaway virtual environment in a gitignored path. Compare the HTML warning count from a clean build (`rm -rf docs/build`), because an incremental build reports only the files that changed. The base sits at the limit of 19, so any new warning fails.

## Sample end-to-end

Follow the `lakeflow-sample-verify` skill. It reads the sample group from the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)), requires a framework redeploy before sample deployment, and refreshes the fixed `logical_env` environment first. It destroys sample bundles only at its escalation step, and drops schemas only with the contributor's confirmation.

Scope selection (when runtime behaviour in `src/lakeflow_framework/` changed):

- **Standard (`--runs 1`, default):** run `feature_samples` (`feature_samples_run_job`) and Day 1 of `pattern_samples` (`pattern_samples_run_1_job`) via `./samples/deploy_and_test.sh ... --runs 1`.
- **Risky (`--runs 4`):** escalate to all four `pattern_samples` runs (`pattern_samples_run_1_job` through `run_4_job`, covering multi-day incremental loads, deletes, snapshot updates, and Day 4 re-activation) when the diff or accepted issue touches CDC/SCD (`cdc.py`, `flows/merge.py`), snapshot CDC (`cdc_snapshot.py`), stateful or multi-source streaming (`sources/delta_join.py`, `sources/delta.py`, `sources/cloud_files.py`), schema evolution (`schema.py`, `_ddl_parsing.py`), core orchestration or the spec engine (`dlt_pipeline_builder.py`, `dataflow/dataflow.py`, `dataflow/flow_group.py`, `dataflow_spec_builder/`), or when the human flagged the issue as risky at Gate 1. Check both the assessment and the actual `git diff` so scope expansion during implementation cannot miss `--runs 4`.

## Upgrade test (no full refresh)

Follow the `framework-non-breaking-upgrade-verify` skill. It proves [pipeline state compatibility](../../../AGENTS.md#pipeline-state-compatibility): the pipelines relevant to the change run on the base framework (`origin/main`), the framework is upgraded in place, and a normal refresh must complete without a full refresh, with every base flow and dataset still defined, no lost rows, and the checked append stream resuming from its checkpoint.

- Run it for every runtime change in `src/lakeflow_framework/`, after the critic has passed the final code. It uses its own isolated namespace, so it does not conflict with the sample end-to-end environment, but run the two one after the other, not in parallel.
- Choose the pipelines that exercise the changed code. When the change fixes a spec that used to fail, add the reproducing spec to the new side only, as the skill describes.
- A transformer diff that renames a streaming flow or a target, or puts a table in front of an existing flow, for a spec that worked on the base is a state break even before the workspace phases run. Added, removed, or renamed views are not. Send it back to `oss-implement`, or to the reversal decision gate in `oss-sdlc` when the break is intended.
- A failed normal refresh or a lost checkpoint is a diff-caused failure unless the baseline check below shows otherwise.

## Fix loop and baseline check on `origin/main`

On failure, check first whether the failure is in paths touched by the diff:

- **Diff-caused:** hand the failing output to `oss-implement`, run `oss-critic` on the fix, re-run the failed tier, and repeat. Allow at most 2 fix rounds. After that, stop and report the failures. Do not open a pull request.
- **Suspected pre-existing on `main`:** never declare a test or sample failure "unrelated" by inspection alone. Reproduce the exact failing command or sample run sequence on a clean `origin/main` worktree first (redeploying the framework bundle from `origin/main` before a sample baseline, and redeploying the branch framework bundle again afterwards if the branch needs another run).
  - If `origin/main` **passes**, the branch introduced or exposed the failure: treat it as diff-caused above.
  - If `origin/main` **fails with the same root cause** (or exhibits the same intermittent defect with log evidence), stop and report both run IDs and root-cause evidence to the human, and ask whether to proceed with the pre-existing failure noted in the evidence block and draft a separate issue. Never silently waive a failing tier.

## Output: evidence block

This block goes into the pull request test plan.

```markdown
## Verification evidence
- Diff: <N> files, tiers selected: <list>
- Unit: `pytest ...`: pass/fail (<count> passed)
- Integration: `pytest ...`: pass/fail/not run (<reason>)
- Validate samples: `python scripts/validate_dataflows.py ...`: pass/fail/not run
- Docs spelling and HTML: pass/fail/not run (<reason>)
- Sample end-to-end: pass (standard `--runs 1` | risky `--runs 4`, <run URL or ID>) | fail | not run (<reason>)
- Upgrade test (no full refresh): pass (<pipelines>, base <sha>, transformer diff <N> changed specs) | fail (<what broke>) | not run (<reason>)
- Fix rounds: <0-2>
```
