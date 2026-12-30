"""Check that upgraded pipelines continued from their existing state after a normal refresh.

usage: <venv>/bin/python verify.py <state_dir> <profile> <catalog.schema> [checks.json]

Generic checks:
  - every refreshed pipeline completed with full_refresh=False
  - every streaming flow the base update defined still exists under the same name,
    writes to the same table with the same flow type, and reads the same tables
    (followed through any views). Any difference is a FAIL.
  - views hold no state, so an added, removed, or changed view is a WARN that says
    what happens to the data, not a FAIL. New streaming flows are INFO.
  - every table the base update defined is still defined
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


def warn(msg):
    print("WARN " + msg)


def definitions(profile, pipeline_id):
    """{update_id: {"flows": {name: flow}, "datasets": {name: type}}} from the pipeline event log.

    A flow is {"type", "output", "inputs"}. Views appear as flows of type VIEW whose
    output is the view. The REST events API is used because
    ``databricks pipelines list-pipeline-events`` drops the event ``details``.
    """
    events, token = [], None
    while True:
        path = f"/api/2.0/pipelines/{pipeline_id}/events?max_results=250"
        if token:
            path += f"&page_token={token}"
        out = subprocess.run(
            ["databricks", "api", "get", path, "--profile", profile], check=True, capture_output=True, text=True).stdout
        page = json.loads(out or "{}")
        events += page.get("events", [])
        token = page.get("next_page_token")
        if not token:
            break
    defined = {}
    for e in events:
        origin, details = e.get("origin", {}), e.get("details", {})
        update = defined.setdefault(origin.get("update_id"), {"flows": {}, "datasets": {}})
        if e.get("event_type") == "flow_definition" and origin.get("flow_name"):
            d = details.get("flow_definition", {})
            update["flows"][origin["flow_name"]] = {
                "type": d.get("flow_type"),
                "output": d.get("output_dataset"),
                "inputs": sorted(d.get("input_datasets") or [])
            }
        elif e.get("event_type") == "dataset_definition" and origin.get("dataset_name"):
            update["datasets"][origin["dataset_name"]] = details.get("dataset_definition", {}).get("dataset_type")
    return defined


EXTERNAL = "<table outside the pipeline>"


def source_tables(flow, views, seen=()):
    """The tables a flow reads, following its inputs through views (views hold no state).

    The event log names only datasets defined in the pipeline. A view that reads a
    table outside the pipeline lists no inputs, so it counts as EXTERNAL. If an
    upgrade switches a stream to a different external table, the normal refresh
    itself fails with DIFFERENT_DELTA_TABLE_READ_BY_STREAMING_SOURCE, which the
    refresh check catches.
    """
    tables = set()
    for name in flow["inputs"]:
        if name in views and name not in seen:
            tables |= source_tables(views[name], views, seen + (name,)) or {EXTERNAL}
        else:
            tables.add(name)
    return tables


def compare(key, base, new):
    """Fail on changes that break streaming state; warn on view changes, which do not."""

    def split(update):
        views = {f["output"]: f for f in update["flows"].values() if f["type"] == "VIEW"}
        mvs = {
            n: f
            for n, f in update["flows"].items()
            if f["type"] != "VIEW" and update["datasets"].get(f["output"]) == "MATERIALIZED_VIEW"
        }
        streams = {n: f for n, f in update["flows"].items() if f["type"] != "VIEW" and n not in mvs}
        return views, mvs, streams

    b_views, b_mvs, b_streams = split(base)
    n_views, n_mvs, n_streams = split(new)
    check(base["flows"], f"{key}: base update has {len(b_streams)} streaming flows to compare")

    for name, bf in sorted(b_streams.items()):
        nf = n_streams.get(name)
        if not nf:
            check(
                False, f"{key}: streaming flow {name} is missing from the refresh. SDP keys a streaming "
                "checkpoint by flow name, so a renamed or removed flow loses its checkpoint: under a new "
                "name an append target reads its whole source again as duplicates, and an apply changes "
                "flow reprocesses everything")
            continue
        check(
            nf["output"] == bf["output"], f"{key}: streaming flow {name} writes to {nf['output']} "
            f"(base: {bf['output']})")
        check(
            nf["type"] == bf["type"], f"{key}: streaming flow {name} has flow type {nf['type']} "
            f"(base: {bf['type']})")
        b_src, n_src = source_tables(bf, b_views), source_tables(nf, n_views)
        why = (
            "" if b_src == n_src else ". The checkpoint records which table a stream reads, so a different "
            "table fails with DIFFERENT_DELTA_TABLE_READ_BY_STREAMING_SOURCE")
        check(b_src == n_src, f"{key}: streaming flow {name} reads tables {sorted(n_src)} (base: {sorted(b_src)}){why}")
        if b_src == n_src and bf["inputs"] != nf["inputs"]:
            warn(
                f"{key}: streaming flow {name} now reads {nf['inputs']} instead of {bf['inputs']}. It still "
                f"reads the same tables {sorted(n_src)}, so it keeps its checkpoint and continues from where "
                "it stopped. Rows already written are unchanged. New rows follow the changed views, and a "
                "column the views stop producing stays in the table, null for new rows")

    for name in sorted(set(n_streams) - set(b_streams)):
        print(
            f"INFO {key}: new streaming flow {name} into {n_streams[name]['output']}. It has no checkpoint "
            "yet, so it starts from the beginning of its source (for example a new quarantine flow "
            "backfills historical rows)")
    for name in sorted(set(b_mvs) - set(n_mvs)):
        warn(
            f"{key}: materialized view flow {name} is no longer defined. Materialized views hold no "
            "streaming checkpoint, so this only matters if the table itself is gone (see the table check)")

    for view in sorted(set(b_views) - set(n_views)):
        warn(
            f"{key}: view {view} was removed. Views hold no state: SDP inlines a view into each flow that "
            "reads it. Flows that read through it keep their checkpoints if they still read the same tables "
            "(checked above). New rows no longer get its logic, and a column it produced stays in the "
            "table, null for new rows")
    for view in sorted(set(n_views) - set(b_views)):
        warn(
            f"{key}: view {view} was added (reads {n_views[view]['inputs']}). Views hold no state, so flows "
            "that now read through it keep their checkpoints if they still read the same tables (checked "
            "above). Only new rows get its logic. Rows already written are unchanged")
    for view in sorted(set(b_views) & set(n_views)):
        if b_views[view]["inputs"] != n_views[view]["inputs"]:
            warn(
                f"{key}: view {view} now reads {n_views[view]['inputs']} instead of "
                f"{b_views[view]['inputs']}. Views hold no state; the flows that read it are checked "
                "above for the tables they read")

    for name, kind in sorted(base["datasets"].items()):
        if kind != "VIEW":
            check(name in new["datasets"], f"{key}: {kind.lower() if kind else 'dataset'} {name} still "
                  "defined")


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
        empty = {"flows": {}, "datasets": {}}
        compare(key, defined.get(result["base_update_id"], empty), defined.get(result["update_id"], empty))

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
