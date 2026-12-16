---
name: dataflow-spec-builder
description: "Builds Lakeflow Framework pipelines from natural language, requirements docs, or technical system specs: nodespec dataflow specs (JSON or YAML), schemas, data quality expectations, substitutions, templates, pipeline resource YAML, and databricks.yml. Outputs specs only, adds to an existing bundle, or creates a new bundle. Use when the user says Lakeflow Framework, LFF, nodespec, dataflow spec, or the metadata-driven framework from databricks-solutions/lakeflow_framework, or asks to build, create, scaffold, or validate a pipeline bundle with it. Covers CDC SCD1/2, data quality and quarantine, multi-source fan-in, stream-static joins, materialized views, snapshot CDC, table migration, and DABs deployment. Do not use for native Spark Declarative Pipelines (@dp.table, @dlt.table, CREATE STREAMING TABLE) or for pipelines written directly as code."
---

# Lakeflow Framework Dataflow Spec Builder

Build metadata-driven pipelines for the [Lakeflow Framework](https://github.com/databricks-solutions/lakeflow_framework). You write **dataflow specs**, which are declarative JSON or YAML files, and the framework builds the Spark Declarative Pipeline (SDP) at runtime. You do not write pipeline code.

Specs use the **nodespec** format by default. A nodespec spec is a graph of three node types that chain together: `source` (where data comes from), `transformation` (how it is reshaped), and `target` (where it lands, with that table's CDC, quality, and table settings). The legacy `standard`, `flow`, and `materialized_view` formats are deprecated, but the skill can still generate, edit, or migrate them when the user explicitly asks for a legacy format. See `references/legacy-specs.md`.

## When to use

- The user asks for a Lakeflow Framework pipeline, a dataflow spec, a nodespec spec, or a metadata-driven pipeline bundle.
- The user wants CDC, data quality, quarantine, snapshots, stream-static joins, multi-source ingestion, or materialized views expressed as configuration.
- The user wants to validate, fix, or deploy an existing framework pipeline bundle.

## When not to use

- The user wants native SDP or DLT code (`@dp.table`, `@dlt.table`, `CREATE STREAMING TABLE`). That is not this framework.
- The user wants a one-off notebook or job with no declarative spec.

## Output modes

Determine which mode the user wants (infer from context or ask if unclear):

- **Specs only:** write `*_main.json` (or `.yaml`), schemas, and expectations. Do not create `databricks.yml` or `resources/`.
- **Existing bundle:** inspect the repository first (`databricks.yml`, `resources/*.yml`, `src/pipeline_configs/*_substitutions.json`, and existing `src/dataflows/`). Reuse its substitution tokens, group layout, and naming conventions.
- **New bundle:** write `databricks.yml`, `resources/<name>.yml`, `src/pipeline_configs/*_substitutions.json`, and the specs.

## Inputs

Ask only for what you cannot infer from the prompt, an attached requirements/technical spec, or an existing bundle. Use these defaults otherwise.

| Input | Default | Notes |
|-------|---------|-------|
| Sources and targets | Required | From prompt, requirements doc, or technical spec |
| Output mode | Infer | Specs only, existing bundle, or new bundle |
| Naming standards | Defaults below | Override with user-supplied standards or existing bundle conventions |
| Pattern | Infer | See `references/patterns.md` |
| `catalog`, `schema` | Required for new bundle / deploy | Unity Catalog location |
| `layer` | From the pattern | `bronze`, `silver`, or `gold` (scaffold default: `bronze`) |
| `environments` | `dev,test,prod` | Comma-separated, first is the default target |
| `framework_source_path` | `/Workspace/Users/${var.owner}/.bundle/lakeflow_framework/<env>/current/files/src` | Full path to the deployed framework `src` folder |
| Spec format | `json` | `yaml` also supported (for example by the user's team standard) |

## Naming standards

If the user supplies naming standards (in the prompt or a document) or the target is an existing bundle, follow those. Otherwise apply these `snake_case` defaults and state them in your reply:

| Artifact | Default | Example |
|----------|---------|---------|
| `data_flow_group` | `<domain>_<layer>` | `retail_bronze` |
| `data_flow_id` | `<entity>_<layer>` | `customers_bronze` |
| Spec filename | `<entity>_<layer>_main.<ext>` | `customers_bronze_main.json` |
| Source node | `v_<source_name>` | `v_customers` |
| Transformation node | `v_<entity>_<step>` | `v_orders_clean` |
| Target node | `target_<target_table>` | `target_customers_bronze` |
| Schema / DQE files | `<entity>_schema.json`, `<entity>_dqe.json` | `customers_schema.json` |
| Layer schema tokens | `{bronze_schema}`, `{silver_schema}`, `{gold_schema}` | `main.retail_bronze` |
| Domain / external schema tokens | `{<domain>_schema}` or `{<source>_schema}` | `{crm_schema}` |
| Volume / path tokens | `{landing_path}`, `{checkpoint_path}`, `{<source>_path}` | `/Volumes/main/retail/landing` |

## Workflow

1. **Intake requirements.** From the prompt, requirements doc, technical spec, or a live Unity Catalog schema, extract sources (type, format/table, mode), keys and sequence columns, transformations, target tables (layer, SCD type, deletes), DQ rules, and quarantine. If the user points at a live catalog or schema, **ask for confirmation first** (including which workspace, profile, or SQL warehouse to use) before running any query. Flag gaps or ambiguities instead of inventing columns or business keys.
2. **Pick the pattern.** Match each flow to a pattern in `references/patterns.md`. Use the smallest shape that does the job.
3. **Write nodespec specs.** One file per target table in `src/dataflows/<group>/dataflowspec/<name>_main.json` (or `.yaml`). For field details, load `references/nodespec-reference.md`.
4. **Write schemas and expectations.** Schemas go in `src/dataflows/<group>/schemas/` (StructType JSON or DDL). Expectations go in `src/dataflows/<group>/expectations/`. Get real columns from the source in this order: (a) if source tables are reachable in a workspace and the user confirms querying it, read their schema with `DESCRIBE TABLE` through a SQL warehouse or the Databricks CLI and convert it to StructType JSON; (b) otherwise use the columns in the requirements or technical spec. Never query a workspace without asking first. In both cases, list any column, key, or sequence column that is not confirmed by the source as an assumption for the user to confirm. Never use placeholder columns.
5. **Write or update bundle files.** For a new bundle, run the scaffold script (see below), which writes `databricks.yml`, the pipeline resource, and the substitution files. Then set `workspace.host` for each target. For an existing bundle, reuse its substitution tokens and group layout, and add new tokens only when needed. Load `references/bundle-and-config.md`.
6. **Validate before deploying.** Run `python scripts/validate_dataflows.py <path>/src/dataflows` from a framework repository checkout. It checks every spec against the framework's JSON schemas. If no checkout is available, ask the user for its path. If they have none, say that schema validation was not run. The framework validator does not yet check wiring or file references, so check these by hand: every target `sources` entry names a node in the same spec, and every `schema_path`, `expectations_path`, and `sql_path` file exists. Fix every failure before going on.
7. **Deploy (optional).** `databricks bundle validate -t <env>`, then `databricks bundle deploy -t <env>`, then `databricks bundle run -t <env> <resource_key>`. Or run `scripts/deploy_pipeline_bundle.sh -b <bundle> -t <env> -r`.

## Scaffold a starting bundle

`scripts/scaffold_lakeflow_bundle.py` writes the fixed parts of a new bundle only. It does not write Data Flow Specs, schemas, or expectations. Those come from the requirements (workflow steps 1 to 4).

```bash
python scripts/scaffold_lakeflow_bundle.py \
  --name retail --catalog main --schema retail \
  --layer bronze --environments dev,test,prod \
  --workspace-host "https://<your-workspace>.cloud.databricks.com"
```

It writes:

- `databricks.yml`: bundle name, variables, and one target per environment (first is the default)
- `resources/<name>_pipeline.yml`: pipeline resource, filtered to the data flow group `<name>`
- `src/pipeline_configs/<env>_substitutions.json`: tokens for each environment

Options: `--framework-path` overrides the deployed framework `src` path for every target. The script refuses to overwrite an existing `databricks.yml`, and it does not contact Databricks. Pattern choice is in `references/patterns.md`.

## Minimal nodespec example

Ingest a Delta table with SCD Type 1 and nothing else:

```json
{
    "data_flow_id": "customers_bronze",
    "data_flow_group": "retail_bronze",
    "nodes": [
        {
            "name": "v_customers",
            "node_type": "source",
            "source_type": "delta",
            "config": { "mode": "stream", "database": "{bronze_schema}", "table": "customers_raw", "cdf_enabled": true }
        },
        {
            "name": "target_customers_bronze",
            "node_type": "target",
            "config": {
                "database": "{bronze_schema}",
                "table": "customers_bronze",
                "cdc_settings": { "keys": ["customer_id"], "sequence_by": "updated_at", "scd_type": "1" },
                "sources": ["v_customers"]
            }
        }
    ]
}
```

`data_flow_type` may be omitted (it defaults to `nodespec`). Add `"data_flow_type": "nodespec"` only if the team prefers to be explicit.

Validated example specs are in `examples/retail_pipeline/` (specs, schemas, expectations, and a template; no `databricks.yml` or resources). Use them as the reference for layout and for how the pieces fit: bronze ingestion with DQ and quarantine, silver fan-in with SCD2, a gold materialized view, and a template.

## Rules that prevent common mistakes

- **Use nodespec keys.** Nodespec is `snake_case`. Keep camelCase only for Spark option names (`cloudFiles.format`, `kafka.bootstrap.servers`) and for legacy specs.
- **Wire every node explicitly.** A target lists what feeds it in `sources`. A SQL transformation names its input inside the SQL (`FROM STREAM(v_customers)`). A Python transformation names its input in `config.source`.
- **Reference the view name, not just the node name.** A source or transformation becomes a view named after the node with a `v_` prefix added when the name does not already start with `v_` (`orders_clean` becomes `v_orders_clean`). Start node names with `v_` so SQL can use the node name as written.
- **Use `live.` only inside one pipeline.** `live.<table>` resolves only datasets of the same pipeline. With the scaffold, each data flow group is its own pipeline, so read tables from other pipelines as `{<layer>_schema}.<table>`.
- **Do not write an empty quarantine.** Omit `quarantine` for no quarantine. `"quarantine": {}` is invalid.
- **Set `framework.sourcePath` from the variable, with no prefix.** Write `${var.framework_source_path}`. The variable already holds the full `/Workspace/...` path, so adding `/Workspace/` produces `/Workspace//Workspace/...`.
- **Use the right configuration keys.** Log level is `logLevel`. Operational metadata is `features.operationalMetadataEnabled` in the spec, or `config_flags` on a target. Builder threading is `pipeline_builder_disable_threading` and `override_max_workers`. There is no `parallelization` block.
- **Put Python modules in `src/python/`.** Do not use `src/extensions/`, which was deprecated in v0.13.0. (`src/local/python/` is the framework's org-wide location and is not used by pipeline bundles.)
- **Keep secrets out of specs.** Reference them as `${secret.<alias>}`. Do not hard-code credentials, workspace hosts, or profile names in files that will be committed.
- **Do not invent fields.** The nodespec schema has `additionalProperties: false`, so an unknown key is an error. Check `references/nodespec-reference.md` first. There is no `soft_delete` key: model deletes with `apply_as_deletes`.
- **Keep materialized views and streaming tables apart.** `cdc_settings`, `table_migration`, and `once` are streaming-table-only. `sql_statement`, `sql_path`, `refresh_policy`, and `private` are materialized-view-only.
- **Use the framework's tokens.** Reference schemas and volumes with `{token}` names defined in the substitution file, not hard-coded paths.
- **Avoid the known materialized view defects.** Give each materialized view target fed by a node its own spec file, or define it with inline `sql_statement`. Two MV targets on shared source views ([#185](https://github.com/databricks-solutions/lakeflow_framework/issues/185)), or a streaming table and an MV on the same source node ([#196](https://github.com/databricks-solutions/lakeflow_framework/issues/196)), fail with `Cannot redefine dataset`. `enabled: false` on an MV target is ignored ([#197](https://github.com/databricks-solutions/lakeflow_framework/issues/197)).
- **Every source in a fan-in produces the same columns.** A target with several `sources` appends them into one table, so normalise each source first (see `references/patterns.md`).

## Validation

| Check | Command | Needs |
|-------|---------|-------|
| Full JSON schema validation | `python scripts/validate_dataflows.py <bundle>/src/dataflows` (from the framework repository root) | Framework repository, `jsonschema` |
| Bundle definition | `databricks bundle validate -t <env>` | Databricks CLI |

Do not claim a spec is deployable until the schema check passes, `databricks bundle validate` passes, and you have checked wiring and file references by hand (Step 6).

## Legacy specs

Only load `references/legacy-specs.md` when the user explicitly asks to generate, edit, maintain, or migrate a legacy `standard`, `flow`, or `materialized_view` spec. When generating a legacy spec on request, note that the format is deprecated and that `nodespec` is recommended for new pipelines. Prefer migrating existing legacy specs with `scripts/migrate_to_nodespec.py`, which ships in the framework repository.

## References

Load these on demand. Do not load them all up front.

| File | Load when |
|------|-----------|
| `references/nodespec-reference.md` | Choosing or checking a field, node type, or target setting |
| `references/patterns.md` | Choosing a pattern, or building CDC, fan-in, joins, snapshots, quarantine, or templates |
| `references/bundle-and-config.md` | Writing `databricks.yml`, the pipeline resource, substitutions, secrets, logging, or framework settings |
| `references/legacy-specs.md` | Generating (on explicit request), maintaining, or migrating a legacy `standard`, `flow`, or `materialized_view` spec |
| `examples/retail_pipeline/` | Seeing validated example specs |
| `assets/pipeline-resource-templates/` | Starting a pipeline resource YAML |
| `assets/substitution-templates/` | Starting a substitutions file |

## Prerequisites

- Databricks CLI, authenticated to the target workspace
- A Unity Catalog-enabled workspace
- The Lakeflow Framework bundle deployed to that workspace (`databricks bundle deploy -t <env>` from the framework repository)
- Python 3.9+ for the scripts (PyYAML only to validate YAML specs)
