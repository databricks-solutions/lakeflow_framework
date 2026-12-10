#!/usr/bin/env bash
# Framework upgrade test: run feature-sample pipelines on the BASE framework,
# upgrade the framework in place, then run a NORMAL (not full) refresh.
#
# Everything is isolated from the contributor's normal sample deployment:
#   - framework: .bundle/lakeflow_framework/dev/$FW_VERSION (bundle `version` var)
#   - samples:   bundle renamed to feature_samples$SUFFIX (own bundle root and state)
#   - data:      schema ${SCHEMA_NAMESPACE}_feature${UPGRADE_ENV}
#
# usage: run_upgrade_test.sh <setup|prepare|base|upgrade|refresh|verify|counts before|after>
#
# Required environment (from the sample group of the agent settings, see AGENTS.md):
#   PROFILE, CATALOG, SCHEMA_NAMESPACE, LOGICAL_ENV
# Optional: BASE_REF (default origin/main), NEW_REF (default HEAD + uncommitted changes),
#   PIPELINES (space separated resource keys, default all feature_samples_run_job pipelines),
#   CHECKS (JSON file of feature-specific SQL checks, see SKILL.md), UV_INDEX_URL.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
WORK="${WORK:-$REPO/scratch/upgrade_test}"          # gitignored
BASE_WT="${BASE_WT:-$REPO/../lff_upgrade_base}"
NEW_WT="${NEW_WT:-$REPO/../lff_upgrade_new}"
BASE_REF="${BASE_REF:-origin/main}"

: "${PROFILE:?set PROFILE from databricks_profile}"
: "${CATALOG:?set CATALOG from catalog}"
: "${SCHEMA_NAMESPACE:?set SCHEMA_NAMESPACE from schema_namespace}"
: "${LOGICAL_ENV:?set LOGICAL_ENV from logical_env}"
[[ "$LOGICAL_ENV" =~ ^_[a-z0-9_]+$ ]] || { echo "LOGICAL_ENV must match ^_[a-z0-9_]+$"; exit 1; }

UPGRADE_ENV="${LOGICAL_ENV}_upg"                     # fixed per contributor, never the sample env itself
FW_VERSION="upgrade${LOGICAL_ENV}"
SUFFIX="_upg${LOGICAL_ENV}"
FEATURE_SCHEMA="${SCHEMA_NAMESPACE}_feature${UPGRADE_ENV}"
STATE="$WORK/state"
VENV="$WORK/.venv"
mkdir -p "$STATE"

read -r -a PIPELINE_KEYS <<< "${PIPELINES:-feature_samples_pipeline_general feature_samples_pipeline_python \
feature_samples_pipeline_snapshots feature_samples_pipeline_data_quality feature_samples_pipeline_table_migration \
feature_samples_pipeline_libraries feature_template_samples_pipeline}"

log() { echo "[$(date +%H:%M:%S)] $*"; }

workspace() {  # host and user come from the profile, never from a tracked file
  HOST=$(databricks auth describe -p "$PROFILE" -o json | python3 -c \
    'import json,sys;d=json.load(sys.stdin);print(d.get("details",{}).get("host") or d.get("host"))')
  USER_NAME=$(databricks current-user me -p "$PROFILE" -o json | python3 -c \
    'import json,sys;print(json.load(sys.stdin)["userName"])')
}

isolate_copy() {  # point a worktree's samples at the isolated framework path and bundle name
  local wt="$1"
  # Cached bundle state would retarget an earlier deployment instead of creating new resources.
  rm -rf "$wt/.databricks" "$wt/samples/feature_samples/.databricks"
  sed -i.bak -E "s/^  name: feature_samples\$/  name: feature_samples${SUFFIX}/" "$wt/samples/feature_samples/databricks.yml"
  sed -i.bak -E "s#\\\$FRAMEWORK_TARGET/current/files/src#\\\$FRAMEWORK_TARGET/${FW_VERSION}/files/src#" "$wt/samples/common.sh"
  rm -f "$wt/samples/feature_samples/databricks.yml.bak" "$wt/samples/common.sh.bak"
  grep -q "feature_samples${SUFFIX}" "$wt/samples/feature_samples/databricks.yml"
  grep -q "/${FW_VERSION}/files/src" "$wt/samples/common.sh"
}

prepare() {
  git -C "$REPO" fetch -q origin
  [[ -d "$BASE_WT" ]] || git -C "$REPO" worktree add -q --detach "$BASE_WT" "$BASE_REF"
  git -C "$BASE_WT" checkout -q -- . && git -C "$BASE_WT" checkout -q --detach "$BASE_REF"
  [[ -d "$NEW_WT" ]] || git -C "$REPO" worktree add -q --detach "$NEW_WT" HEAD
  git -C "$NEW_WT" checkout -q -- . && git -C "$NEW_WT" clean -fdq
  if [[ -n "${NEW_REF:-}" ]]; then
    git -C "$NEW_WT" checkout -q --detach "$NEW_REF"
  else  # HEAD plus uncommitted tracked edits and new files under src, tests, samples
    git -C "$NEW_WT" checkout -q --detach "$(git -C "$REPO" rev-parse HEAD)"
    git -C "$REPO" diff --binary HEAD -- . ':!.vscode' | git -C "$NEW_WT" apply --allow-empty
    (cd "$REPO" && git ls-files --others --exclude-standard -- src tests samples | while read -r f; do
       mkdir -p "$NEW_WT/$(dirname "$f")"; cp "$f" "$NEW_WT/$f"; done)
  fi
  isolate_copy "$BASE_WT"
  isolate_copy "$NEW_WT"
  log "base: $(git -C "$BASE_WT" log --oneline -1)"
  log "new : $(git -C "$NEW_WT" log --oneline -1) + $(git -C "$NEW_WT" status --porcelain | wc -l | tr -d ' ') changed files"
}

