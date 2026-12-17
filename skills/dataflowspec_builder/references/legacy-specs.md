# Legacy Specs (Deprecated)

> **Deprecated.** The legacy formats (`standard`, `flow`, `materialized_view`) still run, but new pipelines should use `nodespec`. Load this file when the user explicitly asks to generate, maintain, edit, or migrate a legacy spec. When generating one on request, note that it is deprecated. For new work, default to `nodespec-reference.md`.

Legacy specs use camelCase keys and set `dataFlowType` to one of the three names below. The framework schemas for them are `spec_standard.json`, `spec_flows.json`, and `spec_materialized_views.json`.

## Migrate instead of hand-editing

The framework repository ships `scripts/migrate_to_nodespec.py`. It converts a legacy spec, a directory, or a whole bundle, and keeps the file format (JSON or YAML):

```bash
python scripts/migrate_to_nodespec.py path/to/customers_main.json --output path/to/customers_nodespec_main.json
python scripts/migrate_to_nodespec.py ./dataflows/ --output-dir ./dataflows_nodespec/ --recursive
```

After migrating, run the validator and review the output. Migration changes the format, not the logic, so check that the converted flows, joins, and expectations still mean what the original did.

## Mapping from legacy to nodespec

| Legacy | Nodespec |
|--------|----------|
| `dataFlowType: "standard"` | One source node, one target node, `sources` on the target |
| `dataFlowType: "flow"` with `flowGroups` | Source nodes, optional transformation nodes, and one target per staging or final table |
| `dataFlowType: "materialized_view"` | Target node with `table_type: "mv"` |
| `sourceViewName` | Source node `name` (or `output_view_name`) |
| `sourceType` / `sourceDetails` | `source_type` / `config` on the source node |
| `targetDetails` | `config` on the target node (`database`, `table`, `schema_path`, `table_properties`, and so on) |
| `cdcSettings` | `config.cdc_settings` on the target |
| `dataQualityExpectationsEnabled` / `dataQualityExpectationsPath` | `config.data_quality` with `enabled` and `expectations_path` |
| `quarantineMode` / `quarantineTargetDetails` | `config.data_quality.quarantine` (`mode` and `target`) |
| `tableMigrationDetails` | `config.table_migration` |
| `flowGroups[].flows[].flowType: "append_view"` | Entry in the target's `sources` (no CDC on the target) |
| `flowType: "merge"` | Target with `cdc_settings` |
| `pythonTransform` | Transformation node with `transformation_type: "python"` |
| `dataFlowId` / `dataFlowGroup` | `data_flow_id` / `data_flow_group` |

## Legacy standard (single source to single target)

```json
{
    "dataFlowId": "customers_bronze_legacy",
    "dataFlowGroup": "retail_bronze",
    "dataFlowType": "standard",
    "sourceSystem": "retail_app",
    "sourceType": "delta",
    "sourceViewName": "v_customers",
    "sourceDetails": {
        "database": "{bronze_schema}",
        "table": "customers_raw",
        "cdfEnabled": true
    },
    "mode": "stream",
    "targetFormat": "delta",
    "targetDetails": {
        "table": "customers_bronze",
        "tableProperties": { "delta.enableChangeDataFeed": "true" }
    },
    "cdcSettings": {
        "keys": ["customer_id"],
        "sequence_by": "updated_at",
        "scd_type": "1"
    },
    "dataQualityExpectationsEnabled": true,
    "dataQualityExpectationsPath": "customers_dqe.json",
    "quarantineMode": "table",
    "quarantineTargetDetails": {
        "targetFormat": "delta",
        "table": "customers_quarantine"
    }
}
```

When `quarantineMode` is `off`, leave `quarantineTargetDetails` out. Do not write it as `{}`. When it is `table`, it must include `targetFormat` and `table`.

## Legacy source types

| `sourceType` | Required `sourceDetails` |
|--------------|-------------------------|
| `cloudFiles` | `path`, `readerOptions` with `cloudFiles.format` |
| `delta` | `database`, `table`; optional `cdfEnabled`, `selectExp`, `whereClause` |
| `deltaJoin` | `sources` (each with `alias`, `database`, `table`, `mode`), `joinType`, `joinCondition` |
| `kafka` | `readerOptions` with `kafka.bootstrap.servers` |

Camel-case options such as `cloudFiles.schemaLocation` keep their Spark names.

## Legacy flow (multi-source and staging)

