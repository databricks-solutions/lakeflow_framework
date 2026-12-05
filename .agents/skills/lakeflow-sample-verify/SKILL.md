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

This skill needs a workspace. Runtime configuration (profile, host, catalog, user, maintainer account) comes from `.cursor/local/factory.md`, which is gitignored. Start from [.cursor/local/factory.example.md](../../../.cursor/local/factory.example.md). If the file does not exist, stop and report "sample end-to-end: not run (no local workspace config)". Do not guess values, and do not write them into any tracked file.

## Hard gates

- Confirm the profile, host, catalog, and `logical_env` suffix from the local config before deploying.
- If the CLI profile is not valid, stop and ask the human to re-authenticate. Do not invent credentials.
- Never destroy anything except the sample bundles and schemas created with this run's `logical_env` suffix.
- Leave sample files uncommitted unless the user asks to commit.
- Use `BUNDLE_AUTO_APPROVE=1` only after the parameters are confirmed.

## Framework redeploy first

Sample bundles load framework code from the deployed workspace path, not from the local checkout. Whenever `src/lakeflow_framework/` changed, redeploy the framework before any sample deploy or run. Skipping this is a common false negative, where samples run old code while local tests pass.

```bash
# from the repository root
BUNDLE_AUTO_APPROVE=1 databricks bundle deploy -t dev --profile <profile>
```

## Full end-to-end

Use for runtime changes that affect many pipelines.

```bash
cd samples
BUNDLE_AUTO_APPROVE=1 ./deploy_and_test.sh \
  -u <user> -h <host> -p <profile> -c 1 -l <logical_env> \
  --catalog <catalog> --schema_namespace lakeflow_samples \
  --runs 4
```

This deploys both sample bundles, runs the feature job, and runs the pattern jobs in sequence. Schemas created:

| Bundle | Schema pattern |
|--------|----------------|
| feature | `{schema_namespace}_feature{logical_env}` |
| pattern bronze, silver, gold | `{schema_namespace}_{bronze\|silver\|gold}{logical_env}` |

## Narrow proof

Use when one template or pipeline is the subject of the change.

1. Prove the behaviour locally first with unit tests.
2. Redeploy the framework.
3. Deploy only the feature samples: `./samples/deploy_feature_samples.sh -u <user> -h <host> -p <profile> -c 1 -l <logical_env> --catalog <catalog> --schema_namespace lakeflow_samples`
4. Run one task from the feature job: `databricks bundle run feature_samples_run_job -t dev --profile <profile> --only <tasks>`
5. Check the expected tables with SQL.

## Bundle variables

The `deploy_*` scripts set `BUNDLE_VAR_*` values for deployment. A new shell needs them again before `bundle run`. `deploy_and_test.sh` handles this. For manual runs, set at least `logical_env`, `catalog`, `schema`, `schema_namespace`, `framework_source_path`, and `workspace_host`. Pattern bundles also need `bronze_schema`, `silver_schema`, and `gold_schema`.

## Stop output

```markdown
## Sample verify result
- Framework deploy: OK/FAIL
- Feature samples deploy: OK/FAIL (`logical_env=...`)
- Feature job: <url> SUCCESS/FAIL
- Pattern samples deploy: OK/FAIL
- Pattern runs: 1..N SUCCESS/FAIL with URLs
- Cleanup: destroyed run-scoped bundles and schemas | left in place (<reason>)
- Uncommitted: <paths>
```
