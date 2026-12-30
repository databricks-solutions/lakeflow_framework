---
name: framework-non-breaking-upgrade-verify
description: >-
  Proves that a Lakeflow Framework change is a non-breaking upgrade for pipelines that are
  already running: runs the relevant sample pipelines on the base framework,
  upgrades the framework in place, then runs a normal refresh (not a full
  refresh) and checks that every pipeline continued from its existing state.
  Use for any runtime change in src/lakeflow_framework/, or when the user asks
  whether a change breaks lineage, checkpoints, or needs a full refresh.
---

# Framework non-breaking upgrade verify

A fresh deploy and unit tests cannot show whether a running pipeline survives an upgrade. A renamed streaming flow, a changed target, or a table inserted in front of an existing flow can reset a checkpoint or fail a normal refresh while a clean install still looks fine. This skill proves [pipeline state compatibility](../../../AGENTS.md#pipeline-state-compatibility) with a real upgrade.

## What breaks state

Treat each of these as breaking until the upgrade test passes. For a spec the user did not change, the framework change must not:

- rename a streaming flow, including derived names such as `f_<view>` and `f_<view>_<n>`. The checkpoint is keyed by flow name, so an append target silently gets its whole source again as duplicates. Materialized view flow names are safe to change, because the framework creates a materialized view by its table name.
- change the table an existing streaming flow reads, including inserting a table (staging table or target) between an existing source and target. The next run fails with `DIFFERENT_DELTA_TABLE_READ_BY_STREAMING_SOURCE`.
- rename a target table, change its type (streaming table or materialized view), or change the database it is qualified with
- change an existing flow's flow type (append, merge, apply changes), or its CDC keys, sequence column, or SCD type
- change the stateful operations in an existing streaming flow's query (aggregations, `dropDuplicates`, watermarks, stream-stream joins)

Safe with a normal refresh:

- adding, removing, or renaming a temporary view, including inserting a view or a transformation between an existing source and target, as long as each streaming flow keeps its name and reads the same tables. A view is inlined into each flow's query and holds no state. In a nodespec spec, check that the derived flow name (`f_<input>`) does not change. Pin it with `{ "view": ..., "flow": ... }` if the target's input changes.
- adding or removing data quality on a target. New rows follow the new rules. Adding table quarantine backfills the quarantine table with historical failing rows from the whole source.
- new datasets and flows with new names. A spec that failed on the base framework has no running state, so its names may change.

## Isolation

The test never touches the contributor's normal sample deployment:

- framework: `.bundle/lakeflow_framework/dev/upgrade<logical_env>` (bundle `version` variable)
- samples bundle: renamed to `feature_samples_upg<logical_env>`, with its own bundle root and state
- data: schema `<schema_namespace>_feature<logical_env>_upg`
- code: two git worktrees outside the repository, `../lff_upgrade_base` (base) and `../lff_upgrade_new` (change). Edits are made only in those copies and never committed.
- local state: `scratch/upgrade_test/` (gitignored)

The names derive from the fixed `logical_env`. Do not generate other suffixes. Only one upgrade test may run per `logical_env` at a time.

## Setup

1. Read the sample group from the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)). Validate it with Setup steps 2 and 3 of `lakeflow-sample-verify`. If the contributor declined the sample group, record "upgrade test: not run (declined)" and stop.
2. Export `PROFILE`, `CATALOG`, `SCHEMA_NAMESPACE`, and `LOGICAL_ENV` from the settings. The script derives the host and user from the profile.
3. Run `bash .agents/skills/framework-non-breaking-upgrade-verify/scripts/run_upgrade_test.sh setup`. It creates a Databricks Connect virtual environment under `scratch/upgrade_test/` and runs SQL on serverless compute. Do not borrow a SQL warehouse. `uv` and git 2.35 or later must be installed. `databricks-connect` is pinned in the script, separately from the repo lockfile, because the repo's `pyspark` conflicts with it. Set `UV_INDEX_URL` if your network needs a package proxy.
4. If the upgrade schema or bundle already exists from an earlier run, list them and ask the contributor before removing them (see Clean up). A rerun in a used schema fails on the base framework itself, because table migration keeps checkpoint state in the schema volume.

## Steps

Run the phases in order. Each workspace phase is long, so run it in the background and watch the log.

1. **`prepare`.** Creates or resets both worktrees. The new side is `HEAD` plus uncommitted changes, or `NEW_REF` when set. If `git log HEAD..origin/main` is not empty, rebase first, otherwise the new side silently drops what landed on main.
2. **Local check: transformer output (no workspace).** Compare the generated specs on the base and on the change:
   ```bash
   S=.agents/skills/framework-non-breaking-upgrade-verify/scripts
   python $S/snap.py ../lff_upgrade_base/src samples scratch/upgrade_test/before.json
   python $S/snap.py ../lff_upgrade_new/src ../lff_upgrade_new/samples scratch/upgrade_test/after.json
   python -c "import json;b=json.load(open('scratch/upgrade_test/before.json'));a=json.load(open('scratch/upgrade_test/after.json'));print([p for p in b if b[p]!=a[p]])"
   ```
   Every changed spec must be explained by the change. In a spec that worked on the base, a changed streaming flow name, a changed target, or a table inserted in front of an existing flow is a state break (see What breaks state). Added, removed, or renamed views are not. `snap.py` covers nodespec specs only. For other spec types, compare that transformer's output too.
