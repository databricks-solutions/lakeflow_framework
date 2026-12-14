#!/usr/bin/env python3
"""
Lightweight checks for nodespec Data Flow Specs in a pipeline bundle.

This script runs without the framework repository, so it is useful inside an
assistant session. It is not a schema validator. For full validation against
the framework JSON schemas, run the framework's own validator from a checkout:

    python scripts/validate_dataflows.py <bundle>/src/dataflows

What this script checks, for each *_main.json / *_main.yaml / *_main.yml under a
`dataflows/` folder:

  - The file parses (YAML needs PyYAML; YAML files are skipped with a warning without it).
  - Nodespec: required envelope keys; node names are unique; node_type and the
    kind field (source_type, transformation_type, target_type) use allowed values.
  - Wiring: every target `sources` entry and every Python transformation `source`
    names a node that exists in the spec.
  - Quarantine: `quarantine` is not an empty object; table mode has a target.
  - Table settings: cdc_settings and data_quality use required keys; partition
    columns and cluster_by columns are not both set; streaming-table-only fields
    are not set on a materialized view.
  - Files referenced by the spec exist in the group folder: schemas/ for
    schema_path, expectations/ for expectations_path. Values containing `${`
    (template parameters) are not checked.
  - Template usage files: the named template exists under the bundle's templates/ folder.
  - Legacy specs (camelCase dataFlowType standard, flow, materialized_view) are
    reported as deprecated and not checked further. See references/legacy-specs.md.

Usage:
    python validate_specs.py <bundle_path>
    python validate_specs.py <spec_file.json>
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SPEC_SUFFIXES = ("_main.json", "_main.yaml", "_main.yml")
NODE_TYPES = {"source", "transformation", "target"}
SOURCE_TYPES = {"batch_files", "cloud_files", "delta", "delta_join", "kafka", "python", "sql"}
TRANSFORMATION_TYPES = {"sql", "python"}
TARGET_TYPES = {"delta", "delta_sink", "foreach_batch_sink", "custom_python_sink", "kafka_sink"}
LEGACY_TYPES = {"standard", "flow", "materialized_view"}
STREAMING_ONLY_KEYS = ("cdc_settings", "cdc_snapshot_settings", "table_migration", "once")
MV_ONLY_KEYS = ("sql_path", "sql_statement", "refresh_policy", "private")


def load_spec(path: Path) -> Dict:
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    import yaml  # raises ImportError to the caller when PyYAML is missing
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def find_specs(target: Path) -> List[Path]:
    if target.is_file():
        return [target] if target.name.endswith(SPEC_SUFFIXES) else []
    return sorted(
        p for suffix in SPEC_SUFFIXES for p in target.rglob(f"*{suffix}")
        if "dataflows" in p.parts
    )


def group_dir(spec_path: Path) -> Optional[Path]:
    """The group folder that holds dataflowspec/, schemas/, and expectations/."""
    if spec_path.parent.name == "dataflowspec":
        return spec_path.parent.parent
    return None


def bundle_root(spec_path: Path) -> Optional[Path]:
    """The folder above dataflows/, where templates/ lives."""
    for parent in spec_path.parents:
        if parent.name == "dataflows":
            return parent.parent
    return None


def check_nodespec(spec: Dict, spec_path: Path) -> List[str]:
    errors: List[str] = []
    for key in ("data_flow_id", "data_flow_group", "nodes"):
        if key not in spec:
            errors.append(f"missing required key '{key}'")
    flow_type = spec.get("data_flow_type")
    if flow_type not in (None, "nodespec"):
        errors.append(f"data_flow_type must be 'nodespec' when set, found '{flow_type}'")

    nodes = spec.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("'nodes' must be a non-empty list")
        return errors

    names = [n.get("name") for n in nodes if isinstance(n, dict) and isinstance(n.get("name"), str)]
    duplicates = {n for n in names if names.count(n) > 1}
    for name in sorted(duplicates):
        errors.append(f"duplicate node name '{name}'")

    for node in nodes:
        if not isinstance(node, dict):
            errors.append("each node must be an object")
            continue
        name, node_type = node.get("name"), node.get("node_type")
        label = f"node '{name}'"
        if not name:
            errors.append("node is missing 'name'")
        if node_type not in NODE_TYPES:
            errors.append(f"{label}: node_type must be one of {sorted(NODE_TYPES)}")
            continue
        config = node.get("config", {}) or {}
        if node_type == "source":
            if node.get("source_type") not in SOURCE_TYPES:
                errors.append(f"{label}: source_type must be one of {sorted(SOURCE_TYPES)}")
        elif node_type == "transformation":
            kind = node.get("transformation_type")
            if kind not in TRANSFORMATION_TYPES:
                errors.append(f"{label}: transformation_type must be 'sql' or 'python'")
            if kind == "python" and config.get("source") and config["source"] not in names:
                errors.append(f"{label}: config.source '{config['source']}' is not a node in this spec")
        else:
            errors += check_target(node, label, config, names, spec_path)
    return errors


def check_target(node: Dict, label: str, config: Dict, names: List, spec_path: Path) -> List[str]:
    errors: List[str] = []
    target_type = node.get("target_type", "delta")
    if target_type not in TARGET_TYPES:
        errors.append(f"{label}: target_type must be one of {sorted(TARGET_TYPES)}")
    if target_type != "delta":
        return errors  # sink fields are not checked here

    if not config.get("table"):
        errors.append(f"{label}: config.table is required")
    for source in config.get("sources", []) or []:
        view = source.get("view") if isinstance(source, dict) else source
        if view not in names:
            errors.append(f"{label}: sources entry '{view}' is not a node in this spec")

    if config.get("partition_columns") and config.get("cluster_by_columns"):
        errors.append(f"{label}: partition_columns and cluster_by_columns cannot both be set")

    if config.get("table_type") == "mv":
        for key in STREAMING_ONLY_KEYS:
            if key in config:
                errors.append(f"{label}: '{key}' is not allowed on a materialized view")
    else:
        for key in MV_ONLY_KEYS:
            if key in config:
                errors.append(f"{label}: '{key}' is only allowed on a materialized view (table_type mv)")

    if "cdc_settings" in config:
        cdc = config["cdc_settings"] or {}
        for key in ("keys", "sequence_by", "scd_type"):
            if key not in cdc:
                errors.append(f"{label}: cdc_settings.{key} is required")

    dq = config.get("data_quality")
    if dq is not None:
        if "expectations_path" not in dq:
            errors.append(f"{label}: data_quality.expectations_path is required")
        quarantine = dq.get("quarantine")
        if quarantine == {}:
            errors.append(f"{label}: data_quality.quarantine must be omitted, not an empty object")
        elif quarantine is not None:
            if quarantine.get("mode") not in ("flag", "table"):
                errors.append(f"{label}: data_quality.quarantine.mode must be 'flag' or 'table'")
            if quarantine.get("mode") == "table" and not quarantine.get("target"):
                errors.append(f"{label}: quarantine mode 'table' needs quarantine.target")

    group = group_dir(spec_path)
    if group is not None:
        errors += check_file_ref(config.get("schema_path"), group / "schemas", label, "schema_path")
        if dq is not None:
            errors += check_file_ref(
                dq.get("expectations_path"), group / "expectations", label, "expectations_path"
            )
    return errors


def check_file_ref(value: Optional[str], folder: Path, label: str, key: str) -> List[str]:
    if not value or "${" in value:
        return []
    if not (folder / value).exists():
        return [f"{label}: {key} '{value}' not found in {folder.name}/"]
    return []


def check_template_usage(spec: Dict, spec_path: Path) -> List[str]:
    name = spec.get("template")
    root = bundle_root(spec_path)
    if root is None:
        return []
    for suffix in (".json", ".yaml", ".yml"):
        if (root / "templates" / f"{name}{suffix}").exists():
            return []
    return [f"template '{name}' not found under templates/"]


def validate_spec(spec: Dict, spec_path: Path) -> Tuple[str, List[str]]:
    """Return (form, errors). Form is template, nodespec, legacy, or unknown."""
    if not isinstance(spec, dict):
        return "unknown", ["spec must be an object"]
    if "template" in spec and "parameter_sets" in spec:
        return "template", check_template_usage(spec, spec_path)
    if "nodes" in spec:
        return "nodespec", check_nodespec(spec, spec_path)
    if spec.get("dataFlowType") in LEGACY_TYPES:
        return "legacy", []
    return "unknown", ["not a nodespec spec: no 'nodes' key and no legacy 'dataFlowType'"]


def validate_file(path: Path) -> Tuple[str, List[str]]:
    try:
        spec = load_spec(path)
    except ImportError:
        return "skipped", ["YAML needs PyYAML (pip install pyyaml)"]
    except Exception as exc:  # parse errors are reported, not raised
        return "unknown", [f"does not parse: {exc}"]
    return validate_spec(spec, path)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    target = Path(sys.argv[1])
    specs = find_specs(target)
    if not specs:
        print(f"No dataflow specs found under {target} (looking for dataflows/**/*_main.*)")
        return 1

    failures = 0
    for path in specs:
        form, errors = validate_file(path)
        if form == "legacy":
            print(f"DEPRECATED  {path}  legacy format; see references/legacy-specs.md")
            continue
        if form == "skipped":
            print(f"SKIPPED     {path}  {errors[0]}")
            continue
        if errors:
            failures += 1
            print(f"FAIL        {path} [{form}]")
            for err in errors:
                print(f"            - {err}")
        else:
            print(f"OK          {path} [{form}]")
    print(f"\n{len(specs)} spec(s) checked, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
