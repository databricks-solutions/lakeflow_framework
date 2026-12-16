# Bundle and Configuration Reference

How to lay out, configure, and deploy a Lakeflow Framework pipeline bundle. Use it after writing specs, or when the user asks about deployment, substitutions, secrets, logging, or framework settings.

## Two bundles

| Bundle | Owner | Deployed |
|--------|-------|----------|
| Framework bundle (`lakeflow_framework`) | Platform team | Once per workspace and environment |
| Pipeline bundle (your project) | Data team | Each time specs change |

The pipeline bundle points at the deployed framework through `framework_source_path`. Deploy the framework first (`databricks bundle deploy -t <target>` from the framework repository).

## Pipeline bundle layout

```text
my_pipeline/
├── databricks.yml
├── resources/
│   └── my_pipeline.yml
└── src/
    ├── dataflows/
    │   └── <group>/                 # one folder per data_flow_group
    │       ├── dataflowspec/        # *_main.json or *_main.yaml
    │       ├── schemas/             # StructType JSON or DDL
    │       ├── expectations/        # data quality expectations
    │       └── dml/                 # optional .sql files
    ├── templates/                   # reusable template definitions (optional)
    ├── python/                      # reusable Python modules (optional)
    └── pipeline_configs/
        └── <env>_substitutions.json # tokens per environment
```

Spec paths are relative to their folder: `schema_path` to `schemas/`, `expectations_path` to `expectations/`, and `sql_path` to `dml/`. Reusable Python modules go in `src/python/` and are referenced with `python_module`. The validator only discovers specs under a `dataflows/` directory, so keep specs there.

A working example is in `examples/retail_pipeline/` in this skill.

## databricks.yml

```yaml
bundle:
  name: my_pipeline

include:
  - resources/*.yml

variables:
  catalog:
    description: Target Unity Catalog
    default: main
  schema:
    description: Target schema
    default: retail
  layer:
    description: Medallion layer
    default: bronze
  framework_source_path:
    description: Full workspace path to the deployed framework src folder
    default: /Workspace/Users/${workspace.current_user.userName}/.bundle/lakeflow_framework/dev/current/files/src

targets:
  dev:
    mode: development
    default: true
    workspace:
      host: https://<your-workspace>.cloud.databricks.com
      root_path: /Workspace/Users/${workspace.current_user.userName}/.bundle/${bundle.name}/${bundle.target}
  prod:
    mode: production
    workspace:
      host: https://<prod-workspace>.cloud.databricks.com
    variables:
      framework_source_path: /Workspace/Shared/.bundle/lakeflow_framework/prod/current/files/src
```

Keep workspace hosts and profile names out of tracked files when the repository is shared. Use CLI profiles or environment variables instead.

## Pipeline resource

`framework_source_path` already holds the full `/Workspace/...` path. Use it as is. Do not add a `/Workspace/` prefix in front of it. Doing so produces `/Workspace//Workspace/...` and the pipeline cannot find the framework.

```yaml
resources:
  pipelines:
    my_pipeline:
      name: my_pipeline
      channel: CURRENT
      serverless: true
      catalog: ${var.catalog}
      schema: ${var.schema}_${var.layer}
      libraries:
        - notebook:
            path: ${var.framework_source_path}/dlt_pipeline
      configuration:
        bundle.sourcePath: ${workspace.file_path}/src
        bundle.target: ${bundle.target}
        framework.sourcePath: ${var.framework_source_path}
        pipeline.layer: ${var.layer}
        pipeline.dataFlowGroupFilter: retail_bronze
```

To deploy several copies side by side, declare a variable such as `logical_env` (a free-form suffix, for example `_dev`) under `variables` in `databricks.yml`, and append `${var.logical_env}` to `name`. Referencing an undeclared variable fails `databricks bundle validate`.

The pipeline `schema` is the layer schema (`${var.schema}_${var.layer}`, the same value as the `{<layer>_schema}` token), so tables a spec writes without a `database`, such as fan-in staging tables, land in that layer.

Keep the pipeline `name` and the resource key distinct in your head: the key (`my_pipeline` above) is what `databricks bundle run` takes. The `name` is the display name in the workspace.

### Pipeline filters

Filters limit which dataflows a pipeline builds. Multiple values are comma-separated.

