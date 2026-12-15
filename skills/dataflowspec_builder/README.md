# Data Flow Spec Builder: Agent Skill for the Lakeflow Framework

An [Agent Skill](https://agentskills.io/specification) that builds pipeline bundles for the [Lakeflow Framework](https://github.com/databricks-solutions/lakeflow_framework) (`databricks-solutions/lakeflow_framework`) from natural language. The framework is metadata-driven: you describe pipelines as **nodespec** dataflow specs (JSON or YAML), and the framework builds the Spark Declarative Pipeline at runtime.

Use it with **Cursor**, **Claude Code**, **Databricks Genie Code**, or any other assistant that supports the Agent Skills standard.

> **Self-contained skill package.** The full skill lives in `skills/dataflowspec_builder/` in the repository: `SKILL.md`, `docs/`, `references/`, `assets/`, `examples/`, and `scripts/`. Install that folder into your assistant's skills directory. This page is an overview. Agent reference files under `references/` are not published here; they ship with the skill for the agent to read on demand.

> **Not native SDP.** This skill uses the Lakeflow Framework's dataflow specs. It does not produce `@dp.table`, `@dlt.table`, or `CREATE STREAMING TABLE` code.

## What it generates

From a prompt such as:

> "Use the dataflow-spec-builder to create bronze specs that ingest customers and orders with SCD Type 1 and data quality checks."

your assistant generates a deployable pipeline bundle:

- nodespec dataflow specs (`*_main.json` or `*_main.yaml`)
- StructType schema files and data quality expectation files
- Pipeline resource YAML and `databricks.yml`
- Environment substitutions (dev, staging, prod)
- Optional reusable templates and Python transform stubs

## Spec format

Nodespec is the default. A spec is a flat graph of three node types: `source`, `transformation`, and `target`. Targets list what feeds them, so the pipeline shape reads top to bottom.

The older `standard`, `flow`, and `materialized_view` formats are deprecated. The skill defaults to nodespec, and uses `references/legacy-specs.md` when you explicitly ask to generate, maintain, or migrate a legacy spec.

## Coverage

| Area | Features |
|------|----------|
| Source types | Delta (with Change Data Feed), Auto Loader (cloud files), batch files, Delta joins (stream and static), Kafka |
| Transformations | SQL and Python, chained |
| Targets | Streaming tables, materialized views, sinks (Delta, Kafka, `foreach_batch_sink`) |
| CDC | SCD Type 1 and Type 2, deletes, null handling, history tracking, historical and periodic snapshots |
| Data quality | Expectations (`expect`, `expect_or_drop`, `expect_or_fail`), quarantine (flag or side table) |
| Table features | Liquid clustering, partitioning, table properties, comments, table migration |
| Patterns | Ingestion, snapshot CDC, stream-static join, multi-source fan-in, materialized views, templates |
| Environments | Substitution tokens, secrets as `${secret.<alias>}`, multi-target bundles |
| Deployment | Bundle validate, deploy, run, destroy; pipeline filters |

## Quick start

### 1. Deploy the framework

```bash
git clone https://github.com/databricks-solutions/lakeflow_framework.git
cd lakeflow_framework
databricks bundle deploy -t dev
```

### 2. Install the skill

Copy the `skills/dataflowspec_builder/` folder into your assistant's skills directory. See [Getting Started](docs/getting-started.md) for Cursor, Claude Code, and Genie Code paths.

### 3. Describe the pipeline, then scaffold the bundle

Give your assistant a requirements doc, a technical spec, or a plain-language description. It writes the Data Flow Specs, schemas, and expectations from that input. For a new bundle, it also runs the scaffold script for the fixed parts:

```bash
python scripts/scaffold_lakeflow_bundle.py \
  --name retail --catalog main --schema retail \
  --layer bronze --environments dev,prod
```

The scaffold script writes `databricks.yml`, the pipeline resource, and the substitution files only. See [Example Prompts](docs/example-prompts.md).

### 4. Validate and deploy

```bash
python scripts/validate_specs.py retail_bronze
databricks bundle validate -t dev
databricks bundle deploy -t dev
```

## Documentation

| Guide | Covers |
|-------|--------|
| [Getting Started](docs/getting-started.md) | Install paths, first run |
| [Example Prompts](docs/example-prompts.md) | Prompts and what each one produces |
| [Example Pipeline](docs/tested-medallion-example.md) | A complete bronze, silver, and gold bundle |
| [Architecture](docs/architecture.md) | How the framework and the skill fit together |
| [Skill Development](docs/skill-development.md) | Changing the skill and its references |

## Skill layout

```text
skills/dataflowspec_builder/
├── SKILL.md                  # Router, workflow, and rules (loaded every time)
├── README.md
├── docs/                     # Guides for people
├── references/               # Loaded on demand
│   ├── nodespec-reference.md
│   ├── patterns.md
│   ├── bundle-and-config.md
│   └── legacy-specs.md       # Deprecated formats
├── examples/
│   └── retail_pipeline/      # Complete, validated bundle
├── assets/
│   ├── pipeline-resource-templates/
│   └── substitution-templates/
└── scripts/
    ├── scaffold_lakeflow_bundle.py   # Write bundle boilerplate (databricks.yml, resource, substitutions)
    ├── validate_specs.py             # Structure and wiring checks, no dependencies
    ├── deploy_pipeline_bundle.sh     # Validate, deploy, and optionally run
    └── deploy_framework.sh           # Deploy the framework bundle
```
