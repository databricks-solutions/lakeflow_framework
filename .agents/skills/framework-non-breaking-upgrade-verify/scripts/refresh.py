"""Start a normal refresh (full_refresh=false) of each pipeline in parallel and wait.

usage: python refresh.py <profile> <pipeline_ids.txt> <out.json> <pipeline_key>...

Each result carries ``base_update_id``, the update the base framework ran, read from
``base_update_ids.txt`` next to ``pipeline_ids.txt`` (written by the ``base`` phase), so
``verify.py`` compares against the base run even when a refresh is retried.
"""
import json
import os
import subprocess
import sys
import time

TIMEOUT_SECONDS = 90 * 60
POLL_SECONDS = 20
TERMINAL = {"COMPLETED", "FAILED", "CANCELED"}


def cli(profile, *args):
    result = subprocess.run(["databricks", *args, "--profile", profile, "-o", "json"], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout or "{}")


def error_events(profile, pipeline_id, update_id):
    events = cli(
        profile, "pipelines", "list-pipeline-events", pipeline_id, "--filter", "level='ERROR'", "--max-results", "10")
    events = events if isinstance(events, list) else events.get("events", [])
    return [e.get("message", "") for e in events if e.get("origin", {}).get("update_id") == update_id]


def main():
    profile, ids_file, out_path, *keys = sys.argv[1:]
    ids = dict(line.split() for line in open(ids_file) if line.strip())
    base_file = os.path.join(os.path.dirname(ids_file), "base_update_ids.txt")
    base_ids = dict(line.split() for line in open(base_file) if line.strip()) if os.path.exists(base_file) else {}

    updates = {}
    for key in keys:
        pipeline_id = ids[key]
        base_update_id = base_ids.get(key)
        if not base_update_id:  # no base record: fall back to the latest update before this refresh
            latest = cli(profile, "pipelines", "get", pipeline_id).get("latest_updates") or [{}]
            base_update_id = latest[0].get("update_id")
        update = cli(profile, "pipelines", "start-update", pipeline_id, "--json", json.dumps({"full_refresh": False}))
        updates[key] = (pipeline_id, update["update_id"], base_update_id)
        print(f"started {key}: pipeline {pipeline_id} update {update['update_id']}", flush=True)

    results = {}
    deadline = time.time() + TIMEOUT_SECONDS
    while len(results) < len(updates) and time.time() < deadline:
        time.sleep(POLL_SECONDS)
        for key, (pipeline_id, update_id, base_update_id) in updates.items():
            if key in results:
                continue
            update = cli(profile, "pipelines", "get-update", pipeline_id, update_id)["update"]
            if update["state"] not in TERMINAL:
                continue
            results[key] = {
                "pipeline_id": pipeline_id,
                "update_id": update_id,
                "base_update_id": base_update_id,
                "state": update["state"],
                "full_refresh": update.get("full_refresh", False),
                "cause": update.get("cause"),
                "errors": [] if update["state"] == "COMPLETED" else error_events(profile, pipeline_id, update_id),
            }
            print(f"{key}: {update['state']} (full_refresh={update.get('full_refresh', False)})", flush=True)

    for key, (pipeline_id, update_id, base_update_id) in updates.items():
        if key not in results:
            results[key] = {
                "pipeline_id": pipeline_id,
                "update_id": update_id,
                "base_update_id": base_update_id,
                "state": "TIMEOUT",
                "full_refresh": False,
                "cause": None,
                "errors": []
            }

    json.dump(results, open(out_path, "w"), indent=1)
    failed = [key for key, value in results.items() if value["state"] != "COMPLETED"]
    for key in failed:
        print(f"FAILED {key} ({results[key]['state']}):", *results[key]["errors"][:3], sep="\n  ")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
