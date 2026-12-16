# Nodespec Patterns

Common pipeline shapes, each as a short nodespec fragment. Worked, validated specs are in `examples/retail_pipeline/`. Field details are in `nodespec-reference.md`.

Choose a pattern by what the data does, not by layer:

| Need | Pattern |
|------|---------|
| Land files as they arrive | Cloud files ingestion |
| Keep the latest row per key | CDC SCD Type 1 |
| Keep history per key | CDC SCD Type 2 |
| Combine several sources into one table | Multi-source fan-in |
| Enrich a stream with a dimension | Stream-static join |
| Clean or reshape before a table | Chained transformations |
| Aggregate for reporting | Materialized view |
| Load periodic full extracts | Snapshot CDC (periodic or historical) |
| Route bad rows aside | Quarantine |
| Migrate an existing table | Table migration |
| Many similar tables | Templates |

## Cloud files ingestion (Auto Loader)

```json
{
    "name": "v_customers_landing",
    "node_type": "source",
    "source_type": "cloud_files",
    "config": {
        "path": "{landing_path}/customers/",
        "reader_options": {
            "cloudFiles.format": "json",
            "cloudFiles.schemaLocation": "{checkpoint_path}/customers"
        },
        "schema_path": "customers_schema.json"
    }
}
```

Full example: `examples/retail_pipeline/src/dataflows/retail_bronze/dataflowspec/customers_bronze_main.json`.

## CDC SCD Type 1 (keep latest)

```json
"cdc_settings": {
    "keys": ["customer_id"],
    "sequence_by": "updated_at",
    "scd_type": "1",
    "apply_as_deletes": "operation = 'DELETE'",
    "except_column_list": ["operation"]
}
```

Use `ignore_null_updates: true` when a partial update should not blank out existing values.

## CDC SCD Type 2 (keep history)

```json
"cdc_settings": {
    "keys": ["order_id"],
    "sequence_by": "updated_at",
    "scd_type": "2",
    "except_column_list": ["updated_at"],
    "ignore_null_updates": true
}
```

SCD2 targets add `__START_AT` and `__END_AT` columns. Current rows have `__END_AT IS NULL`. Downstream materialized views filter on that.

## Multi-source fan-in

Two or more sources appended into one staging table, then merged into a history table. This is the recommended way to combine sources: the staging target is append-only, and the CDC target reads the staging table through an internal source.

```json
{ "name": "orders_staging", "node_type": "target",
  "config": { "table": "orders_staging",
              "sources": ["v_orders_web_clean", "v_orders_pos_clean"] } },
{ "name": "v_orders_staging", "node_type": "source", "source_type": "delta",
  "config": { "mode": "stream", "table": "orders_staging", "as_view": false } },
{ "name": "target_orders_silver", "node_type": "target",
  "config": { "database": "{silver_schema}", "table": "orders_silver",
              "cdc_settings": { "keys": ["order_id"], "sequence_by": "updated_at", "scd_type": "2" },
              "sources": ["v_orders_staging"] } }
```

The staging target and the staging read have no `database`, and the read has no `cdf_enabled`. The staging table lands in the pipeline's default schema, which the scaffold sets to the layer schema (`{silver_schema}` here). The framework sees that `orders_staging` is produced in the same spec and reads it by that bare name (`as_view: false`), the same shape as the framework's multi-source streaming pattern sample. If the pipeline's default schema is not the layer schema, the bare read does not find the table. Do not read the staging table's change data feed unless the staging target sets `delta.enableChangeDataFeed`.

Every source must produce the same columns, in any order, because the flows append into one table. Add or remove a source by editing its `sources` entry. Pin flow names with `{ "view": "...", "flow": "..." }` if they must stay stable across edits. Full example: `examples/retail_pipeline/src/dataflows/retail_silver/dataflowspec/orders_silver_main.json`.

## Stream-static join

Stream from a fact table, join a static dimension, then write.

