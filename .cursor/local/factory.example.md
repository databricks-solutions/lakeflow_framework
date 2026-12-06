# Factory local config (example)

Copy this file to `.cursor/local/factory.md` and fill in your values. The `.cursor/local/` directory is gitignored, so your real values never get committed.

Read by `lakeflow-sample-verify` and `oss-release`. If the file does not exist, sample end-to-end verification is skipped and reported as "not run".

```yaml
databricks_profile: <your CLI profile name>
databricks_host: https://<your-workspace>.cloud.databricks.com
catalog: main
schema_namespace: lakeflow_samples
compute: serverless # passed as -c 1 to the deploy scripts
workspace_user: <your workspace username>
logical_env_suffix: <short unique suffix per run, for example _run1>
github_maintainer_account: <gh account with write access, used for releases>
```
