"""
Unit tests for ``scripts/validate_dataflows.py`` helper functions.

Pure logic only — no sample bundles or subprocess CLI invocation.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "validate_dataflows.py"

_spec = importlib.util.spec_from_file_location("validate_dataflows", SCRIPT_PATH)
vd = importlib.util.module_from_spec(_spec)
sys.modules["validate_dataflows"] = vd
_spec.loader.exec_module(vd)

_SCHEMA_ROOT = Path("src") / "lakeflow_framework" / "schemas"


class TestDetectSpecForm:
    def test_template_form_when_both_keys_present(self):
        data = {"template": "my_template", "parameter_sets": [{"dataFlowId": "x"}]}
        assert vd.detect_spec_form(data) == vd.SPEC_FORM_TEMPLATE

    def test_template_form_with_legacy_camelcase_key(self):
        data = {"template": "my_template", "parameterSets": [{"dataFlowId": "x"}]}
        assert vd.detect_spec_form(data) == vd.SPEC_FORM_TEMPLATE

    def test_expanded_form_when_dataflow_keys_present(self):
        data = {"dataFlowId": "x", "dataFlowGroup": "g", "dataFlowType": "flow"}
        assert vd.detect_spec_form(data) == vd.SPEC_FORM_EXPANDED

    def test_expanded_form_when_only_template_key(self):
        assert vd.detect_spec_form({"template": "t"}) == vd.SPEC_FORM_EXPANDED

    def test_expanded_form_when_only_parametersets_key(self):
        assert vd.detect_spec_form({"parameterSets": []}) == vd.SPEC_FORM_EXPANDED

    def test_expanded_form_when_empty(self):
        assert vd.detect_spec_form({}) == vd.SPEC_FORM_EXPANDED

    def test_expanded_form_when_not_a_dict(self):
        assert vd.detect_spec_form([]) == vd.SPEC_FORM_EXPANDED
        assert vd.detect_spec_form("not a dict") == vd.SPEC_FORM_EXPANDED
        assert vd.detect_spec_form(None) == vd.SPEC_FORM_EXPANDED


class TestGetSchemaPath:
    def test_template_form_returns_spec_template_schema(self, tmp_path):
        result = vd.get_schema_path(tmp_path, vd.SPEC_FORM_TEMPLATE)
        assert result == tmp_path / _SCHEMA_ROOT / "spec_template.json"

    def test_expanded_form_returns_main_schema(self, tmp_path):
        result = vd.get_schema_path(tmp_path, vd.SPEC_FORM_EXPANDED)
        assert result == tmp_path / _SCHEMA_ROOT / "main.json"

    def test_unknown_form_falls_back_to_main_schema(self, tmp_path):
        result = vd.get_schema_path(tmp_path, "some_other_form")
        assert result == tmp_path / _SCHEMA_ROOT / "main.json"


class TestFindDataflowFiles:
    def test_single_file_main_json_returns_itself(self, tmp_path):
        f = tmp_path / "customer_main.json"
        f.write_text("{}")
        assert vd.find_dataflow_files(f) == [f]

    def test_single_file_non_main_returns_empty(self, tmp_path):
        f = tmp_path / "customer.json"
        f.write_text("{}")
        assert vd.find_dataflow_files(f) == []

    def test_finds_files_in_dataflowspec_subdir_layout(self, tmp_path):
        spec_dir = tmp_path / "src" / "dataflows" / "base_samples" / "dataflowspec"
        spec_dir.mkdir(parents=True)
        f1 = spec_dir / "customer_main.json"
        f2 = spec_dir / "orders_main.json"
        f1.write_text("{}")
        f2.write_text("{}")
        result = vd.find_dataflow_files(tmp_path)
        assert sorted(result) == sorted([f1, f2])

    def test_finds_files_in_flat_dataflows_layout(self, tmp_path):
        df_dir = tmp_path / "src" / "dataflows"
        df_dir.mkdir(parents=True)
        f1 = df_dir / "raw_main.json"
        f2 = df_dir / "structured_main.json"
        f1.write_text("{}")
        f2.write_text("{}")
        result = vd.find_dataflow_files(tmp_path)
        assert sorted(result) == sorted([f1, f2])

    def test_finds_files_when_search_path_is_dataflows_dir_itself(self, tmp_path):
        df_dir = tmp_path / "dataflows"
        df_dir.mkdir()
        f = df_dir / "raw_main.json"
        f.write_text("{}")
        result = vd.find_dataflow_files(df_dir)
        assert result == [f]

    def test_skips_main_json_files_outside_dataflows_directories(self, tmp_path):
        df_dir = tmp_path / "src" / "dataflows"
        df_dir.mkdir(parents=True)
        in_dataflows = df_dir / "good_main.json"
        in_dataflows.write_text("{}")

        unrelated_dir = tmp_path / "src" / "lakeflow_framework" / "schemas"
        unrelated_dir.mkdir(parents=True)
        unrelated = unrelated_dir / "definitions_main.json"
        unrelated.write_text("{}")

        result = vd.find_dataflow_files(tmp_path)
        assert result == [in_dataflows]
        assert unrelated not in result

    def test_finds_yaml_and_yml_spec_files_alongside_json(self, tmp_path):
        spec_dir = tmp_path / "src" / "dataflows" / "yaml_samples" / "dataflowspec"
        spec_dir.mkdir(parents=True)
        files = [spec_dir / "customer_main.json", spec_dir / "orders_main.yaml", spec_dir / "items_main.yml"]
        for f in files:
            f.write_text("{}")
        result = vd.find_dataflow_files(tmp_path)
        assert sorted(result) == sorted(files)

    def test_single_yaml_spec_file_returns_itself(self, tmp_path):
        f = tmp_path / "customer_main.yaml"
        f.write_text("{}")
        assert vd.find_dataflow_files(f) == [f]

    def test_single_non_spec_yaml_file_returns_empty(self, tmp_path):
        f = tmp_path / "customer.yaml"
        f.write_text("{}")
        assert vd.find_dataflow_files(f) == []


class TestLoadSpecFile:

    def test_loads_yaml_spec(self, tmp_path):
        f = tmp_path / "customer_main.yaml"
        f.write_text("data_flow_id: customer\nnodes: []\n")
        assert vd.load_spec_file(f) == {"data_flow_id": "customer", "nodes": []}

    def test_loads_yml_spec(self, tmp_path):
        f = tmp_path / "customer_main.yml"
        f.write_text("data_flow_id: customer\n")
        assert vd.load_spec_file(f) == {"data_flow_id": "customer"}

    def test_loads_json_spec(self, tmp_path):
        f = tmp_path / "customer_main.json"
        f.write_text('{"dataFlowId": "customer"}')
        assert vd.load_spec_file(f) == {"dataFlowId": "customer"}

    def test_rejects_python_object_tags(self, tmp_path):
        f = tmp_path / "evil_main.yaml"
        f.write_text("data_flow_id: !!python/object/apply:os.system ['echo hi']\n")
        with pytest.raises(ValueError, match="Invalid YAML"):
            vd.load_spec_file(f)

    def test_json_validation_works_without_pyyaml_installed(self, tmp_path, monkeypatch):
        # Load a fresh copy of the script with yaml unavailable. A module-level
        # `import yaml` would make exec_module exit here, so this test guards that.
        monkeypatch.setitem(sys.modules, "yaml", None)
        spec = importlib.util.spec_from_file_location("validate_dataflows_no_yaml", SCRIPT_PATH)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)

        f = tmp_path / "customer_main.json"
        f.write_text('{"dataFlowId": "customer"}')
        assert fresh.load_spec_file(f) == {"dataFlowId": "customer"}

        broken = tmp_path / "broken_main.json"
        broken.write_text("{")
        is_valid, messages, _ = fresh.validate_file(
            broken, fresh.get_schema_path(PROJECT_ROOT, fresh.SPEC_FORM_EXPANDED))
        assert not is_valid
        assert messages[0].startswith("Invalid JSON")

    def test_yaml_spec_without_pyyaml_reports_install_hint(self, tmp_path, monkeypatch):
        monkeypatch.setitem(sys.modules, "yaml", None)
        f = tmp_path / "customer_main.yaml"
        f.write_text("data_flow_id: customer\n")
        is_valid, messages, _ = vd.validate_file(f, vd.get_schema_path(PROJECT_ROOT, vd.SPEC_FORM_EXPANDED))
        assert not is_valid
        assert "pip install pyyaml" in messages[0]


class TestValidateFileYaml:
    SCHEMA_PATH = vd.get_schema_path(PROJECT_ROOT, vd.SPEC_FORM_EXPANDED)

    VALID_NODESPEC = (
        "data_flow_id: base_customer\n"
        "data_flow_group: yaml_samples\n"
        "data_flow_type: nodespec\n"
        "nodes:\n"
        "- name: v_customer\n"
        "  node_type: source\n"
        "  source_type: delta\n"
        "  config:\n"
        "    mode: stream\n"
        "    database: '{staging_schema}'\n"
        "    table: customer\n"
        "- name: target_customer\n"
        "  node_type: target\n"
        "  config:\n"
        "    table: customer\n"
        "    sources:\n"
        "    - v_customer\n")

    def test_valid_yaml_nodespec_passes(self, tmp_path):
        f = tmp_path / "customer_main.yaml"
        f.write_text(self.VALID_NODESPEC)
        is_valid, messages, _ = vd.validate_file(f, self.SCHEMA_PATH)
        assert is_valid, messages

    def test_invalid_yaml_nodespec_reports_schema_errors(self, tmp_path):
        f = tmp_path / "customer_main.yml"
        f.write_text(self.VALID_NODESPEC.replace("data_flow_group: yaml_samples\n", ""))
        is_valid, messages, _ = vd.validate_file(f, self.SCHEMA_PATH)
        assert not is_valid
        assert any("data_flow_group" in m for m in messages)

    def test_malformed_yaml_reports_invalid_yaml(self, tmp_path):
        f = tmp_path / "broken_main.yaml"
        f.write_text("data_flow_id: [unclosed\n")
        is_valid, messages, _ = vd.validate_file(f, self.SCHEMA_PATH)
        assert not is_valid
        assert messages[0].startswith("Error: Invalid YAML")

    @pytest.mark.parametrize("content", ["", "- a\n- b\n"])
    def test_empty_or_non_mapping_yaml_reports_error_with_mapping_enabled(self, tmp_path, content):
        f = tmp_path / "empty_main.yaml"
        f.write_text(content)
        is_valid, messages, _ = vd.validate_file(f, self.SCHEMA_PATH, apply_mapping=True, project_root=PROJECT_ROOT)
        assert not is_valid
        assert messages[0].startswith("Error: YAML spec must be a mapping")