```json
{
    "name": "v_orders_enriched",
    "node_type": "source",
    "source_type": "delta_join",
    "config": {
        "sources": [
            { "database": "{silver_schema}", "table": "orders_silver", "alias": "o", "cdf_enabled": false, "join_mode": "stream" },
            { "database": "{silver_schema}", "table": "customers_dim", "alias": "c", "cdf_enabled": false, "join_mode": "static" }
        ],
        "joins": [ { "join_type": "left", "condition": "o.customer_id = c.customer_id" } ],
        "select_exp": ["o.order_id", "o.order_total", "c.full_name", "c.country_code"]
    }
}
```

Use `join_mode: "static"` for dimension tables that do not need to stream. Use `"stream"` for the side that drives the output.

## Chained transformations

A SQL step, then a Python step, then a SQL step. Name each upstream explicitly. The Python module name below is illustrative.

```json
{ "name": "v_clean", "node_type": "transformation", "transformation_type": "sql",
  "config": { "sql_statement": "SELECT * FROM STREAM(v_orders_web) WHERE order_id IS NOT NULL" } },
{ "name": "v_enrich", "node_type": "transformation", "transformation_type": "python",
  "config": { "source": "v_clean", "python_module": "retail_transforms.add_tax" } },
{ "name": "v_shape", "node_type": "transformation", "transformation_type": "sql",
  "config": { "sql_statement": "SELECT order_id, customer_id, order_total FROM STREAM(v_enrich)" } }
```

The target lists only the last step: `"sources": ["v_shape"]`. Python callables take a DataFrame and return one. With `function_path`, the file must define `apply_transform(df)`. With `python_module`, the value names the function itself (`retail_transforms.add_tax` loads `add_tax` from `src/python/retail_transforms.py`). When `tokens` are set, the function also receives them: `(df, tokens)`.

## Materialized view (gold)

```json
{
    "name": "target_sales_summary",
    "node_type": "target",
    "config": {
        "database": "{gold_schema}",
        "table": "sales_summary",
        "table_type": "mv",
        "sql_statement": "SELECT channel, CAST(updated_at AS DATE) AS order_date, SUM(order_total) AS total_sales FROM {silver_schema}.orders_silver WHERE __END_AT IS NULL GROUP BY channel, CAST(updated_at AS DATE)"
    }
}
```

