#!/usr/bin/env python3
"""
Lakeflow Framework Pipeline Bundle Scaffolder

Generates a deploy-ready pipeline bundle whose Data Flow Specs use the
nodespec format (the default):

- databricks.yml and a pipeline resource YAML
- One nodespec spec per table (JSON, or YAML with --format yaml), or one
  template plus parameter sets with --use-template (basic_1_1 only)
- StructType schema files and data quality expectation files
- Substitution files for each environment (bronze, silver, and gold tokens)
- Python transform stubs under src/python/ with --extensions

Patterns:
  basic_1_1               Auto Loader ingestion with SCD Type 1 (bronze)
  cdc_snapshot            Historical file snapshots with SCD Type 2 (bronze)
  stream_static           Stream-static join of a fact and a dimension (silver, 2+ tables)
  multi_source_streaming  Fan-in of several tables, then SCD Type 2 (silver, 2+ tables)
  materialized_view       One materialized view per table (gold)

Usage:
    python scaffold_lakeflow_bundle.py \\
        --name retail_bronze --catalog main --schema retail \\
        --layer bronze --pattern basic_1_1 \\
        --tables "customers,orders" \\
        --workspace-host "https://<your-workspace>.cloud.databricks.com"

Requires Python 3.9+. YAML output (--format yaml) also needs PyYAML.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List

PATTERNS = {
    "basic_1_1": {
        "layer": "bronze",
        "description": "Auto Loader ingestion with SCD Type 1 (Bronze)",
        "min_tables": 1,
    },
    "cdc_snapshot": {
        "layer": "bronze",
        "description": "Historical file snapshots with SCD Type 2 (Bronze)",
        "min_tables": 1,
    },
    "stream_static": {
        "layer": "silver",
        "description": "Stream-static join of a fact and a dimension (Silver)",
        "min_tables": 2,
    },
    "multi_source_streaming": {
        "layer": "silver",
        "description": "Multi-source fan-in, then SCD Type 2 (Silver)",
        "min_tables": 2,
    },
    "materialized_view": {
        "layer": "gold",
        "description": "One materialized view per table (Gold)",
        "min_tables": 1,
    },
}

# Layer that each pattern reads from. Bronze reads landing files or snapshots.
SOURCE_LAYER = {"silver": "bronze", "gold": "silver"}
UPSTREAM_READ_PATTERNS = {"stream_static", "multi_source_streaming", "materialized_view"}
NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def tok(name: str) -> str:
    """Return a substitution token reference, for example {bronze_schema}."""
    return "{" + name + "}"


def base_name(table: str) -> str:
    """Strip the raw_ prefix, so raw_customers becomes customers."""
    return table[len("raw_"):] if table.startswith("raw_") else table


def target_name(table: str, layer: str) -> str:
    """Target table name in the given layer, so raw_customers becomes bronze_customers in bronze."""
    return f"{layer}_{base_name(table)}"


def key_column(table: str) -> str:
    """Business key used for CDC, so raw_customers becomes customers_id."""
    return f"{base_name(table)}_id"


def write_json(path: Path, data: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4) + "\n")


def write_spec(path: Path, data: Dict, fmt: str) -> None:
    """Write a spec as JSON, or as YAML when fmt is 'yaml'."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "yaml":
        import yaml  # checked in main() before anything is written
        path.write_text(yaml.safe_dump(data, sort_keys=False))
    else:
        write_json(path, data)


def generate_schema_file(columns: List[Dict]) -> Dict:
    fields = [
        {
            "name": col["name"],
            "type": col.get("type", "string"),
            "nullable": col.get("nullable", True),
            "metadata": {},
        }
        for col in columns
    ]
    return {"type": "struct", "fields": fields}


def table_schema(table: str) -> Dict:
    """Placeholder schema for a table. Replace the columns with the real ones."""
    return generate_schema_file([
        {"name": key_column(table), "type": "long", "nullable": False},
        {"name": "created_at", "type": "timestamp"},
        {"name": "updated_at", "type": "timestamp", "nullable": False},
    ])


def generate_expectations_file(table: str) -> Dict:
    return {
        "expect": [
            {
                "name": f"{key_column(table)}_not_null",
                "constraint": f"{key_column(table)} IS NOT NULL",
                "tag": "completeness",
                "enabled": True,
            }
        ],
        "expect_or_drop": [],
        "expect_or_fail": [],
    }


