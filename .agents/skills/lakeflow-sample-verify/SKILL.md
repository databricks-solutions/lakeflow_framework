---
name: lakeflow-sample-verify
description: >-
  Deploys and runs Lakeflow Framework samples end-to-end on Databricks after a
  framework change, with a mandatory framework redeploy first. Covers
  feature_samples and pattern_samples and narrow single-pipeline proofs. Use
  when a change needs sample end-to-end verification, or the user asks to
  deploy or test samples on a workspace.
---

# Lakeflow sample verify

Prove a framework change on a Databricks workspace by redeploying the framework, then deploying and running the samples.

This skill needs the sample group of the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)): `databricks_profile`, `catalog`, `schema_namespace`, `compute`, and `logical_env`. When this skill runs inside the pipeline, the group was already collected and validated at the settings prerequisite in `oss-sdlc`, so read it and do not ask again. When it runs on its own and the group is missing, ask for it and write it to the settings file. If the contributor declines, stop and report "sample end-to-end: not run (declined)". Re-validate in Setup step 2 if a value may have changed since.

## Setup

1. Check the CLI and list the profiles. Run `bash .agents/skills/lakeflow-sample-verify/scripts/list_profiles.sh`.
   - Exit 1: the Databricks CLI is not installed. Stop and tell the contributor to install it. The script prints the link. Do not install it yourself.
   - Exit 2: there is no config file or no profile in it. Tell the contributor to run `databricks auth login --host <workspace-url> --profile <name>`, then run the script again.
   - Exit 0: show the numbered list of profile names and URLs and ask the contributor to pick one. Use the question tool when it is available. If `databricks_profile` is already saved and appears in the list, ask only to confirm it. Save the choice as `databricks_profile`.
   - Never read or print `~/.databrickscfg` yourself. The script prints names and URLs only.
2. Read the sample group. Validate it before any deploy:
   - `compute` is `serverless`. The deploy scripts take it as `-c 1`. Reject any other value until a cluster option is supported.
   - `logical_env` matches `^_[a-z0-9_]+$`.
   - `databricks auth describe -p <profile>` succeeds. If it fails, stop and ask the human to re-authenticate. Do not invent credentials.
   - `databricks catalogs get <catalog> -p <profile>` succeeds.
3. Derive the host and user from the profile, not from the settings file: `databricks auth describe -p <profile>` gives the host, and `databricks current-user me -p <profile>` gives the user.
4. Confirm the values with the contributor only if they were just entered or changed.

## Hard gates

- The sample group is the only source of workspace values. Never write them into a tracked file.
- Only one run may use a given `logical_env` at a time.
- Destroy only the sample bundles under the configured `logical_env`, and only at step 2 of the stale-state ladder. Never use wildcards.
- Leave sample files uncommitted unless the user asks to commit.
- Use `BUNDLE_AUTO_APPROVE=1` only after the parameters are confirmed.

## Stale-state ladder

The `logical_env` is fixed, so each run reuses the previous run's environment. Use the first step that works.

1. **Redeploy and full refresh (default).** Redeploy the framework and the samples, then run the jobs with a full refresh. This rebuilds the tables and keeps the schemas and pipelines.
2. **Destroy and redeploy the sample bundles.** Only when step 1 fails with a bundle state error, a renamed resource, or a pipeline that cannot update. Destroy both sample bundles for this `logical_env`, then deploy again.
3. **Drop schemas.** Only when step 2 fails. Name each schema explicitly as `{schema_namespace}_feature{logical_env}`, `{schema_namespace}_bronze{logical_env}`, `{schema_namespace}_silver{logical_env}`, or `{schema_namespace}_gold{logical_env}`, list them, and ask the contributor to confirm before dropping any.

Record the step used in the stop output.

## Framework redeploy first

Sample bundles load framework code from the deployed workspace path, not from the local checkout. Whenever `src/lakeflow_framework/` changed, redeploy the framework before any sample deploy or run. Skipping this is a common false negative, where samples run old code while local tests pass.

```bash
# from the repository root
BUNDLE_AUTO_APPROVE=1 databricks bundle deploy -t dev --profile <profile>
```

## End-to-end runs (standard vs risky)

Every pipeline end-to-end verification runs `feature_samples` (`feature_samples_run_job`) and at least Day 1 of `pattern_samples` (`pattern_samples_run_1_job`):

- **Standard (`--runs 1`, default):** `feature_samples` + Day 1 `pattern_samples` (initial load and schema initialization).
- **Risky (`--runs 4`):** `feature_samples` + all 4 `pattern_samples` runs (Day 1 initial load, Day 2/3 incremental updates, deletes, and snapshot overwrites, Day 4 re-activation). Required when the diff or issue touches CDC/SCD (`cdc.py`, `flows/merge.py`), snapshot CDC (`cdc_snapshot.py`), stateful or multi-source streaming (`sources/delta_join.py`, `sources/delta.py`, `sources/cloud_files.py`), schema evolution (`schema.py`, `_ddl_parsing.py`), core orchestration or the spec engine (`dlt_pipeline_builder.py`, `dataflow/dataflow.py`, `dataflow/flow_group.py`, `dataflow_spec_builder/`), or when requested by the contributor.