To feed the view from a node instead of inline SQL, add a `sources` entry. Do not put a source view on the target. Use one MV target per spec file when it is fed by a node, and do not feed an MV and a streaming table from the same source node in one file ([#185](https://github.com/databricks-solutions/lakeflow_framework/issues/185), [#196](https://github.com/databricks-solutions/lakeflow_framework/issues/196)).

## Snapshot CDC

Historical snapshots (files or tables the framework reads directly):

```json
{
    "name": "target_customer_snapshot",
    "node_type": "target",
    "config": {
        "table": "customer_snapshot",
        "cdc_snapshot_settings": {
            "keys": ["customer_id"],
            "scd_type": "2",
            "snapshot_type": "historical",
            "source_type": "file",
            "source": {
                "format": "csv",
                "path": "{landing_path}/snapshot_customer/customer_{version}.csv",
                "reader_options": { "header": "true" },
                "version_type": "timestamp",
                "datetime_format": "%Y_%m_%d"
            }
        }
    }
}
```

Periodic snapshots read a source node instead. Set `snapshot_type: "periodic"`, chain the source through `sources`, and omit `source_type` and `source`.

## Quarantine

Flag bad rows in place (no side table):

```json
"data_quality": {
    "enabled": true,
    "expectations_path": "customers_dqe.json",
    "quarantine": { "mode": "flag" }
}
```

Route bad rows to a side table:

```json
"data_quality": {
    "enabled": true,
    "expectations_path": "customers_dqe.json",
    "quarantine": {
        "mode": "table",
        "target": { "target_format": "delta", "database": "{bronze_schema}", "table": "customers_quarantine" }
    }
}
```

Omit `quarantine` altogether for no quarantine. Do not write an empty `quarantine` object.

## Table migration

Move an existing table into the pipeline without losing its history:

```json
"table_migration": {
    "enabled": true,
    "catalog_type": "hms",
    "auto_starting_versions_enabled": true,
    "source": { "database": "legacy_db", "table": "old_customer", "except_columns": ["_metadata"] }
}
```

Use `catalog_type: "uc"` when the source is another Unity Catalog table. Migration targets are streaming tables only.

## Expectations file

Used by `expectations_path`. Three lists control the action on a failing row:

```json
{
    "expect": [
        { "name": "customer_id_not_null", "constraint": "customer_id IS NOT NULL", "tag": "completeness", "enabled": true }
    ],
    "expect_or_drop": [
        { "name": "valid_country", "constraint": "country_code IN ('AU', 'NZ', 'US', 'GB')", "tag": "validity", "enabled": true }
    ],
    "expect_or_fail": [
        { "name": "unique_key_present", "constraint": "customer_id IS NOT NULL", "tag": "integrity", "enabled": true }
    ]
}
```

- `expect`: record the violation and keep the row.
- `expect_or_drop`: drop the row.
- `expect_or_fail`: stop the pipeline.

## Templates

Use a template when many tables share one shape. Define the template once in `src/templates/`, then list the tables as `parameter_sets`:

```json
{
    "template": "cdc_ingestion_template",
    "parameter_sets": [
        { "dataFlowId": "products_bronze", "sourceTable": "products_raw", "targetTable": "products_bronze",
          "schemaPath": "products_schema.json", "keys": ["product_id"], "sequenceBy": "updated_at" },
        { "dataFlowId": "stores_bronze", "sourceTable": "stores_raw", "targetTable": "stores_bronze",
          "schemaPath": "stores_schema.json", "keys": ["store_id"], "sequenceBy": "updated_at" }
    ]
}
```

Template definitions use `${param.<name>}` placeholders and the `parameters` block. See `examples/retail_pipeline/src/templates/cdc_ingestion_template.json`.

Shared values go in `global_defaults`. Each parameter set is merged over them, and per-set keys win:

```json
{
    "template": "cdc_ingestion_template",
    "global_defaults": { "sequenceBy": "updated_at" },
    "parameter_sets": [
        { "dataFlowId": "products_bronze", "sourceTable": "products_raw", "targetTable": "products_bronze",
          "schemaPath": "products_schema.json", "keys": ["product_id"] }
    ]
}
```

One parameter set gives one data flow. To feed **one** target from a list of similar sources (multi-source streaming), use `$for_each` in the template definition instead of several parameter sets that write the same table. `$for_each` names a `list` parameter, `as` names the item, and `${<as>.<field>}` reads item fields. It works only in nodespec template bodies: as an item of `nodes` (with `node`), or as the value of an array such as `target.config.sources` (with `value`). Nested `$for_each` is not supported.

```json
"nodes": [
    { "$for_each": "sources", "as": "src",
      "node": { "name": "v_${src.sourceTable}", "node_type": "source", "source_type": "cloud_files",
                "config": { "path": "${src.filePath}", "schema_path": "${param.schemaPath}",
                            "reader_options": "${param.readerOptions}" } } },
    { "name": "target_${param.targetTable}", "node_type": "target",
      "config": { "table": "${param.targetTable}",
                  "sources": { "$for_each": "sources", "as": "src",
                               "value": { "view": "v_${src.sourceTable}", "flow": "f_${src.sourceTable}" } } } }
]
```

Declare `"sources": { "type": "list", "required": true }` in `parameters`. The full reference is `docs/source/features/metadata/templates.rst` in the framework repository.

## YAML specs

Any spec, template, or usage file can be YAML instead of JSON (`*_main.yaml`). The keys are the same:

```yaml
data_flow_id: customers_bronze
data_flow_group: retail_bronze
nodes:
  - name: v_customers_raw
    node_type: source
    source_type: cloud_files
    config:
      path: "{landing_path}/customers/"
      schema_path: customers_schema.json
      reader_options:
        cloudFiles.format: json
  - name: target_customers_bronze
    node_type: target
    config:
      database: "{bronze_schema}"
      table: customers_bronze
      sources: [v_customers_raw]
```

Quote values that start with `{`, because YAML reads an unquoted `{` as an inline mapping.