def generate_databricks_yml(
    base_path: Path,
    bundle_name: str,
    catalog: str,
    schema: str,
    layer: str,
    workspace_host: str,
    framework_path: str,
    environments: List[str],
) -> None:
    content = f"""bundle:
  name: {bundle_name}

include:
  - resources/*.yml

variables:
  owner:
    description: The owner of the bundle
    default: ${{workspace.current_user.userName}}
  catalog:
    description: The target UC catalog
    default: {catalog}
  schema:
    description: The target UC schema
    default: {schema}
  layer:
    description: The target medallion layer
    default: {layer}
  framework_source_path:
    description: Full workspace path to the deployed framework src folder
    default: {framework_path}

targets:
"""
    for i, env in enumerate(environments):
        is_default = "true" if i == 0 else "false"
        mode_line = "    mode: development\n" if env == "dev" else ""
        content += f"""  {env}:
{mode_line}    default: {is_default}
    workspace:
      host: {workspace_host}
      root_path: /Workspace/Users/${{workspace.current_user.userName}}/.bundle/${{bundle.name}}/${{bundle.target}}
    variables:
      framework_source_path: /Workspace/Users/${{var.owner}}/.bundle/lakeflow_framework/{env}/current/files/src
"""

    (base_path / "databricks.yml").write_text(content)


def generate_pipeline_resource(base_path: Path, pipeline_name: str, group: str) -> None:
    # Filter keys sit directly under configuration, at the same indent as
    # framework.sourcePath. framework.sourcePath already starts with /Workspace/
    # (it comes from the framework_source_path variable), so no prefix is added.
    content = f"""resources:
  pipelines:
    {pipeline_name}:
      name: {pipeline_name}
      catalog: ${{var.catalog}}
      schema: ${{var.schema}}
      channel: CURRENT
      serverless: true
      libraries:
        - notebook:
            path: ${{var.framework_source_path}}/dlt_pipeline

      configuration:
        bundle.sourcePath: ${{workspace.file_path}}/src
        bundle.target: ${{bundle.target}}
        framework.sourcePath: ${{var.framework_source_path}}
        workspace.host: ${{workspace.host}}
        pipeline.layer: ${{var.layer}}
        pipeline.dataFlowGroupFilter: {group}
"""

    (base_path / "resources" / f"{pipeline_name}.yml").write_text(content)


def generate_substitutions(base_path: Path, env: str, catalog: str, schema: str) -> None:
    suffix = "" if env == "dev" else f"_{env}"
    tokens = {
        f"{layer}_schema": f"{catalog}.{layer}_{schema}{suffix}"
        for layer in ("bronze", "silver", "gold")
    }
    tokens["landing_path"] = f"/Volumes/{catalog}/{schema}/landing"
    tokens["checkpoint_path"] = f"/Volumes/{catalog}/{schema}/checkpoints"
    write_json(
        base_path / "src" / "pipeline_configs" / f"{env}_substitutions.json",
        {"tokens": tokens, "prefix_suffix": {}},
    )


# ─── nodespec builders ───────────────────────────────────────────────────────


def basic_spec(table: str, group: str, layer: str, fmt: str, dataflows: Path) -> None:
    """Auto Loader source into an SCD Type 1 target with data quality."""
    base, tgt, key = base_name(table), target_name(table, layer), key_column(table)
    spec = {
        "data_flow_id": tgt,
        "data_flow_group": group,
        "nodes": [
            {
                "name": f"v_{base}",
                "node_type": "source",
                "source_type": "cloud_files",
                "config": {
                    "mode": "stream",
                    "path": f"{tok('landing_path')}/{base}/",
                    "reader_options": {
                        "cloudFiles.format": "json",
                        "cloudFiles.schemaLocation": f"{tok('checkpoint_path')}/{base}",
                    },
                    "schema_path": f"{tgt}_schema.json",
                },
            },
            {
                "name": f"target_{tgt}",
                "node_type": "target",
                "config": {
                    "database": tok(f"{layer}_schema"),
                    "table": tgt,
                    "table_properties": {"delta.enableChangeDataFeed": "true"},
                    "schema_path": f"{tgt}_schema.json",
                    "cdc_settings": {"keys": [key], "sequence_by": "updated_at", "scd_type": "1"},
                    "data_quality": {"enabled": True, "expectations_path": f"{tgt}_dqe.json"},
                    "sources": [f"v_{base}"],
                },
            },
        ],
    }
    write_spec(dataflows / "dataflowspec" / f"{tgt}_main.{fmt}", spec, fmt)
    write_json(dataflows / "schemas" / f"{tgt}_schema.json", table_schema(table))
    write_json(dataflows / "expectations" / f"{tgt}_dqe.json", generate_expectations_file(table))


