# Example Pipeline: Retail Medallion

Validated bronze, silver, and gold example specs in nodespec format (specs, schemas, expectations, and a template; no `databricks.yml` or resources). The source is `examples/retail_pipeline/` in the skill folder. Use it as the reference for layout and for how the pieces fit together.

The specs are validated against the framework's JSON schemas (`validate_dataflows.py`). They have not been deployed to a workspace from this repository, so treat the first deployment in your own workspace as your test.

## Layers

| Layer | Group | Spec | What it shows |
|-------|-------|------|---------------|
| Bronze | `retail_bronze` | `customers_bronze_main.json` | Auto Loader ingestion, SCD Type 1, expectations, quarantine table |
| Bronze | `retail_bronze` | `ingestion_main.json` | Reusing `cdc_ingestion_template.json` with parameter sets |
| Silver | `retail_silver` | `orders_silver_main.json` | Two sources fanned into one staging table, then SCD Type 2 |
| Gold | `retail_gold` | `sales_summary_main.json` | Materialized view over the current silver rows |

### Bronze: customers

The source is an Auto Loader stream. Expectations drop rows that fail the checks, and a quarantine table keeps them for review. Key lines from `customers_bronze_main.json`:

```json
{
    "name": "target_customers_bronze",
    "node_type": "target",
    "config": {
        "table": "customers_bronze",
        "cdc_settings": { "keys": ["customer_id"], "sequence_by": "updated_at", "scd_type": "1" },
        "data_quality": {
            "enabled": true,
            "expectations_path": "customers_dqe.json",
            "quarantine": {
                "mode": "table",
                "target": { "table": "customers_quarantine" }
            }
        }
    }
}
```

### Silver: orders from two sources

Two bronze streams are normalized separately, then fanned into one staging table. The SCD Type 2 target reads the staging table as a stream, so each order keeps its history.

Data path, in order:

1. `v_orders_web` (bronze stream) feeds `v_orders_web_clean`, a SQL transformation that casts and tags web orders.
2. `v_orders_pos` (bronze stream) feeds `v_orders_pos_clean`, which casts and tags point-of-sale orders the same way.
3. `orders_staging` is a target that takes both cleaned streams in `sources`.
4. `v_orders_staging` reads `orders_staging` back as a stream, directly from the table (`as_view: false`).
5. `orders_silver` is an SCD Type 2 target fed by `v_orders_staging`.

### Gold: daily sales

A materialized view reads only the current rows of the SCD2 table (`__END_AT IS NULL`) and aggregates them by channel and day.

## Template reuse

`src/templates/cdc_ingestion_template.json` defines a bronze CDC ingestion once. `ingestion_main.json` uses it with a parameter set per table, so adding a table means adding one parameter set, not a new spec.

## Validate

The example folder holds the dataflow specs, schemas, expectations, and one template only. It has no `databricks.yml`, resource file, or substitutions. To run it:

```bash
python <framework_checkout>/scripts/validate_dataflows.py examples/retail_pipeline/src/dataflows
```

To deploy, add `databricks.yml`, a pipeline resource file, and substitutions around `src/`. The scaffold script (`scripts/scaffold_lakeflow_bundle.py`) writes `databricks.yml`, the pipeline resource, and substitutions for a new bundle. Adjust the names to match `src/`. The skill's `references/bundle-and-config.md` lists the required files and path rules.