```json
{
    "dataFlowId": "orders_silver_legacy",
    "dataFlowGroup": "retail_silver",
    "dataFlowType": "flow",
    "targetFormat": "delta",
    "targetDetails": {
        "table": "orders_silver",
        "tableProperties": { "delta.enableChangeDataFeed": "true" }
    },
    "cdcSettings": {
        "keys": ["order_id"],
        "sequence_by": "updated_at",
        "scd_type": "2"
    },
    "dataQualityExpectationsEnabled": false,
    "quarantineMode": "off",
    "flowGroups": [
        {
            "flowGroupId": "orders_silver_main",
            "stagingTables": {
                "orders_staging": { "type": "ST" }
            },
            "flows": {
                "f_orders_web": {
                    "flowType": "append_view",
                    "flowDetails": { "targetTable": "orders_staging", "sourceView": "v_orders_web" },
                    "views": {
                        "v_orders_web": {
                            "mode": "stream",
                            "sourceType": "delta",
                            "sourceDetails": { "database": "{bronze_schema}", "table": "orders_web_bronze", "cdfEnabled": true }
                        }
                    }
                },
                "f_orders_merge": {
                    "flowType": "merge",
                    "flowDetails": { "targetTable": "{silver_schema}.orders_silver", "sourceView": "orders_staging" }
                }
            }
        }
    ]
}
```

Flow types:

- `append_view`: append rows from a view to a target or staging table.
- `append_sql`: append rows produced by a SQL file (`sqlPath` in `flowDetails`).
- `merge`: apply CDC from a view or staging table to the target.

Staging table types are `ST` (streaming table) and `MV` (materialized view).

## Legacy materialized view

```json
{
    "dataFlowId": "sales_summary_legacy",
    "dataFlowGroup": "retail_gold",
    "dataFlowType": "materialized_view",
    "materializedViews": {
        "sales_summary": {
            "sqlStatement": "SELECT channel, SUM(order_total) AS total_sales FROM {silver_schema}.orders_silver WHERE __END_AT IS NULL GROUP BY channel",
            "tableDetails": {
                "database": "{gold_schema}",
                "clusterByColumns": ["channel"],
                "comment": "Sales by channel"
            },
            "dataQualityExpectationsEnabled": false,
            "quarantineMode": "off"
        }
    }
}
```

Use one of `sourceView`, `sqlPath`, or `sqlStatement` per materialized view. Several views can share one spec.

## Legacy versioning

Older legacy specs can be loaded by a newer framework through data flow spec versioning. A spec opts in with `"dataFlowVersion": "<version>"`, or the pipeline bundle sets `dataflow_spec_version` in `src/pipeline_configs/global.json` (or `global.yaml`) for every spec. It is not a key in the pipeline resource's `configuration:` block. The framework then applies the mapping file `src/lakeflow_framework/config/default/dataflow_spec_mapping/<version>/dataflow_spec_mapping.json`, which uses the operations `rename_all`, `rename_specific`, `move`, and `delete`. Specs do not carry mappings themselves. Do not invent a version or mapping block: see `docs/source/features/environments/versioning-dataflow-specs.rst` for the available versions and the mapping format. New specs do not need this.

A legacy spec opts in to a mapping version (excerpt):

```json
{
    "dataFlowId": "customers_bronze",
    "dataFlowGroup": "retail_bronze",
    "dataFlowType": "standard",
    "dataFlowVersion": "0.1.0",
    "sourceType": "delta",
    "targetFormat": "delta",
    "targetDetails": { "table": "customers_bronze", "cdcApplyChanges": { "keys": ["customer_id"] } }
}
```

The framework's `0.1.0` mapping file then rewrites the old keys before validation, for example `cdcApplyChanges` to `cdcSettings`:

```json
{
    "global": {
        "rename_all": { "cdcApplyChanges": "cdcSettings" },
        "rename_specific": { "targetDetails.topic": "targetDetails.name" },
        "move": { "targetDetails.topic": "targetDetails.kafkaOptions.topic" }
    }
}
```

## Known legacy defects

Do not copy these patterns into new work:

- `"quarantineTargetDetails": {}`. An empty object is present, so the validator requires `targetFormat` and reports an error. Omit the key when there is no quarantine.
- `"framework.sourcePath": "/Workspace/${var.framework_source_path}"`. The variable already starts with `/Workspace/`.
- `framework.logLevel` (use `logLevel`), `operationalMetadata: {"enabled": ...}` (use `features.operationalMetadataEnabled` in nodespec), and a `parallelization` block (not a framework setting).
