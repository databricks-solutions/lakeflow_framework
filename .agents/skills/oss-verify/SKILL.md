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

Install dependencies from the lockfiles in `requirements-dev.lock` (and `requirements-docs.lock` for docs) when the environment is not ready. If installation is not possible, report the tier as "not run" with the reason. Do not mark it passed.

Environment notes:

- `yapf`, `ruff`, and `bandit` are not in the dev requirements. If they are not installed, report them as "not run".
- Sandboxed agent shells can crash when importing numpy or pyspark (exit 139). Re-run the tier outside the sandbox before reporting a failure.
- For docs, install `requirements-docs.txt` into a throwaway virtual environment in a gitignored path. Compare the HTML warning count from a clean build (`rm -rf docs/build`), because an incremental build reports only the files that changed. The base sits at the limit of 19, so any new warning fails.

## Sample end-to-end

Follow the `lakeflow-sample-verify` skill. It reads the sample group from the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)), requires a framework redeploy before sample deployment, and refreshes the fixed `logical_env` environment first. It destroys sample bundles only at its escalation step, and drops schemas only with the contributor's confirmation.

## Fix loop

On failure, hand the failing output to `oss-implement`, re-run the failed tier, and repeat. Allow at most 2 fix rounds. After that, stop and report the failures. Do not open a pull request.

## Output: evidence block

This block goes into the pull request test plan.

```markdown
## Verification evidence
- Diff: <N> files, tiers selected: <list>
- Unit: `pytest ...`: pass/fail (<count> passed)
- Integration: `pytest ...`: pass/fail/not run (<reason>)
- Validate samples: `python scripts/validate_dataflows.py ...`: pass/fail/not run
- Docs spelling and HTML: pass/fail/not run (<reason>)
- Sample end-to-end: pass (<run URL or ID>) | fail | not run (<reason>)
- Fix rounds: <0-2>
```
