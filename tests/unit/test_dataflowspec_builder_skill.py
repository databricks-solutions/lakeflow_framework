"""
Unit tests for the dataflow-spec-builder skill assets.

Checks that the skill's examples and scaffold output validate against the
framework JSON schemas, that the standalone checker agrees, and that the
rules in SKILL.md (line budget, path prefixes, no empty quarantine) hold.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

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
vs = _load_module("validate_specs", SCRIPTS / "validate_specs.py")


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

    def test_example_passes_standalone_checker(self):
        for spec in _example_specs():
            form, errors = vs.validate_file(spec)
            assert errors == [], f"{spec.name}: {errors}"

    def test_example_template_is_a_valid_template_definition(self):
        template = EXAMPLE_ROOT / "src" / "templates" / "cdc_ingestion_template.json"
        schema = SCHEMAS / "spec_template_definition.json"
        ok, errors, _ = vd.validate_file(template, schema)
        assert ok, errors


class TestScaffoldOutput:
    @pytest.mark.parametrize(
        "pattern,tables",
        [
            ("basic_1_1", "raw_customers,raw_orders"),
            ("cdc_snapshot", "products"),
            ("stream_static", "orders,customers"),
            ("multi_source_streaming", "web_orders,pos_orders"),
            ("materialized_view", "sales_summary"),
        ],
    )
    def test_scaffolded_specs_validate(self, tmp_path: Path, pattern: str, tables: str):
        name = f"t_{pattern}"
        cmd = [
            sys.executable,
            str(SCRIPTS / "scaffold_lakeflow_bundle.py"),
            "--name", name,
            "--catalog", "main",
            "--schema", "demo",
            "--pattern", pattern,
            "--tables", tables,
            "--output-dir", str(tmp_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)

        bundle = tmp_path / name
        specs = sorted(bundle.rglob("dataflowspec/*_main.json"))
        assert specs, "scaffold wrote no specs"
        for spec in specs:
            schema = vd.get_schema_path(PROJECT_ROOT, vd.detect_spec_form(vd.load_spec_file(spec)))
            ok, errors, _ = vd.validate_file(spec, schema)
            assert ok, f"{spec.name}: {errors}"

        for spec in specs:
            _, errors = vs.validate_file(spec)
            assert errors == [], f"{spec.name}: {errors}"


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
