"""Check that upgraded pipelines continued from their existing state after a normal refresh.

usage: <venv>/bin/python verify.py <state_dir> <profile> <catalog.schema> [checks.json]

Generic checks:
  - every refreshed pipeline completed with full_refresh=False
  - every flow and dataset the base update defined is still defined by the refresh
    update (a rename or removal shows up as missing; new names are additive)
  - every table from the base run still exists and none lost rows
  - tgt_append_view_flow grew by exactly the 2 inserted rows (checkpoint resumed),
    when feature_samples_pipeline_general was refreshed

checks.json (optional, feature-specific) is a list of SQL assertions:
  [{"name": "...", "sql": "SELECT count(*) FROM {schema}.t", "expected": 3},
   {"name": "...", "sql": "...", "expected_sql": "SELECT count(*) FROM {schema}.src"}]
`{schema}` is replaced with <catalog.schema>. Each query must return one value.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ok = True


def check(cond, msg):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + msg)


def sql(profile, schema, query):
    out = subprocess.run(
        [sys.executable, os.path.join(HERE, "sql.py"), profile,
         query.format(schema=schema)],
        check=True,
        capture_output=True,
        text=True).stdout
    return json.loads(out)[0][0]


def definitions(profile, pipeline_id):
    """{update_id: set of defined flow and dataset names} from the pipeline event log.

    The CLI follows every page, so ``--max-results`` only sets the page size.
    """
    out = subprocess.run(
        [
            "databricks", "pipelines", "list-pipeline-events", pipeline_id, "--max-results", "250", "--profile",
            profile, "-o", "json"
        ],
        check=True,
        capture_output=True,
        text=True).stdout
    events = json.loads(out or "[]")
    events = events if isinstance(events, list) else events.get("events", [])
    defined = {}
    for e in events:
        origin = e.get("origin", {})
        if e.get("event_type") == "flow_definition" and origin.get("flow_name"):
            defined.setdefault(origin.get("update_id"), set()).add(f"flow {origin['flow_name']}")
        elif e.get("event_type") == "dataset_definition" and origin.get("dataset_name"):
            defined.setdefault(origin.get("update_id"), set()).add(f"dataset {origin['dataset_name']}")
    return defined


def main():
    state, profile, schema = sys.argv[1:4]
    checks_file = sys.argv[4] if len(sys.argv) > 4 else None
    before = json.load(open(f"{state}/counts_before.json"))
    after = json.load(open(f"{state}/counts_after.json"))
    refresh = json.load(open(f"{state}/refresh_results.json"))

    for key, result in sorted(refresh.items()):
        check(
            result["state"] == "COMPLETED" and not result["full_refresh"],
            f"{key}: normal refresh {result['state']} (full_refresh={result['full_refresh']})")
        if not result.get("base_update_id"):
            check(False, f"{key}: no base update recorded, cannot compare definitions")
            continue
        defined = definitions(profile, result["pipeline_id"])
        base, new = defined.get(result["base_update_id"], set()), defined.get(result["update_id"], set())
        missing = sorted(base - new)
        check(base and not missing, f"{key}: all {len(base)} base flows and datasets still defined {missing or ''}")
        if new - base:
            print(f"INFO {key}: new definitions (additive): {sorted(new - base)}")

    b, a = before["counts"], after["counts"]
    for label, skipped in (("base", before["skipped"]), ("after", after["skipped"])):
        if skipped:
            print(f"INFO unreadable tables ({label}), not counted: {sorted(skipped)}")
    missing = sorted(t for t in b if t not in a and t not in after["skipped"])
    check(not missing, f"every table from the base run still exists ({len(b)} tables) {missing or ''}")
    shrunk = sorted(t for t in b if t in a and a[t] < b[t])
    check(not shrunk, f"no table lost rows after the normal refresh {shrunk or ''}")
    print(f"INFO {sum(1 for t in b if a.get(t, 0) > b[t])} tables picked up the incremental rows")

    # A stream that kept its checkpoint picks up only the 2 inserted rows. One that
    # restarted from scratch would re-append everything.
    table = "tgt_append_view_flow"
    if "feature_samples_pipeline_general" in refresh and table in b:
        check(
            a.get(table) == b[table] + 2,
            f"{table}: {b[table]} to {a.get(table)} (expected +2 from the checkpoint, not a reprocess)")
    else:
        print(f"SKIP {table} checkpoint check: feature_samples_pipeline_general not refreshed")

    for c in json.load(open(checks_file)) if checks_file else []:
        got = sql(profile, schema, c["sql"])
        want = sql(profile, schema, c["expected_sql"]) if "expected_sql" in c else c["expected"]
        check(str(got) == str(want), f"{c['name']}: {got} (expected {want})")

    print("\nOVERALL:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
