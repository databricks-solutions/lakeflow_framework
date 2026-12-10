"""Unit tests for DataFlow initialization wiring (no SDP decorator execution)."""

from __future__ import annotations

import pyspark.sql.types as T
import pytest

from lakeflow_framework.constants import SystemColumns
from lakeflow_framework.dataflow.dataflow import DataFlow
from lakeflow_framework.dataflow.dataflow_spec import DataflowSpec
from lakeflow_framework.dataflow.enums import QuarantineMode, SinkType, TargetType
from lakeflow_framework.dataflow.flow_group import FlowGroup
from lakeflow_framework.dataflow.flows.append_sql import FlowAppendSql
from lakeflow_framework.dataflow.targets.staging_table import StagingTable


def _streaming_spec(**overrides) -> DataflowSpec:
    base = {
        "dataFlowId": "init_flow",
        "dataFlowGroup": "grp",
        "dataFlowType": "standard",
        "targetFormat": TargetType.DELTA,
        "targetDetails": {"table": "catalog.schema.orders", "type": "st"},
        "flowGroups": [],
    }
    base.update(overrides)
    return DataflowSpec(**base)


class TestDataFlowInitQuarantine:
    def test_enables_quarantine_when_expectations_and_rules_present(
        self, pipeline_context, monkeypatch
    ):
        captured = {}

        class FakeQuarantineManager:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def add_quarantine_columns_delta(self, target_details):
                return target_details

        monkeypatch.setattr(
            "lakeflow_framework.dataflow.dataflow.QuarantineManager", FakeQuarantineManager
        )
        spec = _streaming_spec(
            dataQualityExpectationsEnabled=True,
            dataQualityExpectations={
                "expectationsJson": {},
                "expectRules": {"id_ok": "id IS NOT NULL"},
            },
            quarantineMode=QuarantineMode.TABLE,
        )
        dataflow = DataFlow(spec)
        assert dataflow.quarantine_enabled is True
        assert captured["quarantine_mode"] == QuarantineMode.TABLE
        assert captured["data_quality_rules"] == {"id_ok": "id IS NOT NULL"}

    def test_disables_quarantine_when_mode_off(self, pipeline_context):
        spec = _streaming_spec(
            dataQualityExpectationsEnabled=True,
            dataQualityExpectations={
                "expectationsJson": {},
                "expectRules": {"id_ok": "id IS NOT NULL"},
            },
            quarantineMode=QuarantineMode.OFF,
        )
        dataflow = DataFlow(spec)
        assert dataflow.quarantine_enabled is False

    def test_disables_quarantine_without_expectations(self, pipeline_context):
        spec = _streaming_spec(quarantineMode=QuarantineMode.TABLE)
        dataflow = DataFlow(spec)
        assert dataflow.quarantine_enabled is False


class TestDataFlowInitExpectations:
    def test_raises_when_expectations_enabled_but_missing_object(self, pipeline_context):
        spec = _streaming_spec(dataQualityExpectationsEnabled=True)
        with pytest.raises(RuntimeError, match="Expectations object is None"):
            DataFlow(spec)

    def test_loads_expectations_clause_when_enabled(self, pipeline_context):
        spec = _streaming_spec(
            dataQualityExpectationsEnabled=True,
            dataQualityExpectations={
                "expectationsJson": {},
                "expectRules": {"id_ok": "id IS NOT NULL"},
                "expectOrDropRules": {"qty_ok": "qty > 0"},
            },
        )
        dataflow = DataFlow(spec)
        assert dataflow.expectations_clause == {
            "expect_all": {"id_ok": "id IS NOT NULL"},
            "expect_all_or_drop": {"qty_ok": "qty > 0"},
            "expect_all_or_fail": {},
        }


class TestDataFlowInitCdc:
    def test_adds_scd2_columns_for_cdc_settings(self, pipeline_context, fixtures_dir):
        schema_path = fixtures_dir / "schemas" / "minimal_struct.json"
        spec = _streaming_spec(
            targetDetails={
                "table": "catalog.schema.orders",
                "type": "st",
                "schemaPath": str(schema_path),
            },
            cdcSettings={
                "keys": ["id"],
                "sequence_by": "updated_at",
                "scd_type": "2",
            },
        )
        dataflow = DataFlow(spec)
        field_names = dataflow.target_details.schema_struct.fieldNames()
        assert SystemColumns.SCD2Columns.SCD2_START_AT.value in field_names
        assert SystemColumns.SCD2Columns.SCD2_END_AT.value in field_names

    def test_skips_scd2_columns_without_target_schema(self, pipeline_context):
        spec = _streaming_spec(
            cdcSettings={
                "keys": ["id"],
                "sequence_by": "updated_at",
                "scd_type": "2",
            },
        )
        dataflow = DataFlow(spec)
        assert not hasattr(dataflow.target_details, "schema_struct") or (
            dataflow.target_details.schema_struct is None
        )


