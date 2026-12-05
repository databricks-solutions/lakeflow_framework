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

Use `git diff --name-only origin/main...HEAD` to decide. Follow the table in [AGENTS.md](../../../AGENTS.md).

| Diff touches | Run |
|--------------|-----|
| Always | Unit: `pytest tests/ -m "not integration and not spark" -q` |
| `src/`, schemas, or `samples/` | Integration: `pytest tests/ -m integration -q`. Validate each affected bundle with `python scripts/validate_dataflows.py <path>` |
| `docs/` | `bash scripts/ci/docs_spelling_check.sh` and `bash scripts/ci/docs_html_check.sh 19` |
| Runtime behaviour in `src/lakeflow_framework/` | Sample end-to-end, only if `.cursor/local/factory.md` exists. Otherwise record "sample end-to-end: not run" |

Install dependencies from the lockfiles in `requirements-dev.lock` (and `requirements-docs.lock` for docs) when the environment is not ready. If installation is not possible, report the tier as "not run" with the reason. Do not mark it passed.

## Sample end-to-end

Only when `.cursor/local/factory.md` exists. Follow the `lakeflow-sample-verify` skill. It requires a framework redeploy before sample deployment, and it destroys only the sample bundles and schemas created with this run's `logical_env` suffix.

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