| Key | Filters by |
|-----|-----------|
| `pipeline.dataFlowGroupFilter` | `data_flow_group` |
| `pipeline.dataFlowIdFilter` | `data_flow_id` |
| `pipeline.flowGroupIdFilter` | Flow group id (legacy flow specs) |
| `pipeline.targetTableFilter` | Target table name |
| `pipeline.fileFilter` | Spec file path |

Each key goes directly under `configuration:`, at the same indent as `framework.sourcePath`.

## Substitutions

Tokens in specs (`{bronze_schema}`) are replaced from `src/pipeline_configs/<env>_substitutions.json`:

```json
{
    "tokens": {
        "bronze_schema": "main.retail_bronze",
        "silver_schema": "main.retail_silver",
        "gold_schema": "main.retail_gold",
        "landing_path": "/Volumes/main/retail/landing",
        "checkpoint_path": "/Volumes/main/retail/checkpoints"
    }
}
```

Use the same token names in every environment and change only the values. Pipeline substitutions override framework-level substitutions.

Default token naming (`snake_case`, overridable by user or existing bundle conventions):

- Layer schemas: `{bronze_schema}`, `{silver_schema}`, `{gold_schema}`
- Domain or external schemas: `{<domain>_schema}` or `{<source>_schema}` (for example `{crm_schema}`)
- Volume or storage paths: `{landing_path}`, `{checkpoint_path}`, `{<source>_path}`
- Token names must be identical across every `<env>_substitutions.json` file and never carry environment names.
- Environment isolation is typically driven by the catalog (or separate workspaces), not by suffixing schema names or volume paths. Only suffix schema names when multiple environments share a single catalog (for example in repository samples).
- Always reuse existing token names when adding specs to an existing bundle.

## Secrets

Reference a secret with `${secret.<alias>}`. The reference can be the whole value or part of a string:

```json
"reader_options": {
    "kafka.bootstrap.servers": "${secret.kafka_brokers}",
    "kafka.security.protocol": "SASL_SSL",
    "kafka.sasl.mechanism": "PLAIN",
    "kafka.sasl.jaas.config": "kafkashaded.org.apache.kafka.common.security.plain.PlainLoginModule required username=\"${secret.kafka_client_id}\" password=\"${secret.kafka_client_secret}\";"
}
```

Aliases are defined in the secrets configuration (see `docs/source/features/configuration/secrets-management.rst`). Spark-conf syntax `{{secrets/scope/key}}` is not interpolated inside spec `reader_options`.

## Logging

Set the log level in the pipeline `configuration`:

```yaml
configuration:
  logLevel: INFO
```

Levels: `DEBUG`, `INFO`, `WARN`, `ERROR`. The framework reads the key `logLevel` (`DLTPipelineSettingKeys.LOG_LEVEL`). Use that exact name.

## Framework settings

These keys tune the builder. Set them in framework configuration (`src/local/config/` for overrides, see `docs/source/features/configuration/framework-configuration.rst`).

| Key | Default | Effect |
|-----|---------|--------|
| `override_max_workers` | cores - 1 | Thread pool size for spec reading, template expansion, and validation. |
| `pipeline_builder_disable_threading` | `true` | Set `false` to enable parallel `DataFlow` creation. This is experimental, so leave it at the default unless you are troubleshooting. |

There is no `parallelization` block. Do not write one.

Mandatory table properties (applied to every table) live in the `mandatory_table_properties` section of the global config. Override them with sparse files in `src/local/config/`. They are not set per pipeline.

## Operational metadata

Operational metadata columns are on by default. Turn them off for a whole dataflow with `features` (nodespec):

```json
"features": { "operationalMetadataEnabled": false }
```

Turn them off for one table with `config_flags` on the target node:

```json
"config_flags": ["disable_operational_metadata"]
```

## Deploy and run

```bash
# Framework (once per environment)
cd lakeflow_framework
databricks bundle deploy -t dev

# Pipeline bundle
cd my_pipeline
databricks bundle validate -t dev
databricks bundle deploy -t dev
databricks bundle run -t dev <resource_key>
databricks bundle destroy -t dev   # cleanup only
```

Use `scripts/deploy_pipeline_bundle.sh` to validate, deploy, and optionally run in one step. It takes the resource key from the pipeline resource file, which is the value `bundle run` needs.

Check the spec before deploying. Run the validator on the bundle's `src/dataflows` folder (see `SKILL.md`, Step 6).

## Versioning

Pin the framework version with the `framework_source_path` variable, for example `.../lakeflow_framework/<env>/<version>/files/src`. Keep the version in one place (`databricks.yml`) so a framework upgrade is a single change.