class TestDataFlowInitTableMigration:
    def test_skips_migration_for_non_delta_target(self, pipeline_context):
        spec = DataflowSpec(
            dataFlowId="sink_flow",
            dataFlowGroup="grp",
            dataFlowType="standard",
            targetFormat=TargetType.DELTA_SINK,
            targetDetails={"name": "out_sink"},
            flowGroups=[],
            tableMigrationDetails={
                "enabled": True,
                "catalogType": "uc",
                "sourceDetails": {"database": "db", "table": "src"},
            },
        )
        dataflow = DataFlow(spec)
        assert dataflow.table_migration_manager is None

    def test_skips_migration_when_details_empty(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec(tableMigrationDetails={}))
        assert dataflow.table_migration_manager is None

    def test_creates_migration_manager_when_configured(self, pipeline_context):
        spec = _streaming_spec(
            tableMigrationDetails={
                "enabled": False,
                "catalogType": "uc",
                "sourceDetails": {"database": "db", "table": "src"},
            },
        )
        dataflow = DataFlow(spec)
        assert dataflow.table_migration_manager is not None


class TestDataFlowHelpers:
    def test_is_target_matches_main_delta_table(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec())
        assert dataflow.is_target("catalog.schema.orders") is True
        assert dataflow.is_target("other_table") is False

    def test_is_target_matches_sink_name(self, pipeline_context):
        spec = DataflowSpec(
            dataFlowId="sink_flow",
            dataFlowGroup="grp",
            dataFlowType="standard",
            targetFormat=TargetType.KAFKA_SINK,
            targetDetails={"name": "kafka_out"},
            flowGroups=[],
        )
        dataflow = DataFlow(spec)
        assert dataflow.is_target("kafka_out") is True
        assert dataflow.is_target("other") is False

    def test_get_column_prefix_exceptions_includes_scd2_columns(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec())
        exceptions = dataflow._get_column_prefix_exceptions()
        assert SystemColumns.SCD2Columns.SCD2_START_AT.value in exceptions
        assert SystemColumns.SCD2Columns.SCD2_END_AT.value in exceptions

    def test_get_cdc_settings_uses_target_level_settings(self, pipeline_context):
        spec = _streaming_spec(
            cdcSettings={
                "keys": ["id"],
                "sequence_by": "updated_at",
                "scd_type": "1",
            },
        )
        dataflow = DataFlow(spec)
        flow = FlowAppendSql(
            flowName="f_target",
            flowType="append_sql",
            flowDetails={
                "targetTable": "catalog.schema.orders",
                "sqlStatement": "SELECT 1",
            },
        )
        result = dataflow._get_cdc_settings(flow, {})
        assert result["cdc_settings"].keys == ["id"]
        assert result["cdc_snapshot_settings"] is None

    def test_get_cdc_settings_uses_staging_table_settings(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec())
        flow = FlowAppendSql(
            flowName="f_staging",
            flowType="append_sql",
            flowDetails={"targetTable": "stg_orders", "sqlStatement": "SELECT 1"},
        )
        staging = StagingTable(
            table="stg_orders",
            type="st",
            cdcSettings={
                "keys": ["id"],
                "sequence_by": "updated_at",
                "scd_type": "1",
            },
        )
        result = dataflow._get_cdc_settings(flow, {"stg_orders": staging})
        assert result["cdc_settings"].sequence_by == "updated_at"

    def test_get_cdc_settings_raises_when_staging_table_missing(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec())
        flow = FlowAppendSql(
            flowName="f_staging",
            flowType="append_sql",
            flowDetails={"targetTable": "missing_stg", "sqlStatement": "SELECT 1"},
        )
        with pytest.raises(ValueError, match="Staging table not found"):
            dataflow._get_cdc_settings(flow, {})

    def test_prepare_flow_config_uses_target_config_flags_for_target_flow(
        self, pipeline_context,
    ):
        spec = _streaming_spec(
            targetDetails={
                "table": "catalog.schema.orders",
                "type": "st",
                "configFlags": ["disableOperationalMetadata"],
            }
        )
        dataflow = DataFlow(spec)
        flow = FlowAppendSql(
            flowName="f_target",
            flowType="append_sql",
            flowDetails={
                "targetTable": "catalog.schema.orders",
                "sqlStatement": "SELECT 1",
            },
        )
        config = dataflow._prepare_flow_config(flow, {})
        assert config.target_config_flags == ["disableOperationalMetadata"]

    def test_prepare_flow_config_uses_staging_flags_for_non_target_flow(
        self, pipeline_context,
    ):
        dataflow = DataFlow(_streaming_spec())
        flow = FlowAppendSql(
            flowName="f_staging",
            flowType="append_sql",
            flowDetails={"targetTable": "stg_orders", "sqlStatement": "SELECT 1"},
        )
        staging = StagingTable(
            table="stg_orders",
            type="st",
            configFlags=["disableOperationalMetadata"],
        )
        config = dataflow._prepare_flow_config(flow, {"stg_orders": staging})
        assert config.target_config_flags == ["disableOperationalMetadata"]