def snapshot_spec(table: str, group: str, layer: str, fmt: str, dataflows: Path) -> None:
    """Historical CSV snapshots read directly by the target (no source node)."""
    base, tgt, key = base_name(table), target_name(table, layer), key_column(table)
    spec = {
        "data_flow_id": tgt,
        "data_flow_group": group,
        "nodes": [
            {
                "name": f"target_{tgt}",
                "node_type": "target",
                "config": {
                    "database": tok(f"{layer}_schema"),
                    "table": tgt,
                    "schema_path": f"{tgt}_schema.json",
                    "cdc_snapshot_settings": {
                        "keys": [key],
                        "scd_type": "2",
                        "snapshot_type": "historical",
                        "source_type": "file",
                        "source": {
                            "format": "csv",
                            "path": f"{tok('landing_path')}/{base}/{{version}}.csv",
                            "reader_options": {"header": "true"},
                            "version_type": "timestamp",
                            "datetime_format": "%Y%m%d",
                        },
                    },
                },
            }
        ],
    }
    write_spec(dataflows / "dataflowspec" / f"{tgt}_main.{fmt}", spec, fmt)
    write_json(dataflows / "schemas" / f"{tgt}_schema.json", table_schema(table))


def stream_static_spec(fact: str, dim: str, group: str, layer: str, fmt: str, dataflows: Path) -> None:
    """Stream the fact table, left join the static dimension, write the result."""
    src = SOURCE_LAYER[layer]
    fact_base, dim_base = base_name(fact), base_name(dim)
    tgt = f"{layer}_{fact_base}_enriched"
    dim_key = key_column(dim)
    spec = {
        "data_flow_id": tgt,
        "data_flow_group": group,
        "nodes": [
            {
                "name": f"v_{fact_base}_enriched",
                "node_type": "source",
                "source_type": "delta_join",
                "config": {
                    "sources": [
                        {"database": tok(f"{src}_schema"), "table": fact, "alias": "f",
                         "cdf_enabled": True, "join_mode": "stream"},
                        {"database": tok(f"{src}_schema"), "table": dim, "alias": "d",
                         "cdf_enabled": False, "join_mode": "static"},
                    ],
                    "joins": [{"join_type": "left", "condition": f"f.{dim_key} = d.{dim_key}"}],
                    "select_exp": ["f.*"],
                },
            },
            {
                "name": f"target_{tgt}",
                "node_type": "target",
                "config": {
                    "database": tok(f"{layer}_schema"),
                    "table": tgt,
                    "sources": [f"v_{fact_base}_enriched"],
                },
            },
        ],
    }
    write_spec(dataflows / "dataflowspec" / f"{tgt}_main.{fmt}", spec, fmt)