```bash
cd samples
BUNDLE_AUTO_APPROVE=1 ./deploy_and_test.sh \
  -u <user> -h <host> -p <profile> -c 1 -l <logical_env> \
  --catalog <catalog> --schema_namespace <schema_namespace> \
  --runs <1|4>
```

This deploys both sample bundles, runs the feature job, and runs the selected `pattern_samples` jobs in sequence. Schemas created:

| Bundle | Schema pattern |
|--------|----------------|
| feature | `{schema_namespace}_feature{logical_env}` |
| pattern bronze, silver, gold | `{schema_namespace}_{bronze\|silver\|gold}{logical_env}` |

For a refresh of an existing environment (step 1 of the ladder), run the jobs with a full refresh, for example `databricks bundle run feature_samples_run_job -t dev --profile <profile> --full-refresh-all`. Check that the flag applies to the job before you rely on it, and record the result in the evidence.

## Baseline verification on `origin/main`

When a sample run fails and root-cause inspection of the pipeline event logs suggests a pre-existing defect on `main` rather than the branch diff, prove it empirically before reporting it as unrelated:

1. Create or reuse a clean detached worktree at `origin/main` outside the main checkout.
2. Redeploy the framework bundle from that `origin/main` worktree (`databricks bundle deploy -t dev --profile <profile>`).
3. Deploy the samples and run the same sequence up through the failing job (for example `--runs 4` when Pattern Run 3 failed) so incremental state matches.
4. Inspect the pipeline event logs on the baseline run and compare the exception or failure mode against the branch run.
5. Record the baseline run IDs and outcome in the stop output. If the branch later needs another sample run, redeploy the framework bundle from the branch worktree first.

## Narrow proof (standalone / debugging only)

Use during local development or debugging to iterate quickly on a single template or pipeline. Inside `oss-sdlc`, a narrow proof does not replace the standard (`--runs 1`) or risky (`--runs 4`) end-to-end run above.

1. Prove the behaviour locally first with unit tests.
2. Redeploy the framework.
3. Deploy only the feature samples: `./samples/deploy_feature_samples.sh -u <user> -h <host> -p <profile> -c 1 -l <logical_env> --catalog <catalog> --schema_namespace <schema_namespace>`
4. Run one task from the feature job: `databricks bundle run feature_samples_run_job -t dev --profile <profile> --only <tasks>`
5. Check the expected tables with SQL.

For a change to a pattern bundle only, deploy and run just that bundle:

```bash
./samples/deploy_pattern_samples.sh -u <user> -h <host> -p <profile> -c 1 -l <logical_env> \
  --catalog <catalog> --schema_namespace <schema_namespace>
# then from samples/pattern_samples, with BUNDLE_VAR_bronze/silver/gold_schema set
databricks bundle run pattern_samples_run_1_job -t dev --profile <profile>
```

## Minimal template sample

When a template fix needs its own proof, add the smallest sample that exercises it:

- One template parameter with a typed, non-empty default. This is the case under test.
- Two `parameter_sets`: one that omits the parameter (uses the default) and one that overrides it with an observable difference.
- Read from an existing staging table such as `src_customer` rather than adding seed data.
- Keep schemas optional when Delta can infer them.

Put the template under `samples/feature_samples/src/templates/` and the dataflow spec under `samples/feature_samples/src/dataflows/template_samples/dataflowspec/`.

## DDL and schemaPath notes

- Targets and schema-on-read sources accept both `.json` and `.ddl` schema files.
- The feature samples include a DDL schema case (`ddl_schema_main.json` with `feature_ddl_schema.ddl`) that exercises target DDL.
- A schema left by a broken DDL run is handled by the stale-state ladder. Refresh first. Destroy only if the refresh fails.

## Compute

Compute is serverless (`-c 1`). The `compute` setting is validated to that value in Setup.

## Bundle variables

The `deploy_*` scripts set `BUNDLE_VAR_*` values for deployment. A new shell needs them again before `bundle run`. `deploy_and_test.sh` handles this. For manual runs, set at least `logical_env`, `catalog`, `schema`, `schema_namespace`, `framework_source_path`, and `workspace_host`. Pattern bundles also need `bronze_schema`, `silver_schema`, and `gold_schema`.

## Stop output

```markdown
## Sample verify result
- Scope: standard (`--runs 1`) | risky (`--runs 4`, <reason>)
- Framework deploy: OK/FAIL
- Feature samples deploy: OK/FAIL (`logical_env=...`)
- Feature job: <url> SUCCESS/FAIL
- Pattern samples deploy: OK/FAIL
- Pattern runs: 1..N SUCCESS/FAIL with URLs
- Baseline on `origin/main` (if run): N/A | reproduced (<run IDs>, <root cause>) | passed on `origin/main` (branch regression)
- Stale-state step: 1 refresh | 2 destroy and redeploy | 3 drop schemas (<reason>)
- Uncommitted: <paths>
```