class TestDataFlowQualifyFlowTarget:
    """Issue #180: a flow may name the main target without its database."""

    @staticmethod
    def _dataflow(**target):
        details = {"database": "my_db", "table": "orders", "type": "st", **target}
        return DataFlow(_streaming_spec(
            targetDetails=details,
            cdcSettings={"keys": ["id"], "sequence_by": "updated_at", "scd_type": "1"},
        ))

    @staticmethod
    def _flow(target_table):
        return FlowAppendSql(
            flowName="f_load",
            flowType="append_sql",
            flowDetails={"targetTable": target_table, "sqlStatement": "SELECT 1"},
        )

    def test_bare_main_target_is_qualified(self, pipeline_context):
        dataflow = self._dataflow()
        flow = self._flow("orders")
        dataflow._qualify_flow_target(flow, {})
        assert flow.targetTable == "my_db.orders"
        # Previously raised "Staging table not found for CDC settings retrieval: orders"
        assert dataflow._get_cdc_settings(flow, {})["cdc_settings"].keys == ["id"]

    def test_qualified_main_target_is_unchanged(self, pipeline_context):
        flow = self._flow("my_db.orders")
        self._dataflow()._qualify_flow_target(flow, {})
        assert flow.targetTable == "my_db.orders"

    def test_staging_table_with_same_bare_name_wins(self, pipeline_context):
        staging = StagingTable(table="orders", type="st")
        flow = self._flow("orders")
        self._dataflow()._qualify_flow_target(flow, {"orders": staging})
        assert flow.targetTable == "orders"

    def test_bare_name_of_qualified_staging_table_is_not_rerouted(self, pipeline_context):
        """A staging table in another database keeps its bare reference; it must not
        be silently moved to the main target."""
        staging_tables = FlowGroup(
            flowGroupId="main", flows={},
            stagingTables={"orders": {"database": "stg_db", "type": "st"}},
        ).get_staging_tables()
        assert list(staging_tables) == ["stg_db.orders"]
        dataflow = self._dataflow()
        flow = self._flow("orders")
        dataflow._qualify_flow_target(flow, staging_tables)
        assert flow.targetTable == "orders"
        with pytest.raises(ValueError, match="Staging table not found"):
            dataflow._get_cdc_settings(flow, staging_tables)

    def test_unrelated_name_is_unchanged(self, pipeline_context):
        flow = self._flow("other_table")
        self._dataflow()._qualify_flow_target(flow, {})
        assert flow.targetTable == "other_table"

    def test_no_database_is_a_noop(self, pipeline_context):
        dataflow = DataFlow(_streaming_spec(targetDetails={"table": "orders", "type": "st"}))
        flow = self._flow("orders")
        dataflow._qualify_flow_target(flow, {})
        assert flow.targetTable == "orders"

    def test_sink_target_is_never_rewritten(self, pipeline_context):
        spec = DataflowSpec(
            dataFlowId="sink_flow",
            dataFlowGroup="grp",
            dataFlowType="standard",
            targetFormat=TargetType.KAFKA_SINK,
            targetDetails={"name": "kafka_out"},
            flowGroups=[],
        )
        flow = self._flow("kafka_out")
        DataFlow(spec)._qualify_flow_target(flow, {})
        assert flow.targetTable == "kafka_out"

    def test_mv_flow_with_bare_target_resolves_as_main_target(self, pipeline_context, monkeypatch):
        """The reported #180 shape: an MV target with a database and a bare flow target."""
        monkeypatch.setattr("lakeflow_framework.dataflow.view.View.create_view",
                            lambda self, *a, **k: None)
        dataflow = DataFlow(_streaming_spec(targetDetails={
            "database": "my_database", "table": "my_table", "type": "mv", "sourceView": "v_src",
        }))
        flow = FlowGroup(flowGroupId="main", flows={"f_mv": {
            "flowType": "materialized_view",
            "flowDetails": {"targetTable": "my_table", "sourceView": "v_src"},
            "views": {"v_src": {"mode": "batch", "sourceType": "delta",
                                "sourceDetails": {"database": "db", "table": "src"}}},
        }}).get_flows()["f_mv"]
        # Previously raised "Staging table not found for CDC settings retrieval: my_table"
        dataflow._create_flow(flow, {})
        assert flow.targetTable == "my_database.my_table"

    def test_create_flow_qualifies_before_lookups(self, pipeline_context, monkeypatch):
        seen = []
        monkeypatch.setattr(FlowAppendSql, "create_flow",
                            lambda self, *a, **k: seen.append(self.targetTable))
        self._dataflow()._create_flow(self._flow("orders"), {})
        assert seen == ["my_db.orders"]