deploy_framework() {
  log "Deploying framework from $1 to version $FW_VERSION"
  (cd "$1" && databricks bundle deploy -t dev --var "version=$FW_VERSION" --profile "$PROFILE" --auto-approve)
}

deploy_samples() {
  workspace
  log "Deploying feature_samples$SUFFIX from $1"
  (cd "$1/samples" && BUNDLE_AUTO_APPROVE=1 ./deploy_feature_samples.sh -u "$USER_NAME" -h "$HOST" \
     -p "$PROFILE" -c 1 -l "$UPGRADE_ENV" --catalog "$CATALOG" --schema_namespace "$SCHEMA_NAMESPACE")
}

bundle_env() {  # the same bundle vars deploy_feature_samples.sh exports
  workspace
  export BUNDLE_VAR_logical_env="$UPGRADE_ENV" BUNDLE_VAR_catalog="$CATALOG" \
         BUNDLE_VAR_schema="$FEATURE_SCHEMA" BUNDLE_VAR_schema_namespace="$SCHEMA_NAMESPACE" \
         BUNDLE_VAR_workspace_host="$HOST" \
         BUNDLE_VAR_framework_source_path="/Workspace/Users/$USER_NAME/.bundle/lakeflow_framework/dev/$FW_VERSION/files/src"
}

with_resources() {  # bundle run/summary need the resource YAMLs the deploy script removes
  local wt="$1"; shift
  (cd "$wt/samples/feature_samples" && trap 'rm -rf scratch/resources' EXIT \
     && mkdir -p scratch/resources && cp resources/serverless/*/*.yml scratch/resources/ && "$@")
}

pipeline_ids() {
  bundle_env
  with_resources "$1" databricks bundle summary -t dev --profile "$PROFILE" -o json \
    | python3 -c 'import sys,json
for k,v in json.load(sys.stdin)["resources"]["pipelines"].items(): print(k, v["id"])' > "$STATE/pipeline_ids.txt"
  cat "$STATE/pipeline_ids.txt"
}

sql() { "$VENV/bin/python" "$HERE/sql.py" "$PROFILE" "$1"; }

snapshot_counts() {
  "$VENV/bin/python" "$HERE/counts.py" "$PROFILE" "$CATALOG.$FEATURE_SCHEMA" "$STATE/counts_$1.json" \
    | tee "$STATE/counts_$1.log"
}

base() {
  deploy_framework "$BASE_WT"
  deploy_samples "$BASE_WT"
  bundle_env
  log "Running feature_samples_run_job on the BASE framework"
  with_resources "$BASE_WT" databricks bundle run feature_samples_run_job -t dev --profile "$PROFILE"
  pipeline_ids "$BASE_WT"
  base_update_ids
  snapshot_counts before
}

base_update_ids() {  # the update each pipeline ran on the base framework, for verify.py
  while read -r key id; do
    echo "$key $(databricks pipelines get "$id" -p "$PROFILE" -o json | python3 -c \
      'import json,sys;print((json.load(sys.stdin).get("latest_updates") or [{}])[0].get("update_id",""))')"
  done < "$STATE/pipeline_ids.txt" > "$STATE/base_update_ids.txt"
}

upgrade() {
  deploy_framework "$NEW_WT"
  deploy_samples "$NEW_WT"
}

refresh() {  # load two rows, then a normal refresh (full_refresh=false) of the selected pipelines
  log "Loading incremental rows into $FEATURE_SCHEMA.src_customer"
  sql "INSERT INTO $CATALOG.$FEATURE_SCHEMA.src_customer VALUES
       (900, 'Up', 'Grade', 'up.grade@example.com', NULL, current_timestamp()),
       (901, 'Gone', 'Away', 'gone.away@example.com', true, current_timestamp())"
  python3 "$HERE/refresh.py" "$PROFILE" "$STATE/pipeline_ids.txt" "$STATE/refresh_results.json" "${PIPELINE_KEYS[@]}"
}

verify() {
  snapshot_counts after
  "$VENV/bin/python" "$HERE/verify.py" "$STATE" "$PROFILE" "$CATALOG.$FEATURE_SCHEMA" ${CHECKS:+"$CHECKS"}
}

setup() {  # Databricks Connect venv; the repo .venv has pyspark, which conflicts with it
  [[ -x "$VENV/bin/python" ]] || uv venv -q --python 3.12 "$VENV"
  # Pinned to the version this test was proven with on serverless. The repo lockfile pins
  # an older databricks-connect next to pyspark, which conflicts, so this venv is separate.
  uv pip install -q --python "$VENV/bin/python" "databricks-connect==17.3.15"
  sql "SELECT current_user()" > /dev/null && log "Databricks Connect ready"
}

case "${1:-}" in
  setup) setup ;;
  prepare) prepare ;;
  base) base ;;
  upgrade) upgrade ;;
  refresh) refresh ;;
  verify) verify ;;
  counts) snapshot_counts "${2:?before|after}" ;;
  *) echo "usage: $0 <setup|prepare|base|upgrade|refresh|verify|counts before|after>"; exit 1 ;;
esac
