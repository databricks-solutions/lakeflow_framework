#!/usr/bin/env python3
"""
Lakeflow Framework Pipeline Bundle Scaffolder (boilerplate only)

Writes the fixed parts of a pipeline bundle. It does not write Data Flow
Specs, schemas, or expectations. The agent writes those from the user's
requirements, and validates them with the framework's validate_dataflows.py.

Writes:
- databricks.yml (bundle, variables, one target per environment)
- resources/<name>_pipeline.yml (pipeline resource, filtered to the data flow group,
  <name>_<layer> by default, matching the skill's naming standard)
- src/pipeline_configs/<env>_substitutions.json (one per environment)

Token naming (defaults, overridable in the substitution files):
- <layer>_schema = <catalog>.<schema>_<layer>
- landing_path = /Volumes/<catalog>/<schema>/landing
- checkpoint_path = /Volumes/<catalog>/<schema>/checkpoints
Token names are identical across environments and never carry environment
names. Every environment starts with the same values; isolate environments by
editing the catalog (or workspace) in each <env>_substitutions.json, not by
suffixing schema or path names. The script prints a reminder when it does this.

Usage:
    python scaffold_lakeflow_bundle.py \\
        --name retail --catalog main --schema retail \\
        --layer bronze --environments dev,test,prod \\
        --workspace-host "https://<your-workspace>.cloud.databricks.com"

Requires Python 3.9+. Does not contact Databricks.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
HOST_PATTERN = re.compile(r"^https://([A-Za-z0-9-]+\.)*[A-Za-z0-9-]+/?$")
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
LAYERS = ("bronze", "silver", "gold")
DEFAULT_WORKSPACE_HOST = "https://<your-workspace>.cloud.databricks.com"


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def framework_path_for(env: str, override: Optional[str]) -> str:
    return override or f"/Workspace/Users/${{var.owner}}/.bundle/lakeflow_framework/{env}/current/files/src"


def bundle_yml(
    bundle_name: str,
    catalog: str,
    schema: str,
    layer: str,
    workspace_host: str,
    framework_override: Optional[str],
    environments: List[str],
) -> str:
    targets = []
    for i, env in enumerate(environments):
        mode_line = "    mode: development\n" if env == "dev" else ""
        targets.append(
            f"""  {env}:
{mode_line}    default: {"true" if i == 0 else "false"}
    workspace:
      host: {workspace_host}
      root_path: /Workspace/Users/${{workspace.current_user.userName}}/.bundle/${{bundle.name}}/${{bundle.target}}
    variables:
      framework_source_path: {framework_path_for(env, framework_override)}
""")
    return f"""bundle:
  name: {bundle_name}

