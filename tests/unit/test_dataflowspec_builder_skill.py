"""
Unit tests for the dataflow-spec-builder skill assets.

Checks that the skill's examples validate against the framework JSON schemas,
that the scaffold script writes valid bundle
boilerplate, and that the rules in SKILL.md (line budget, path prefixes, no
empty quarantine) hold.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_ROOT = PROJECT_ROOT / "skills" / "dataflowspec_builder"
EXAMPLE_ROOT = SKILL_ROOT / "examples" / "retail_pipeline"
SCRIPTS = SKILL_ROOT / "scripts"
SCHEMAS = PROJECT_ROOT / "src" / "lakeflow_framework" / "schemas"

SKILL_MD_MAX_LINES = 320


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


vd = _load_module("validate_dataflows", PROJECT_ROOT / "scripts" / "validate_dataflows.py")
scaffold = _load_module("scaffold_lakeflow_bundle", SCRIPTS / "scaffold_lakeflow_bundle.py")


def _skill_functional_files():
    """Config, spec, and script files. Markdown is excluded because docs name the anti-patterns on purpose."""
    for path in SKILL_ROOT.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".yml", ".yaml", ".py", ".sh"}:
            if "__pycache__" not in path.parts:
                yield path


def _example_specs():
    return sorted((EXAMPLE_ROOT / "src" / "dataflows").rglob("dataflowspec/*_main.json"))


class TestExampleSpecs:
    @pytest.mark.parametrize("spec", _example_specs(), ids=lambda p: p.name)
    def test_example_validates_against_framework_schema(self, spec: Path):
        schema = vd.get_schema_path(PROJECT_ROOT, vd.detect_spec_form(vd.load_spec_file(spec)))
        ok, errors, _ = vd.validate_file(spec, schema)
        assert ok, errors

    def test_template_parameter_files_exist(self):
        missing = []
        for spec_path in _example_specs():
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            for params in spec.get("parameter_sets", []):
                path = params.get("schemaPath")
                if path and not (spec_path.parent.parent / "schemas" / path).exists():
                    missing.append(f"{spec_path.name}: {path}")
        assert missing == []

    def test_cdf_reads_target_tables_with_cdf_enabled(self):
        targets, reads = {}, []
        for spec_path in _example_specs():
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            for node in spec.get("nodes", []):
                config = node.get("config", {})
                if node.get("node_type") == "target":
                    props = config.get("table_properties") or {}
                    targets[config.get("table")] = props.get("delta.enableChangeDataFeed") == "true"
                elif config.get("cdf_enabled"):
                    reads.append((spec_path.name, config.get("table")))
        offenders = [f"{name}: {table}" for name, table in reads if targets.get(table) is False]
        assert offenders == []

    def test_no_live_schema_references(self):
        # The LIVE schema is deprecated in SDP's default publishing mode.
        pattern = re.compile(r"\blive\.", re.IGNORECASE)
        offenders = [str(p) for p in _skill_functional_files() if pattern.search(p.read_text(encoding="utf-8"))]
        assert offenders == []

    def test_example_template_is_a_valid_template_definition(self):
        template = EXAMPLE_ROOT / "src" / "templates" / "cdc_ingestion_template.json"
        schema = SCHEMAS / "spec_template_definition.json"
        ok, errors, _ = vd.validate_file(template, schema)
        assert ok, errors


def _scaffold(output_dir: Path, *extra: str, name: str = "retail", group: str | None = "retail_bronze",
              environments: str | None = None):
    cmd = [
        sys.executable,
        str(SCRIPTS / "scaffold_lakeflow_bundle.py"),
        "--name", name,
        "--catalog", "main",
        "--schema", "retail",
        "--output-dir", str(output_dir),
        *extra,
    ]
    if group is not None:
        cmd.extend(["--group", group])
    if environments is not None:
        cmd.extend(["--environments", environments])
    return subprocess.run(cmd, capture_output=True, text=True)


class TestScaffoldBoilerplate:
    def test_writes_bundle_boilerplate_only(self, tmp_path: Path):
        result = _scaffold(tmp_path)
        assert result.returncode == 0, result.stderr
        bundle = tmp_path / "retail"
        written = sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file())
        assert written == [
            "databricks.yml",
            "resources/retail_pipeline.yml",
            "src/pipeline_configs/dev_substitutions.json",
            "src/pipeline_configs/prod_substitutions.json",
            "src/pipeline_configs/test_substitutions.json",
        ]

    def test_databricks_yml_parses_with_one_target_per_environment(self, tmp_path: Path):
        _scaffold(tmp_path)
        bundle = yaml.safe_load((tmp_path / "retail" / "databricks.yml").read_text(encoding="utf-8"))
        assert bundle["bundle"]["name"] == "retail"
        assert set(bundle["targets"]) == {"dev", "test", "prod"}
        assert bundle["targets"]["dev"]["default"] is True
        assert bundle["targets"]["test"]["default"] is False
        assert bundle["targets"]["prod"]["default"] is False

    def test_pipeline_resource_parses_and_filters_to_the_group(self, tmp_path: Path):
        _scaffold(tmp_path)
        resource = yaml.safe_load((tmp_path / "retail" / "resources" / "retail_pipeline.yml").read_text(encoding="utf-8"))
        pipeline = resource["resources"]["pipelines"]["retail_pipeline"]
        assert pipeline["configuration"]["pipeline.dataFlowGroupFilter"] == "retail_bronze"
        assert pipeline["configuration"]["framework.sourcePath"] == "${var.framework_source_path}"

    def test_substitution_tokens_follow_naming_standard(self, tmp_path: Path):
        _scaffold(tmp_path)
        dev = json.loads((tmp_path / "retail" / "src" / "pipeline_configs" / "dev_substitutions.json").read_text())
        test = json.loads((tmp_path / "retail" / "src" / "pipeline_configs" / "test_substitutions.json").read_text())
        prod = json.loads((tmp_path / "retail" / "src" / "pipeline_configs" / "prod_substitutions.json").read_text())
        assert dev["tokens"]["bronze_schema"] == "main.retail_bronze"
        assert dev["tokens"]["silver_schema"] == "main.retail_silver"
        assert dev["tokens"]["gold_schema"] == "main.retail_gold"
        assert dev["tokens"]["landing_path"] == "/Volumes/main/retail/landing"
        assert dev["tokens"]["checkpoint_path"] == "/Volumes/main/retail/checkpoints"
        assert dev["tokens"] == test["tokens"] == prod["tokens"]

    def test_framework_path_override_applies_to_every_target(self, tmp_path: Path):
        override = "/Workspace/Shared/lff/src"
        _scaffold(tmp_path, "--framework-path", override)
        bundle = yaml.safe_load((tmp_path / "retail" / "databricks.yml").read_text(encoding="utf-8"))
        assert bundle["variables"]["framework_source_path"]["default"] == override
        for target in bundle["targets"].values():
            assert target["variables"]["framework_source_path"] == override

    def test_refuses_to_overwrite_existing_bundle(self, tmp_path: Path):
        assert _scaffold(tmp_path).returncode == 0
        result = _scaffold(tmp_path)
        assert result.returncode != 0
        assert "Refusing to overwrite" in result.stderr

    def test_group_is_required_and_accepts_a_list(self, tmp_path: Path):
        assert _scaffold(tmp_path / "a", group=None).returncode != 0
        result = _scaffold(tmp_path / "b", group="retail_bronze,retail_silver")
        assert result.returncode == 0, result.stderr
        resource = yaml.safe_load((tmp_path / "b" / "retail" / "resources" / "retail_pipeline.yml").read_text())
        config = resource["resources"]["pipelines"]["retail_pipeline"]["configuration"]
        assert config["pipeline.dataFlowGroupFilter"] == "retail_bronze,retail_silver"
        assert _scaffold(tmp_path / "c", group="bad group").returncode != 0

    def test_rejects_path_traversal_in_name(self, tmp_path: Path):
        result = _scaffold(tmp_path, name="../escape")
        assert result.returncode != 0
        assert not (tmp_path.parent / "escape").exists()

    def test_rejects_unsafe_environment_name(self, tmp_path: Path):
        result = _scaffold(tmp_path, environments="dev;prod")
        assert result.returncode != 0
        assert "environment" in result.stderr


class TestSkillRules:
    def test_skill_md_within_line_budget(self):
        lines = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8").splitlines()
        assert len(lines) <= SKILL_MD_MAX_LINES, f"SKILL.md has {len(lines)} lines"

    def test_skill_md_frontmatter_name(self):
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        assert re.search(r"^name: dataflow-spec-builder$", text, re.MULTILINE)

    def test_no_double_workspace_prefix(self):
        pattern = re.compile(r"/Workspace/\$\{(var|workspace)\.")
        offenders = [str(p) for p in _skill_functional_files() if pattern.search(p.read_text(encoding="utf-8"))]
        assert offenders == []

    def test_no_empty_quarantine_block(self):
        pattern = re.compile(r'"quarantine(TargetDetails)?"\s*:\s*\{\s*\}')
        offenders = [str(p) for p in _skill_functional_files() if pattern.search(p.read_text(encoding="utf-8"))]
        assert offenders == []

    def test_minimal_example_in_skill_md_validates(self, tmp_path: Path):
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        match = re.search(r"```json\n(.*?)\n```", text, re.DOTALL)
        assert match, "SKILL.md has no JSON example"
        spec = json.loads(match.group(1))
        schema = vd.get_schema_path(PROJECT_ROOT, vd.detect_spec_form(spec))
        spec_file = tmp_path / "minimal_main.json"
        spec_file.write_text(json.dumps(spec), encoding="utf-8")
        ok, errors, _ = vd.validate_file(spec_file, schema)
        assert ok, errors
