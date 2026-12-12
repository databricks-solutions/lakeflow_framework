#!/usr/bin/env bash
# Check that the Databricks CLI is installed and list the profiles in its config file.
#
# Prints profile names and workspace URLs only. It never prints tokens, client
# secrets, or any other key from the config file.
#
# Usage: list_profiles.sh
# Exit codes: 0 profiles listed, 1 CLI not installed, 2 config file missing or has no profiles.
# DATABRICKS_CONFIG_FILE overrides the default ~/.databrickscfg.

set -euo pipefail

if ! command -v databricks >/dev/null 2>&1; then
  echo "Databricks CLI not found. Install it, then run this again:"
  echo "  https://docs.databricks.com/dev-tools/cli/install.html"
  exit 1
fi
echo "Databricks CLI: $(databricks --version)"

config="${DATABRICKS_CONFIG_FILE:-$HOME/.databrickscfg}"
if [ ! -f "$config" ]; then
  echo "No Databricks config file at $config."
  echo "Create a profile with: databricks auth login --host <workspace-url> --profile <name>"
  exit 2
fi

# Only section names and the host key are ever emitted.
profiles="$(awk '
  function flush() {
    if (name != "") printf "%s\t%s\n", name, (host == "" ? "(no host)" : host)
  }
  { sub(/\r$/, "") }
  /^[ \t]*[#;]/ { next }
  /^\[.*\][ \t]*$/ {
    flush()
    name = $0
    sub(/^\[/, "", name)
    sub(/\][ \t]*$/, "", name)
    host = ""
    next
  }
  /^host[ \t]*=/ {
    value = $0
    sub(/^host[ \t]*=[ \t]*/, "", value)
    sub(/[ \t]+$/, "", value)
    host = value
    next
  }
  END { flush() }
' "$config")"

if [ -z "$profiles" ]; then
  echo "No profiles found in $config."
  echo "Create a profile with: databricks auth login --host <workspace-url> --profile <name>"
  exit 2
fi

echo "Profiles in $config:"
n=0
while IFS=$'\t' read -r name host; do
  n=$((n + 1))
  printf '%d. %s  %s\n' "$n" "$name" "$host"
done <<<"$profiles"