def multi_source_spec(tables: List[str], group: str, layer: str, fmt: str, dataflows: Path) -> None:
    """Each table is normalised to (record_id, updated_at, source_system), appended
    into a staging table, then merged into an SCD Type 2 target."""
    src = SOURCE_LAYER[layer]
    tgt = f"{layer}_{group}"
    staging = f"{layer}_{group}_staging"
    nodes: List[Dict] = []
    feeds: List[str] = []
    for table in tables:
        base = base_name(table)
        nodes.append({
            "name": f"v_{base}",
            "node_type": "source",
            "source_type": "delta",
            "config": {
                "mode": "stream",
                "database": tok(f"{src}_schema"),
                "table": table,
                "cdf_enabled": True,
                "select_exp": [
                    f"{key_column(table)} AS record_id",
                    "updated_at",
                    f"'{base}' AS source_system",
                ],
            },
        })
        feeds.append(f"v_{base}")
    nodes += [
        {
            "name": staging,
            "node_type": "target",
            "config": {"database": tok(f"{layer}_schema"), "table": staging, "sources": feeds},
        },
        {
            "name": f"v_{staging}_cdf",
            "node_type": "source",
            "source_type": "delta",
            "config": {
                "mode": "stream",
                "database": tok(f"{layer}_schema"),
                "table": staging,
                "cdf_enabled": True,
            },
        },
        {
            "name": f"target_{tgt}",
            "node_type": "target",
            "config": {
                "database": tok(f"{layer}_schema"),
                "table": tgt,
                "schema_path": f"{tgt}_schema.json",
                "table_properties": {"delta.enableChangeDataFeed": "true"},
                "cdc_settings": {
                    "keys": ["record_id"],
                    "sequence_by": "updated_at",
                    "scd_type": "2",
                    "except_column_list": ["updated_at"],
                },
                "sources": [f"v_{staging}_cdf"],
            },
        },
    ]
    spec = {"data_flow_id": tgt, "data_flow_group": group, "nodes": nodes}
    write_spec(dataflows / "dataflowspec" / f"{tgt}_main.{fmt}", spec, fmt)
    write_json(dataflows / "schemas" / f"{tgt}_schema.json", generate_schema_file([
        {"name": "record_id", "type": "long", "nullable": False},
        {"name": "source_system", "type": "string"},
        {"name": "updated_at", "type": "timestamp", "nullable": False},
    ]))


def materialized_view_spec(table: str, group: str, layer: str, fmt: str, dataflows: Path) -> None:
    """A batch source chained into a materialized view. Replace the source node with
    a transformation node to add logic."""
    src = SOURCE_LAYER[layer]
    base, tgt = base_name(table), target_name(table, layer)
    spec = {
        "data_flow_id": tgt,
        "data_flow_group": group,
        "nodes": [
            {
                "name": f"v_{base}",
                "node_type": "source",
                "source_type": "delta",
                "config": {"mode": "batch", "database": tok(f"{src}_schema"), "table": table},
            },
            {
                "name": f"target_{tgt}",
                "node_type": "target",
                "config": {
                    "database": tok(f"{layer}_schema"),
                    "table": tgt,
                    "table_type": "mv",
                    "sources": [f"v_{base}"],
                },
            },
        ],
    }
    write_spec(dataflows / "dataflowspec" / f"{tgt}_main.{fmt}", spec, fmt)


def generate_template(base_path: Path, template_name: str, group: str, layer: str, fmt: str) -> None:
    """Template definition for basic_1_1 ingestion, used by the parameter sets."""
    template = {
        "name": template_name,
        "parameters": {
            "dataFlowId": {"type": "string", "required": True},
            "sourceTable": {"type": "string", "required": True},
            "targetTable": {"type": "string", "required": True},
            "schemaPath": {"type": "string", "required": True},
            "keys": {"type": "list", "required": True},
            "sequenceBy": {"type": "string", "required": True},
        },
        "template": {
            "data_flow_id": "${param.dataFlowId}",
            "data_flow_group": group,
            "nodes": [
                {
                    "name": "v_${param.sourceTable}",
                    "node_type": "source",
                    "source_type": "cloud_files",
                    "config": {
                        "mode": "stream",
                        "path": f"{tok('landing_path')}/${{param.sourceTable}}/",
                        "reader_options": {
                            "cloudFiles.format": "json",
                            "cloudFiles.schemaLocation": f"{tok('checkpoint_path')}/${{param.sourceTable}}",
                        },
                        "schema_path": "${param.schemaPath}",
                    },
                },
                {
                    "name": "target_${param.targetTable}",
                    "node_type": "target",
                    "config": {
                        "database": tok(f"{layer}_schema"),
                        "table": "${param.targetTable}",
                        "table_properties": {"delta.enableChangeDataFeed": "true"},
                        "schema_path": "${param.schemaPath}",
                        "cdc_settings": {
                            "keys": "${param.keys}",
                            "sequence_by": "${param.sequenceBy}",
                            "scd_type": "1",
                        },
                        "sources": ["v_${param.sourceTable}"],
                    },
                },
            ],
        },
    }
    write_spec(base_path / "src" / "templates" / f"{template_name}.{fmt}", template, fmt)


