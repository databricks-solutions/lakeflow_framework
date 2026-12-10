"""Row count of every non-internal table in a schema, in one session.

usage: <venv>/bin/python counts.py <profile> <catalog.schema> <out.json>

Writes {"counts": {table: rows}, "skipped": {table: error}}. Unreadable tables are
reported, not fatal, so one bad table does not hide the rest.
"""
import json
import re
import sys
import warnings

warnings.filterwarnings("ignore")
from databricks.connect import DatabricksSession


def main():
    profile, schema, out_path = sys.argv[1:4]
    if not re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", schema):
        sys.exit(f"invalid catalog.schema: {schema}")
    spark = DatabricksSession.builder.profile(profile).serverless(True).getOrCreate()
    catalog, name = schema.split(".")
    # SDP-internal `__<pipeline_id>_*` sink tables have no columns, so skip them.
    tables = [
        row[0] for row in spark.sql(
            f"SELECT table_name FROM {catalog}.information_schema.tables WHERE table_schema = '{name}' "
            "AND table_type <> 'VIEW' AND table_name NOT LIKE '\\_\\_%' ESCAPE '\\\\' ORDER BY 1").collect()
    ]
    counts, skipped = {}, {}
    for table in tables:
        try:
            counts[table] = spark.sql(f"SELECT count(*) FROM {schema}.`{table}`").collect()[0][0]
        except Exception as e:  # report and continue
            skipped[table] = str(e).splitlines()[0][:160]
    json.dump({"counts": counts, "skipped": skipped}, open(out_path, "w"), indent=1)
    print(f"{len(counts)} tables counted, {len(skipped)} skipped")
    for table, error in skipped.items():
        print(f"  skipped {table}: {error}")


if __name__ == "__main__":
    main()