3. **Choose the pipelines.** Set `PIPELINES` to the resource keys relevant to the change. The default is every pipeline in `feature_samples_run_job` except Kafka, which needs a broker. When the change affects a spec type no feature pipeline uses, add a reproducing spec to an existing feature pipeline's group in the new worktree (see Fixes for specs that used to fail).
4. **Feature-specific checks.** Write a checks file in `scratch/upgrade_test/checks.json` and set `CHECKS` to its path. Each entry is a SQL assertion. `verify.py` documents the format. Keep it to what the change must prove, for example row counts of a new target or the inserted rows reaching it.
5. **`base`.** Deploys the base framework and samples, runs `feature_samples_run_job`, saves pipeline IDs and row counts. In a new namespace the samples deploy log must say `N created`. `N changed` means cached bundle state retargeted an earlier deployment. Confirm every job task is `SUCCESS` with `databricks jobs get-run <run_id>`, not only the job.
6. **`upgrade`.** Deploys the changed framework to the same version path, and the samples to the same bundle. Confirm the workspace copy has the new code, for example `databricks workspace export <path>/files/src/<file> | grep <new symbol>`. The samples deploy must update the existing pipelines (`changed` or `unchanged`), not create new ones for them.
7. **`refresh`.** Records each pipeline's latest update as the base update, inserts two rows into `src_customer`, then starts a normal refresh (`full_refresh: false`) of each selected pipeline and waits, up to 90 minutes.
8. **`verify`.** Counts rows again and runs the generic and feature-specific checks.

## Pass criteria

- Every selected pipeline completes a normal refresh with `full_refresh=False`.
- Every streaming flow that the base update defined, read from the pipeline event log, still exists under the same name, writes to the same table with the same flow type, and reads the same tables, followed through any views. Every base table is still defined. Any difference fails.
- An added, removed, or changed view is a `WARN` that says what happens to the data (checkpoints kept, only new rows follow the change, a dropped column stays null for new rows), not a failure, because views hold no state. Read every `WARN` and confirm it matches the intent of the change. New streaming flows are `INFO`: they start from the beginning of their source.
- Every table from the base run still exists, and none lost rows.
- When `feature_samples_pipeline_general` is refreshed, `tgt_append_view_flow` grew by exactly the 2 inserted rows, so that append stream resumed from its checkpoint. A reset would re-append everything.
- The feature-specific checks pass.

A pass means the change does not break SDP state or lineage for the tested pipelines. On a failure, `scratch/upgrade_test/state/refresh_results.json` holds each pipeline's update ID and error events.

## Fixes for specs that used to fail

A spec that fails on the base framework cannot run in the base phase, because it would fail the whole job. Instead:

- Add the reproducing specs to the new worktree only, after `prepare`, because `prepare` runs `git clean`. Use an existing feature pipeline's group, `{feature_schema}` for any database, and a unique view prefix so names do not clash. Validate them with `python scripts/validate_dataflows.py <file>`.
- Check in `checks.json` that their tables exist after the normal refresh, with the expected rows. The generic checks still prove the existing pipelines were not affected.
- Confirm that the specs really reproduce the bug: deploy them once against the base framework and expect the original error. Otherwise the test proves nothing.

## Failures that are not the change

Intermittent SDP errors such as `NoSuchElementException: key not found`, a `NullPointerException` or `LinkedHashMap` error in `createTable`, or `TABLE_OR_VIEW_NOT_FOUND` for a view the framework defines, can come from parallel dataflow creation. Retry the failed pipeline first. If it fails again, set `"pipeline_builder_disable_threading": true` in the new worktree's `samples/feature_samples/src/pipeline_configs/global.json`, run `upgrade`, and refresh only that pipeline with `refresh.py`, so no extra rows are inserted. Report a pass with threading off as a separate issue. Never mark a failed tier as passed.

## Hard gates

- Never deploy the upgrade test into the contributor's normal sample namespace or framework path.
- Never run a full refresh in this test. A full refresh hides exactly what the test exists to find.
- Never commit worktree edits or anything under `scratch/upgrade_test/`.
- Destroy bundles, drop schemas, or delete workspace paths only after the contributor confirms.

## Clean up (ask first)

Report what was created, and offer to remove it:

- samples bundle: from `../lff_upgrade_new/samples/feature_samples`, with the bundle variables from `bundle_env` exported and the resource YAMLs copied into `scratch/resources/`, run `databricks bundle destroy -t dev --profile <profile>`
- schema: `DROP SCHEMA <catalog>.<schema_namespace>_feature<logical_env>_upg CASCADE`
- framework copy: `databricks workspace delete --recursive /Workspace/Users/<user>/.bundle/lakeflow_framework/dev/upgrade<logical_env>`
- worktrees: `git worktree remove ../lff_upgrade_base` and `git worktree remove ../lff_upgrade_new`

## Output

```markdown
## Upgrade verify result
- Base: <ref and sha>; change: <ref and sha, or HEAD + uncommitted>
- Transformer diff: 0 changed specs | <N> changed, explained by <reason>
- Pipelines: <keys>
- Base run: <job run ID> SUCCESS/FAIL
- Normal refresh: <pipeline>: COMPLETED/FAILED (full_refresh=False), one line each
- Tables: <N> kept, none lost rows | <list>
- Checkpoint resume (`tgt_append_view_flow` +2): PASS/FAIL
- Feature checks: PASS/FAIL (<names>)
- Result: no state break | state break (<what>)
- Created resources: <list>, cleaned up: yes/no
```
