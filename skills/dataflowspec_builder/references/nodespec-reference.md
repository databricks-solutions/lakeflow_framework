# Nodespec Reference

Field reference for `nodespec` Data Flow Specs. The authoritative schema is `src/lakeflow_framework/schemas/spec_nodespec.json` in the framework repository. Use this file to pick fields. Validate the final spec with the framework validator, `scripts/validate_dataflows.py` (see `bundle-and-config.md`).

## Spec envelope

| Field | Required | Notes |
|-------|----------|-------|
| `data_flow_id` | Yes | Unique id for the dataflow. |
| `data_flow_group` | Yes | Group for the dataflow. Maps to a pipeline filter. |
| `nodes` | Yes | Non-empty array of nodes. |
| `data_flow_type` | No | Omit it, or set `"nodespec"`. Any other value is rejected. |
| `data_flow_version` | No | Spec version string, for migration. |
| `tags` | No | Free-form object. |
| `features` | No | Feature flags. Use `"operationalMetadataEnabled": false` to turn off operational metadata. |

Keys are `snake_case`. Keep the spec flat: nodes are listed top to bottom in data-flow order.

## Node envelope

Every node has `name`, `node_type`, and (except targets) a kind field. Optional on every node: `enabled` (default `true`; currently ignored on materialized view targets, see [#197](https://github.com/databricks-solutions/lakeflow_framework/issues/197)) and `output_view_name` (sources and transformations only, overrides the generated view name).

| `node_type` | Kind field | Allowed values | Creates |
|-------------|-----------|----------------|---------|
| `source` | `source_type` | `delta`, `cloud_files`, `batch_files`, `delta_join`, `kafka`, `sql`, `python` | A view |
| `transformation` | `transformation_type` | `sql`, `python` | A view |
| `target` | `target_type` (optional, default `delta`) | `delta`, `delta_sink`, `foreach_batch_sink`, `custom_python_sink`, `kafka_sink` | A table or sink |

Node names must be unique inside the spec. A source or transformation becomes a view named after its node, with a `v_` prefix added when the name does not already start with `v_` (node `orders_clean` gives view `v_orders_clean`). `output_view_name` overrides this. SQL must use the view name.

The framework picks the spec target (the table that drives the main flow) automatically. Other targets become staging tables. Do not mark a primary target.

## Wiring nodes together

- A **target** lists what feeds it in `config.sources`. Each item is an upstream node name, or `{ "view": "<node>", "flow": "<flow name>" }` to pin a flow name.
- A **SQL transformation** names its inputs in the SQL: `FROM STREAM(v_customer)` for streaming, or `FROM {<layer>_schema}.<table>` for a table. Do not use the deprecated `live.` prefix.
- A **Python transformation** names its upstream node in `config.source`. Set it whenever you chain transformations.
- A **source** names what it reads (`database` and `table`, `path`, or `reader_options`).

Flow names default to `f_<node name>`. Pin the flow name with the object form if a flow must keep a stable name. Renaming a flow forces a full refresh of that flow.

## Source nodes

### `delta`

| Field | Notes |
|-------|-------|
| `table` | Required. Source table name. |
| `database` | Schema that holds `table`. |
| `table_path` | Alternative to `database` and `table`. |
| `mode` | `stream` (default) or `batch`. |
| `cdf_enabled` | Read the Change Data Feed. The source table must have `delta.enableChangeDataFeed` set. When a target in the same bundle writes that table, set it in that target's `table_properties`. |
| `cdf_change_type_override` | Subset of `insert`, `update_postimage`, `delete`. |
| `select_exp`, `where_clause` | Arrays of SQL expressions. |
| `schema_path` | `.json` or `.ddl` file. |
| `reader_options` | Object of Spark reader options. |
| `python_transform` | Object with `function_path` or `python_module`. Prefer a transformation node instead. |
| `as_view` | Default `true`. Set `false` to read the table straight into the consuming flow with no intermediate view. |

### `cloud_files` (Auto Loader)

| Field | Notes |
|-------|-------|
| `path` | Required. Directory or glob to ingest. |
| `reader_options` | Required. Must include `cloudFiles.format`. Keys keep their Spark names, for example `cloudFiles.schemaLocation`. |
| `mode`, `select_exp`, `where_clause`, `schema_path`, `python_transform` | As for `delta`. |

Set `cloudFiles.schemaLocation` to a persistent path (for example, a Unity Catalog volume) so Auto Loader keeps its inferred schema between runs.

### `batch_files`

Reads files once. Required: `path`, `reader_options`. Optional: `format` (`csv`, `json`, `parquet`, `text`, `xml`) and the shared fields. Default `mode` is `batch`.

### `kafka`

Required: `reader_options` with `kafka.bootstrap.servers`. Typical options: `subscribe`, `startingOffsets`, `kafka.security.protocol`. Secrets go in `${secret.<alias>}` (see `bundle-and-config.md`).

### `delta_join`

Joins several Delta sources into one view.

- `config.sources`: required. Each item needs `database`, `table`, `alias`, `cdf_enabled`, and `join_mode` (`stream` or `static`).
- `config.joins`: required. Each item needs `join_type` (`left` or `inner`) and `condition`.
- Optional: `select_exp`, `where_clause`, `mode`.

### `sql` and `python` sources

These embed transformation logic in a source. They still work but the framework warns about them. Use a transformation node instead.

## Transformation nodes

### `sql`

Exactly one of `sql_path` or `sql_statement`. Optional `mode`.

```json
{
    "name": "v_orders_clean",
    "node_type": "transformation",
    "transformation_type": "sql",
    "config": {
        "sql_statement": "SELECT order_id, customer_id, CAST(amount AS DECIMAL(12,2)) AS amount, load_timestamp FROM STREAM(v_orders_raw) WHERE amount IS NOT NULL"
    }
}
```

### `python`

Exactly one of `function_path` (a `.py` file) or `python_module` (dotted `module.function`). Optional `source` (upstream node name), `mode`, and `tokens`. The callable is `apply_transform(df)` or `apply_transform(df, tokens)`.

For reusable Python modules, put them in `src/python/` in the pipeline bundle and reference them with `python_module`. Do not use `src/extensions/`. That path was deprecated in v0.13.0.

## Target nodes

### Delta targets (`target_type: delta`, the default)

| Field | Notes |
|-------|-------|
| `table` | Required. |
| `database` | Target schema. Use a substitution token, for example `{silver_schema}`. |
| `table_type` | `st` (streaming table, default) or `mv` (materialized view). |
| `schema_path` | `.json` StructType or `.ddl`. |
| `path` | External location. |
| `table_properties` | String-to-string map. |
| `partition_columns` or `cluster_by_columns` | Mutually exclusive. |
| `cluster_by_auto` | Boolean. Enables automatic liquid clustering. |
| `comment`, `spark_conf`, `row_filter` | Table settings. |
| `config_flags` | Array. Use `["disable_operational_metadata"]` to skip operational metadata on this table. |
| `once` | Run the flow to this target once. Streaming tables only. |
| `cdc_settings` | Streaming tables only. See CDC below. |
| `cdc_snapshot_settings` | Streaming tables only. See snapshot CDC below. |
| `table_migration` | Streaming tables only. See below. |
| `data_quality` | See data quality below. |
| `sources` | What feeds the target. |

Streaming tables and materialized views accept different fields. The schema enforces this.

- Materialized views (`table_type: "mv"`) accept `sql_path` or `sql_statement`, `refresh_policy` (`auto`, `incremental`, `incremental_strict`, `full`), and `private`. They do not accept `cdc_settings`, `cdc_snapshot_settings`, `table_migration`, or `once`.
- Streaming tables do not accept `sql_path`, `sql_statement`, `refresh_policy`, or `private`.

### CDC (`cdc_settings`)

| Field | Required | Notes |
|-------|----------|-------|
| `keys` | Yes | Array of key columns. |
| `sequence_by` | Yes | Column that orders change events. |
| `scd_type` | Yes | `"1"` or `"2"` (string). |
| `apply_as_deletes` | No | SQL predicate that marks a row as a delete, for example `"operation = 'DELETE'"`. |
| `where` | No | Filter applied to change events. |
| `ignore_null_updates` | No | Boolean. Nulls in updates do not overwrite existing values. |
| `ignore_null_updates_column_list` | No | Only these columns ignore nulls. |
| `ignore_null_updates_except_column_list` | No | All columns except these ignore nulls. |
| `except_column_list` | No | Columns excluded from the upsert. |
| `columns_to_update` | No | String naming an array column of per-event columns to write. |
| `track_history_column_list` | No | SCD2 only. Columns to track history for. |
| `track_history_except_column_list` | No | SCD2 only. Columns excluded from history tracking. |

The schema does not define a `soft_delete` key. Model deletes with `apply_as_deletes`.

### Snapshot CDC (`cdc_snapshot_settings`)

Two modes, set by `snapshot_type`.

- **`historical`**: the target reads the snapshot files or table itself. Set `source_type` (`file` or `table`) and a `source` object. No source node is needed. Required: `keys`, `scd_type`, `snapshot_type`, `source_type`, `source`.
- **`periodic`**: the target reads an upstream source node through `sources`. Do not set `source_type` or `source`.

For `file` sources, `source` needs `path` and `format`. The path may contain a `{version}` token, and `datetime_format` parses it. For `table` sources, `source` needs `table`, and optionally `version_column`, `version_type`, and `starting_version`.

### Data quality and quarantine (`data_quality`)

```json
"data_quality": {
    "enabled": true,
    "expectations_path": "orders_dqe.json",
    "quarantine": {
        "mode": "table",
        "target": {
            "target_format": "delta",
            "database": "{silver_schema}",
            "table": "orders_quarantine"
        }
    }
}
```

- `expectations_path` is required when `data_quality` is present. `enabled` defaults to `true`.
- `quarantine` is optional. Omit it for no quarantine. Do not write `"quarantine": {}`, and do not write `quarantineTargetDetails: {}`. Both are invalid.
- `quarantine.mode`: `flag` marks bad rows in place, `table` routes them to a side table.
- `quarantine.target` is required when `mode` is `table`. Only `delta` is supported. `table` is the quarantine table name. `database` defaults to the target database when omitted.

Expectations file format (`expect`, `expect_or_drop`, `expect_or_fail` lists, each item with `name` and `constraint`) is covered in `patterns.md`.

### Table migration (`table_migration`)

Required: `enabled`, `catalog_type` (`hms` or `uc`), `source` (with `database` and `table`). Optional: `auto_starting_versions_enabled` (default `true`), and `select_exp`, `where_clause`, `except_columns` on `source`.

### Sinks

`delta_sink`, `kafka_sink`, `foreach_batch_sink`, and `custom_python_sink` use flat fields: `name`, `sink_type`, `sink_config`, `sink_options`, and `sources`. The sink redesign is pending, so these fields may change.

## Conversion behaviour (for reviewing generated output)

- The framework turns the graph into its internal flow format at build time, so all features work the same as in the legacy formats.
- A target that another node consumes becomes a staging table. The terminal target becomes the main table.
- Each entry in `sources` becomes a flow. The flow type is `merge` when the target has `cdc_settings`, otherwise `append_view`.
- Each `table_type: "mv"` target becomes its own materialized view. Keep each MV fed by a node in its own spec file: MV targets that share source views ([#185](https://github.com/databricks-solutions/lakeflow_framework/issues/185)), or share a source node with a streaming table target ([#196](https://github.com/databricks-solutions/lakeflow_framework/issues/196)), fail with `Cannot redefine dataset`.

See `legacy-specs.md` for the legacy-to-nodespec mapping, and the framework reference at `docs/source/build/spec-reference/nodespec.rst` for the full list.