class TestDataFlowStandaloneViews:
    """Flow-group ``views`` are created before the flows, independent of them."""

    def test_creates_standalone_views_before_flows(self, pipeline_context, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "lakeflow_framework.dataflow.view.View.create_view",
            lambda self, dataflow_config, view_config=None, quarantine_rules=None: calls.append(
                ("view", self.viewName, view_config.target_config_flags, quarantine_rules)),
        )
        monkeypatch.setattr(
            "lakeflow_framework.dataflow.dataflow.DataFlow._create_flow",
            lambda self, flow, staging_tables: calls.append(("flow", flow.flowName)),
        )
        spec = _streaming_spec(targetDetails={
            "table": "catalog.schema.orders", "type": "st",
            "configFlags": ["disableOperationalMetadata"],
        })
        dataflow = DataFlow(spec)
        group = FlowGroup(
            flowGroupId="main",
            views={"v_clean": {"mode": "batch", "sourceType": "sql",
                               "sourceDetails": {"sqlStatement": "SELECT 1"}}},
            flows={"f_load": {"flowType": "append_sql", "flowDetails": {
                "targetTable": "catalog.schema.orders", "sqlStatement": "SELECT * FROM v_clean"}}},
        )
        dataflow._create_flow_group(group)
        assert calls == [
            ("view", "v_clean", ["disableOperationalMetadata"], None),
            ("flow", "f_load"),
        ]

    def test_no_standalone_views_is_a_noop(self, pipeline_context, monkeypatch):
        created = []
        monkeypatch.setattr(
            "lakeflow_framework.dataflow.view.View.create_view",
            lambda self, *a, **k: created.append(self.viewName),
        )
        monkeypatch.setattr(
            "lakeflow_framework.dataflow.dataflow.DataFlow._create_flow", lambda self, flow, st: None)
        DataFlow(_streaming_spec())._create_flow_group(FlowGroup(flowGroupId="main", flows={}))
        assert created == []


class TestDataFlowRegistrationOrder:
    def test_create_dataflow_registers_quarantine_before_target(self, pipeline_context, monkeypatch):
        """Deferred quarantine registration runs first in create_dataflow, as it did in __init__ (#190)."""
        events = []

        class FakeQuarantineManager:
            def __init__(self, **kwargs):
                assert kwargs["defer_registration"] is True
                self.quarantine_rules = "NOT(id_ok)"

            def add_quarantine_columns_delta(self, target_details):
                return target_details

            def register_pending(self):
                events.append("quarantine")

        monkeypatch.setattr(
            "lakeflow_framework.dataflow.dataflow.QuarantineManager", FakeQuarantineManager
        )
        monkeypatch.setattr(
            "lakeflow_framework.dataflow.targets.base.BaseTargetDelta.create_table",
            lambda self, *a, **k: events.append("target"),
        )
        spec = _streaming_spec(
            dataQualityExpectationsEnabled=True,
            dataQualityExpectations={
                "expectationsJson": {},
                "expectRules": {"id_ok": "id IS NOT NULL"},
            },
            quarantineMode=QuarantineMode.TABLE,
        )
        DataFlow(spec).create_dataflow()
        assert events == ["quarantine", "target"]