def generate_template_usage(base_path: Path, template_name: str, group: str, param_sets: List[Dict], fmt: str) -> None:
    usage = {"template": template_name, "parameter_sets": param_sets}
    write_spec(
        base_path / "src" / "dataflows" / group / "dataflowspec" / f"{template_name}_usage_main.{fmt}",
        usage,
        fmt,
    )


def generate_extension_stub(base_path: Path, name: str) -> None:
    """Python transform stub. Specs reference it with python_module."""
    module_dir = base_path / "src" / "python"
    module_dir.mkdir(parents=True, exist_ok=True)
    (module_dir / f"{name}_transforms.py").write_text('''from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def apply_transform(df: DataFrame) -> DataFrame:
    """Transform the upstream view. Reference it with python_module
    "<name>_transforms.apply_transform" in a transformation node."""
    return df.withColumn("_processed_at", F.current_timestamp())
''')


def scaffold_bundle(args: argparse.Namespace) -> None:
    base_path = Path(args.output_dir) / args.name
    tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    environments = [e.strip() for e in args.environments.split(",") if e.strip()]
    pattern = args.pattern
    layer = args.layer or PATTERNS[pattern]["layer"]
    group = args.name
    dataflows = base_path / "src" / "dataflows" / group
    fmt = args.format

    print(f"Scaffolding Lakeflow Framework pipeline bundle: {args.name}")
    print(f"  Pattern: {pattern} ({PATTERNS[pattern]['description']})")
    print(f"  Layer: {layer}")
    print(f"  Tables: {tables}")
    print(f"  Spec format: nodespec, {fmt.upper()}")
    print(f"  Template mode: {args.use_template}")
    print(f"  Environments: {environments}")
    print()

    for d in [base_path / "resources", base_path / "src" / "pipeline_configs",
              dataflows / "dataflowspec", dataflows / "schemas", dataflows / "expectations"]:
        d.mkdir(parents=True, exist_ok=True)

    fw_path = args.framework_path or "/Workspace/Users/${var.owner}/.bundle/lakeflow_framework/dev/current/files/src"
    generate_databricks_yml(
        base_path, args.name, args.catalog, args.schema, layer,
        args.workspace_host or "https://<your-workspace>.cloud.databricks.com",
        fw_path, environments,
    )
    generate_pipeline_resource(base_path, f"{args.name}_pipeline", group)
    for env in environments:
        generate_substitutions(base_path, env, args.catalog, args.schema)

    if args.use_template:
        template_name = f"{args.name}_cdc_ingestion"
        generate_template(base_path, template_name, group, layer, fmt)
        param_sets = []
        for table in tables:
            tgt = target_name(table, layer)
            param_sets.append({
                "dataFlowId": tgt,
                "sourceTable": base_name(table),
                "targetTable": tgt,
                "schemaPath": f"{tgt}_schema.json",
                "keys": [key_column(table)],
                "sequenceBy": "updated_at",
            })
            write_json(dataflows / "schemas" / f"{tgt}_schema.json", table_schema(table))
        generate_template_usage(base_path, template_name, group, param_sets, fmt)
    elif pattern == "basic_1_1":
        for table in tables:
            basic_spec(table, group, layer, fmt, dataflows)
    elif pattern == "cdc_snapshot":
        for table in tables:
            snapshot_spec(table, group, layer, fmt, dataflows)
    elif pattern == "stream_static":
        stream_static_spec(tables[0], tables[1], group, layer, fmt, dataflows)
    elif pattern == "multi_source_streaming":
        multi_source_spec(tables, group, layer, fmt, dataflows)
    elif pattern == "materialized_view":
        for table in tables:
            materialized_view_spec(table, group, layer, fmt, dataflows)

    if args.extensions:
        generate_extension_stub(base_path, args.name)

    readme = f"""# {args.name}

Lakeflow Framework pipeline bundle, generated by `scaffold_lakeflow_bundle.py`.

## Pattern

{PATTERNS[pattern]['description']}

## Tables

{chr(10).join(f'- `{t}`' for t in tables)}

## Deploy

```bash
databricks bundle validate -t {environments[0]}
databricks bundle deploy -t {environments[0]}
databricks bundle run -t {environments[0]} {args.name}_pipeline
```

Before deploying, replace the placeholder schema columns in `src/dataflows/{group}/schemas/`,
and review the expectations in `src/dataflows/{group}/expectations/`.
"""
    (base_path / "README.md").write_text(readme)

    print(f"Bundle scaffolded at: {base_path}")
    print("Next steps:")
    print("  1. Replace the placeholder schema columns and expectations")
    print("  2. Set workspace_host in databricks.yml for each target")
    print(f"  3. Validate: python <skill>/scripts/validate_specs.py {base_path}")
    print(f"  4. Deploy: cd {base_path} && databricks bundle deploy -t {environments[0]}")


