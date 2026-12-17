# Example Prompts

Prompts you can give your assistant once the skill is installed. Each one lists what the assistant should produce. Replace the table and column names with your own.

## Bronze ingestion

### Delta source with SCD Type 1

```
Create a bronze Data Flow Spec that reads the raw_customers Delta table from
main.retail as a stream, applies SCD Type 1 keyed on customer_id, and
sequences by updated_at. Write to customers_bronze in main.retail_bronze.
```

**Produces:** nodespec spec with a `delta` source node and a `target` node whose `cdc_settings` has `scd_type: "1"`.

### Auto Loader (cloud files)

```
Ingest CSV files from /Volumes/main/landing/orders into orders_bronze using
Auto Loader. Enforce the schema in a JSON schema file.
```

**Produces:** spec with a `cloud_files` source whose `reader_options` set `cloudFiles.format` to `csv` and `cloudFiles.schemaLocation`, plus a StructType schema file under `schemas/`.

### Template with parameter sets

```
Create one reusable bronze CDC template, then generate parameter sets for
raw_customers, raw_orders, and raw_products, each keyed on its id column.
```

**Produces:** a template definition under `templates/` and a template usage spec with one parameter set per table.

## Silver transforms

### Fan-in from two sources

```
Merge web_orders and pos_orders from bronze into orders_silver with SCD Type 2
on order_id, tracking history on order_total and channel.
```

**Produces:** a staging target that takes both sources in `sources`, a change-data-feed source over the staging table, and an SCD2 target with `track_history_column_list`.

### Stream-static join

```
Join the streaming orders_silver table to the static customers_dim table on
customer_id, and write the result to orders_enriched_silver.
```

**Produces:** a `delta_join` source with the stream and static sides, then a target.

### Chained SQL transformations

```
Clean orders by casting order_total to decimal(12,2) and dropping null
order_id, then aggregate daily totals per channel.
```

**Produces:** two `transformation` nodes with `sql_statement`, chained in order, then a target.

### Python transform

```
Add a Python transform that standardises customer addresses before the
silver target.
```

**Produces:** a `transformation` node with `python` type and `config.source`, plus a stub at `src/python/<name>_transforms.py` with an `apply_transform(df)` function.

## Gold

### Materialized view

```
Build a gold materialized view of daily sales by channel from
orders_silver, using only current rows.
```

**Produces:** a `target` node with `table_type: "mv"` and a `sql_statement` that filters `__END_AT IS NULL`.

## Change data capture

### Deletes

```
Apply deletes from the CDC feed using the is_deleted flag, keyed on
customer_id.
```

**Produces:** `cdc_settings.apply_as_deletes` set to the condition, with the keys and sequence column.

### Snapshot CDC

```
Load a daily snapshot of the product catalogue from CSV files, each file is a
full snapshot. Track history with SCD Type 2.
```

**Produces:** `cdc_snapshot_settings` in historical mode, pointing at the snapshot path.

## Data quality

### Expectations

```
Add data quality checks to customers: customer_id must not be null (drop the
row), and email must match a basic address pattern (warn only).
```

**Produces:** an expectations JSON file with `expect_or_drop` and `expect` rules, and `data_quality.expectations_path` on the target.

### Quarantine

```
Quarantine rows that fail the customer checks into a customers_quarantine
table instead of dropping them.
```

**Produces:** `data_quality.quarantine` with `mode: "table"` and a `target` table. The spec omits `quarantine` when it is not used.

## Migration

### Table migration

```
Migrate legacy_db.old_customers into main.retail_bronze.customers_bronze,
keeping the existing history.
```

**Produces:** `table_migration` with `enabled`, `catalog_type`, and `source` settings on the target.

## Bundles and deployment

### New bundle from requirements

```
Use this requirements doc to build a new bronze bundle named retail in main.retail,
with dev and prod environments. [attach the doc]
```

**Produces:** the specs, schemas, and expectations from the document, plus the bundle boilerplate from `scripts/scaffold_lakeflow_bundle.py --name retail --group retail_bronze --catalog main --schema retail --environments dev,prod`. The assistant lists any columns or keys it could not confirm as assumptions.

### Validate before deploying

```
Check the retail_bronze bundle for problems before I deploy it.
```

**Produces:** the output of the framework's `scripts/validate_dataflows.py` against the JSON schemas, with any failures explained and fixed. If no framework checkout is available, it asks for the path. It also checks `sources` wiring and file references by hand, because the validator does not check them yet.

### Filtered deployment

```
Show me the pipeline configuration to deploy only the customers_bronze
flow group.
```

**Produces:** the `pipeline.dataFlowGroupFilter` setting in the pipeline resource. The skill's `references/bundle-and-config.md` lists the other filter keys.

## Questions

```
What is the difference between SCD Type 1 and Type 2 in the framework?
```

**Produces:** an answer from `references/patterns.md` and `references/nodespec-reference.md`, not a spec.
