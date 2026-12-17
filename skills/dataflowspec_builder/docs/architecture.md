# Architecture

## How the Lakeflow Framework Works

The [Lakeflow Framework](https://github.com/databricks-solutions/lakeflow_framework) (`databricks-solutions/lakeflow_framework`) is a metadata-driven layer over Spark Declarative Pipelines (SDP, formerly DLT). You describe a pipeline in **dataflow specs** (JSON or YAML). At runtime the framework reads the specs, validates them against its JSON schemas, and builds the SDP pipeline.

```text
+----------------------------------------------------------+
|  Pipeline bundle (your project)                          |
|    databricks.yml                                        |
|    resources/*.yml              pipeline definitions     |
|    src/dataflows/<group>/dataflowspec/*_main.json        |
|    src/dataflows/<group>/schemas/*.json                  |
|    src/dataflows/<group>/expectations/*.json             |
|    src/templates/*.json                                  |
|    src/python/*.py              custom transforms        |
|    src/pipeline_configs/*_substitutions.json             |
+----------------------------+-----------------------------+
                             | references
+----------------------------v-----------------------------+
|  Lakeflow Framework (deployed once per workspace)        |
|    schema validation, spec engine, pipeline builder      |
+----------------------------+-----------------------------+
                             | generates
+----------------------------v-----------------------------+
|  Spark Declarative Pipeline (streaming tables, MVs)      |
+----------------------------------------------------------+
```

The framework is deployed once per workspace. Each pipeline bundle contains only your specs and configuration.

## Spec Format

Specs use the **nodespec** format. A spec is a flat list of nodes. Each node has a `node_type`:

| Node | Purpose |
|------|---------|
| `source` | Reads a table, files, a Kafka topic, a Delta join, SQL, or Python |
| `transformation` | Reshapes a view with SQL or a Python function |
| `target` | Writes a streaming table, materialized view, or sink, with optional CDC, quality, and migration settings |

Targets list their inputs in `sources`, so the data path is explicit. The skill defaults to nodespec, and can still generate, maintain, or migrate the deprecated `standard`, `flow`, and `materialized_view` formats on explicit request using `references/legacy-specs.md`.

## Common Shapes

### Single source to one target (bronze ingestion)

A source node reads a table or files, and one target writes the result with optional SCD Type 1 or 2 CDC and expectations.

### Several sources to one target (silver fan-in)

Each source is normalized in its own transformation. A staging target takes all of them in `sources`, then a second source streams the staging table back (`as_view: false`), and an SCD2 target writes the result. The [retail example](tested-medallion-example.md) shows this.

### Materialized views (gold)

A target with `table_type: "mv"` and a `sql_statement` computes a pre-aggregated table. Use it for KPIs and reporting tables.

## Build and Run Flow

1. The agent (or you) writes specs, schemas, expectations, and the bundle files.
2. `scripts/validate_dataflows.py`, from the framework repository, validates against the JSON schemas. Wiring and file references are checked by hand until the validator covers them.
3. `databricks bundle validate`, `deploy`, and `run` push the bundle and start the pipeline.
4. The framework builds the SDP pipeline from the specs and runs it.

## Skill Architecture

The skill is a folder that an AI assistant loads on demand:

```text
User prompt
    |
    v
Assistant reads SKILL.md (workflow, rules, router)
    |
    +-- references/nodespec-reference.md   field-level schema detail
    +-- references/patterns.md             pattern recipes
    +-- references/bundle-and-config.md    bundle, substitutions, settings
    +-- examples/retail_pipeline/          complete, validated specs
    +-- assets/                            pipeline resource and substitution templates
    |
    v
Assistant generates specs, schemas, expectations, and bundle files,
then runs the framework's scripts/validate_dataflows.py before recommending deployment.
```

`SKILL.md` is the entry point. It stays short and points to `references/` for detail, so the assistant loads only what the task needs.