def main():
    parser = argparse.ArgumentParser(
        description="Scaffold a Lakeflow Framework pipeline bundle with nodespec Data Flow Specs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Bronze ingestion for two tables
  %(prog)s --name retail_bronze --catalog main --schema retail --layer bronze \\
    --pattern basic_1_1 --tables "raw_customers,raw_orders"

  # Silver fan-in of two tables
  %(prog)s --name retail_silver --catalog main --schema retail --layer silver \\
    --pattern multi_source_streaming --tables "orders_web,orders_pos"

  # Gold materialized views, one per table
  %(prog)s --name retail_gold --catalog main --schema retail --layer gold \\
    --pattern materialized_view --tables "sales_summary,inventory_summary"

  # Bronze ingestion as one template, YAML specs, three environments
  %(prog)s --name retail_bronze --catalog main --schema retail --pattern basic_1_1 \\
    --tables "raw_customers,raw_stores" --use-template --format yaml \\
    --environments "dev,staging,prod"
""",
    )

    parser.add_argument("--name", required=True, help="Bundle name. Also the data flow group.")
    parser.add_argument("--catalog", required=True, help="Unity Catalog name")
    parser.add_argument("--schema", required=True, help="Base schema name. Layer schemas are derived from it.")
    parser.add_argument("--layer", choices=["bronze", "silver", "gold"], help="Medallion layer (default: from pattern)")
    parser.add_argument("--pattern", choices=list(PATTERNS.keys()), default="basic_1_1", help="Pipeline pattern")
    parser.add_argument("--tables", required=True, help="Comma-separated table names")
    parser.add_argument("--format", choices=["json", "yaml"], default="json", help="Spec file format (default: json)")
    parser.add_argument("--workspace-host", help="Databricks workspace URL")
    parser.add_argument("--framework-path", help="Workspace path to the deployed framework src folder")
    parser.add_argument("--environments", default="dev", help="Comma-separated environments (default: dev)")
    parser.add_argument(
        "--use-template",
        action="store_true",
        help="Generate one template plus parameter sets (basic_1_1 only)",
    )
    parser.add_argument("--extensions", action="store_true", help="Include a Python transform stub in src/python/")
    parser.add_argument("--output-dir", default=".", help="Output directory (default: current directory)")

    args = parser.parse_args()

    tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    min_tables = PATTERNS[args.pattern]["min_tables"]
    if len(tables) < min_tables:
        parser.error(f"--pattern {args.pattern} needs at least {min_tables} table(s) in --tables")
    if args.use_template and args.pattern != "basic_1_1":
        parser.error("--use-template is only supported with --pattern basic_1_1")
    if args.format == "yaml":
        try:
            import yaml  # noqa: F401
        except ImportError:
            parser.error("--format yaml needs PyYAML. Install it with: pip install pyyaml")

    if not NAME_PATTERN.match(args.name):
        parser.error("--name must start with a letter and contain only letters, digits, '_' or '-'")
    for value in [t.strip() for t in args.tables.split(",") if t.strip()] + [
            e.strip() for e in args.environments.split(",") if e.strip()]:
        if not IDENTIFIER_PATTERN.match(value):
            parser.error(f"'{value}' must start with a letter and contain only letters, digits, or '_'")
    layer = args.layer or PATTERNS[args.pattern]["layer"]
    if args.pattern in UPSTREAM_READ_PATTERNS and layer not in SOURCE_LAYER:
        parser.error(f"--pattern {args.pattern} reads from an upstream layer, so --layer must be silver or gold")
    scaffold_bundle(args)


if __name__ == "__main__":
    main()