include:
  - resources/*.yml

variables:
  owner:
    description: The owner of the bundle
    default: ${{workspace.current_user.userName}}
  catalog:
    description: The target UC catalog
    default: {catalog}
  schema:
    description: The target UC schema
    default: {schema}
  layer:
    description: The target medallion layer
    default: {layer}
  framework_source_path:
    description: Full workspace path to the deployed framework src folder
    default: {framework_path_for(environments[0], framework_override)}

targets:
{"".join(targets)}"""


def pipeline_yml(pipeline_name: str, group: str) -> str:
    # framework.sourcePath already starts with /Workspace/ (it comes from the
    # framework_source_path variable), so no prefix is added here.
    return f"""resources:
  pipelines:
    {pipeline_name}:
      name: {pipeline_name}
      catalog: ${{var.catalog}}
      schema: ${{var.schema}}_${{var.layer}}
      channel: CURRENT
      serverless: true
      libraries:
        - notebook:
            path: ${{var.framework_source_path}}/dlt_pipeline

      configuration:
        bundle.sourcePath: ${{workspace.file_path}}/src
        bundle.target: ${{bundle.target}}
        framework.sourcePath: ${{var.framework_source_path}}
        workspace.host: ${{workspace.host}}
        pipeline.layer: ${{var.layer}}
        pipeline.dataFlowGroupFilter: {group}
"""


def substitutions(catalog: str, schema: str) -> Dict:
    tokens = {f"{layer}_schema": f"{catalog}.{schema}_{layer}" for layer in LAYERS}
    tokens["landing_path"] = f"/Volumes/{catalog}/{schema}/landing"
    tokens["checkpoint_path"] = f"/Volumes/{catalog}/{schema}/checkpoints"
    return {"tokens": tokens, "prefix_suffix": {}}


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scaffold the boilerplate of a Lakeflow Framework pipeline bundle "
        "(databricks.yml, pipeline resource, substitutions). Specs are written separately.",
    )
    parser.add_argument("--name", required=True, help="Bundle name")
    parser.add_argument(
        "--group",
        help="Data flow group the pipeline loads (default: <name>_<layer>, the naming standard). "
        "Must match data_flow_group in the specs.",
    )
    parser.add_argument("--catalog", required=True, help="Unity Catalog name")
    parser.add_argument("--schema", required=True, help="Base schema name. Layer schemas are derived from it.")
    parser.add_argument("--layer", choices=LAYERS, default="bronze", help="Default medallion layer (default: bronze)")
    parser.add_argument(
        "--environments",
        default="dev,test,prod",
        help="Comma-separated environments; first is default (default: dev,test,prod)",
    )
    parser.add_argument("--workspace-host", default=DEFAULT_WORKSPACE_HOST, help="Databricks workspace URL")
    parser.add_argument(
        "--framework-path",
        help="Workspace path to the deployed framework src folder "
        "(default: derived from the owner and environment)",
    )
    parser.add_argument("--output-dir", default=".", help="Output directory (default: current directory)")
    args = parser.parse_args(argv)

    if not NAME_PATTERN.match(args.name):
        parser.error("--name must start with a letter and contain only letters, digits, '_' or '-'")
    for value in (args.catalog, args.schema):
        if not IDENTIFIER_PATTERN.match(value):
            parser.error(f"'{value}' must start with a letter and contain only letters, digits, or '_'")
    if args.group is None:
        args.group = f"{args.name}_{args.layer}"
    if not IDENTIFIER_PATTERN.match(args.group):
        parser.error("--group must start with a letter and contain only letters, digits, or '_'")
    if args.workspace_host != DEFAULT_WORKSPACE_HOST and not HOST_PATTERN.fullmatch(args.workspace_host):
        parser.error(
            "--workspace-host must be an https:// URL with only a host name, for example "
            "https://adb-123.4.azuredatabricks.net")
    args.environments = [e.strip() for e in args.environments.split(",") if e.strip()]
    for env in args.environments:
        if not IDENTIFIER_PATTERN.match(env):
            parser.error(f"environment '{env}' must start with a letter and contain only letters, digits, or '_'")
    if not args.environments:
        parser.error("--environments must list at least one environment")
    return args


def scaffold(args: argparse.Namespace) -> Path:
    base = Path(args.output_dir) / args.name
    envs = args.environments
    pipeline_name = f"{args.name}_pipeline"
    outputs = {
        base / "databricks.yml":
        bundle_yml(args.name, args.catalog, args.schema, args.layer, args.workspace_host, args.framework_path, envs),
        base / "resources" / f"{pipeline_name}.yml":
        pipeline_yml(pipeline_name, args.group),
    }
    for env in envs:
        outputs[base / "src" / "pipeline_configs" /
                f"{env}_substitutions.json"] = (json.dumps(substitutions(args.catalog, args.schema), indent=4) + "\n")

    existing = [str(path) for path in outputs if path.exists()]
    if existing:
        raise SystemExit("Refusing to overwrite existing files: " + ", ".join(existing))
    for path, content in outputs.items():
        write_text(path, content)
    return base


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    base = scaffold(args)
    print(f"Bundle boilerplate written to: {base}")
    print("Next steps:")
    print("  1. Set workspace.host in databricks.yml for each target")
    print(
        "  2. Write Data Flow Specs under src/dataflows/" + args.group + "/ with data_flow_group "
        f"'{args.group}', from the requirements")
    print(f"  3. Validate: python <framework>/scripts/validate_dataflows.py {base}/src/dataflows")
    print(f"  4. Deploy: cd {base} && databricks bundle deploy -t {args.environments[0]}")
    if len(args.environments) > 1:
        print(
            f"Note: every environment uses catalog '{args.catalog}'. Edit each "
            "src/pipeline_configs/<env>_substitutions.json and set variables.catalog on the same target "
            "in databricks.yml to isolate environments.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
