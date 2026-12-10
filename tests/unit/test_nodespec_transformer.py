"""Unit tests for the nodespec (node-graph) spec transformer.

Focus areas:
- basic source -> target streaming transformation
- the data_quality block with quarantine nested inside it
  (``data_quality.enabled`` / ``data_quality.quarantine.mode`` /
  ``data_quality.quarantine.target``)
- materialized-view expansion
- factory registration of the ``nodespec`` type
"""

from __future__ import annotations

import pytest

from lakeflow_framework.dataflow.enums import FlowType, TableType
from lakeflow_framework.dataflow_spec_builder.transformer.factory import SpecTransformerFactory
from lakeflow_framework.dataflow_spec_builder.transformer.nodespec import NodespecSpecTransformer


def _source(name="v_source_customer", table="customer"):
    return {
        "name": name,
        "node_type": "source",
        "source_type": "delta",
        "config": {"mode": "stream", "database": "db", "table": table, "cdf_enabled": True},
    }


def _spec(*nodes):
    return {
        "dataFlowId": "nodespec_test",
        "dataFlowGroup": "grp",
        "dataFlowType": "nodespec",
        "nodes": list(nodes),
    }


class TestNodespecStreaming:
    def test_source_to_target_produces_streaming_flow(self, pipeline_context):
        spec = _spec(
            _source(),
            {
                "name": "target_customer",
                "node_type": "target",
                "config": {
                    "table": "customer_silver",
                    "sources": [{"view": "v_source_customer", "flow": "f_load"}],
                },
            },
        )
        result = NodespecSpecTransformer().transform(spec)
        assert result["targetDetails"]["table"] == "customer_silver"
        assert result["targetDetails"]["type"] == TableType.STREAMING
        flow = next(iter(result["flowGroups"][0]["flows"].values()))
        assert flow["flowType"] == FlowType.APPEND_VIEW


class TestNodespecSourcesFlowNaming:
    """A bare view name derives the flow name the framework itself would use
    (``f_<view>``), so migrated specs need not restate a name the author never
    wrote. An explicit {view, flow} pins an authored name."""

    def _target(self, sources_value):
        return _spec(
            _source(),
            {
                "name": "target_customer",
                "node_type": "target",
                "config": {"table": "customer_silver", "sources": sources_value},
            },
        )

    def test_bare_view_name_derives_legacy_flow_name(self, pipeline_context):
        result = NodespecSpecTransformer().transform(self._target(["v_source_customer"]))
        assert set(result["flowGroups"][0]["flows"]) == {"f_v_source_customer"}

    def test_explicit_flow_name_is_preserved(self, pipeline_context):
        result = NodespecSpecTransformer().transform(
            self._target([{"view": "v_source_customer", "flow": "f_authored"}]))
        assert set(result["flowGroups"][0]["flows"]) == {"f_authored"}


class TestNodespecDataQuality:
    def _dq_target(self, data_quality):
        return _spec(
            _source(),
            {
                "name": "target_customer",
                "node_type": "target",
                "config": {
                    "table": "customer_silver",
                    "data_quality": data_quality,
                    "sources": [{"view": "v_source_customer", "flow": "f_load"}],
                },
            },
        )

    def test_quarantine_table_nested_under_data_quality(self, pipeline_context):
        spec = self._dq_target({
            "enabled": True,
            "expectations_path": "./customer_dqe.json",
            "quarantine": {
                "mode": "table",
                "target": {"target_format": "delta"},
            },
        })
        result = NodespecSpecTransformer().transform(spec)
        assert result["dataQualityExpectationsEnabled"] is True
        assert result["dataQualityExpectationsPath"] == "./customer_dqe.json"
        assert result["quarantineMode"] == "table"
        assert result["quarantineTargetDetails"] == {"target_format": "delta"}

    def test_enabled_false_is_honoured(self, pipeline_context):
        spec = self._dq_target({
            "enabled": False,
            "expectations_path": "./customer_dqe.json",
        })
        result = NodespecSpecTransformer().transform(spec)
        assert result["dataQualityExpectationsEnabled"] is False

    def test_enabled_defaults_true_when_omitted(self, pipeline_context):
        spec = self._dq_target({"expectations_path": "./customer_dqe.json"})
        result = NodespecSpecTransformer().transform(spec)
        assert result["dataQualityExpectationsEnabled"] is True

    def test_quarantine_flag_mode_has_no_target(self, pipeline_context):
        spec = self._dq_target({
            "enabled": True,
            "expectations_path": "./customer_dqe.json",
            "quarantine": {"mode": "flag"},
        })
        result = NodespecSpecTransformer().transform(spec)
        assert result["quarantineMode"] == "flag"
        assert "quarantineTargetDetails" not in result

    def test_data_quality_not_leaked_into_target(self, pipeline_context):
        spec = self._dq_target({
            "enabled": True,
            "expectations_path": "./customer_dqe.json",
            "quarantine": {"mode": "flag"},
        })
        result = NodespecSpecTransformer().transform(spec)
        assert "dataQuality" not in result["targetDetails"]
        assert "quarantine" not in result["targetDetails"]


class TestNodespecMaterializedView:
    def test_mv_target_expands_to_mv_spec(self, pipeline_context):
        spec = _spec(
            _source(name="v_mv_source", table="customer"),
            {
                "name": "target_customer_summary_mv",
                "node_type": "target",
                "config": {
                    "table": "customer_summary_mv",
                    "table_type": "mv",
                    "sources": [{"view": "v_mv_source", "flow": "f_mv_load"}],
                },
            },
        )
        results = NodespecSpecTransformer().transform(spec)
        mv_specs = [
            s for s in (results if isinstance(results, list) else [results])
            if s["targetDetails"].get("type") == TableType.MATERIALIZED_VIEW
        ]
        assert len(mv_specs) == 1
        assert mv_specs[0]["targetDetails"]["table"] == "customer_summary_mv"
        flow = next(iter(mv_specs[0]["flowGroups"][0]["flows"].values()))
        assert flow["flowDetails"]["targetTable"] == "customer_summary_mv"

    def test_mv_target_with_database_qualifies_flow_target_table(self, pipeline_context):
        """Issue #180: the runtime qualifies the target as ``database.table``, so the
        MV flow's targetTable must match or it is mistaken for a staging table."""
        spec = _spec(
            _source(name="v_mv_source", table="customer"),
            {
                "name": "dim_revenue_company_target",
                "node_type": "target",
                "config": {
                    "table_type": "mv",
                    "database": "my_database",
                    "table": "my_table",
                    "sources": ["v_mv_source"],
                },
            },
        )
        results = NodespecSpecTransformer().transform(spec)
        mv_spec = next(
            s for s in (results if isinstance(results, list) else [results])
            if s["targetDetails"].get("type") == TableType.MATERIALIZED_VIEW
        )
        # targetDetails stays unqualified — the runtime folds `database` in itself.
        assert mv_spec["targetDetails"]["table"] == "my_table"
        assert mv_spec["targetDetails"]["database"] == "my_database"
        flow = next(iter(mv_spec["flowGroups"][0]["flows"].values()))
        assert flow["flowType"] == FlowType.MATERIALIZED_VIEW
        assert flow["flowDetails"]["targetTable"] == "my_database.my_table"

    def test_mv_with_database_fed_by_sql_transformation(self, pipeline_context):
        """Issue #180 as reported: source -> SQL transformation -> MV with a database."""
        spec = _spec(
            _source(name="v_mv_source", table="customer"),
            {
                "name": "t_revenue",
                "node_type": "transformation",
                "transformation_type": "sql",
                "config": {"sql_statement": "SELECT * FROM stream(v_mv_source)"},
            },
            {
                "name": "dim_revenue_company_target",
                "node_type": "target",
                "config": {
                    "table_type": "mv",
                    "database": "my_database",
                    "table": "my_table",
                    "sources": ["t_revenue"],
                },
            },
        )
        results = NodespecSpecTransformer().transform(spec)
        mv_spec = next(
            s for s in (results if isinstance(results, list) else [results])
            if s["targetDetails"].get("type") == TableType.MATERIALIZED_VIEW
        )
        flows = list(mv_spec["flowGroups"][0]["flows"].values())
        assert len(flows) == 1
        assert flows[0]["flowType"] == FlowType.MATERIALIZED_VIEW
        assert flows[0]["flowDetails"]["targetTable"] == "my_database.my_table"


class TestNodespecMultipleMaterializedViews:
    """Issue #185: MV targets sharing source or transformation views define each
    view once per pipeline, while each MV keeps its own target and flow."""

    @staticmethod
    def _mv(table, source, **config):
        return TestNodespecChainedTransformations._target(table, source, table_type="mv", **config)

    @staticmethod
    def _flows(specs):
        return [next(iter(s["flowGroups"][0]["flows"].values())) for s in specs]

    def test_mvs_on_same_source_define_view_once(self, pipeline_context):
        specs = NodespecSpecTransformer().transform(_spec(
            _source(),
            self._mv("mv_a", "v_source_customer", database="gold"),
            self._mv("mv_b", "v_source_customer", database="gold"),
        ))
        assert len(specs) == 2
        assert TestNodespecChainedTransformations._flow_views(specs) == ["v_source_customer"]
        first, second = self._flows(specs)
        assert first["views"]["v_source_customer"]["mode"] == "batch"
        assert "views" not in second
        assert [s["targetDetails"]["sourceView"] for s in specs] == ["v_source_customer"] * 2
        assert [f["flowDetails"]["targetTable"] for f in (first, second)] == ["gold.mv_a", "gold.mv_b"]

    def test_mvs_on_transformations_share_source_views(self, pipeline_context):
        sql = TestNodespecChainedTransformations._sql
        specs = NodespecSpecTransformer().transform(_spec(
            _source(),
            _source(name="v_src2", table="orders"),
            sql("v_a", "SELECT * FROM v_source_customer"),
            sql("v_b", "SELECT * FROM v_src2"),
            self._mv("mv_a", "v_a"),
            self._mv("mv_b", "v_b"),
        ))
        defined = TestNodespecChainedTransformations._flow_views(specs)
        assert sorted(defined) == sorted(set(defined))
        assert set(defined) == {"v_a", "v_b", "v_source_customer", "v_src2"}
        first, second = self._flows(specs)
        assert set(second["views"]) == {"v_b"}
        assert all(v["mode"] == "batch" for f in (first, second) for v in f["views"].values())
        assert [s["targetDetails"]["sourceView"] for s in specs] == ["v_a", "v_b"]

    @pytest.mark.parametrize("first_mode, second_mode, warns", [
        (None, "flag", True),
        ("flag", None, True),
        ("flag", "flag", False),
        (None, None, False),
        (None, "off", False),
        (None, "table", False),
    ])
    def test_shared_view_warns_only_on_quarantine_mismatch(self, pipeline_context, caplog,
                                                          first_mode, second_mode, warns):
        def dq(mode):
            return {"data_quality": {"quarantine": {"mode": mode}}} if mode else {}

        with caplog.at_level("WARNING"):
            NodespecSpecTransformer().transform(_spec(
                _source(),
                self._mv("mv_a", "v_source_customer", **dq(first_mode)),
                self._mv("mv_b", "v_source_customer", **dq(second_mode)),
            ))
        assert any("shares view 'v_source_customer'" in r.getMessage() for r in caplog.records) == warns


class TestNodespecChainedTransformations:
    """A transformation can read another transformation's view. SDP builds the
    DAG from the view names in each SQL statement, so every enabled
    transformation is defined as a view: on its target's flow when a target
    reads it, otherwise as a standalone flow-group view."""

    @staticmethod
    def _sql(name, statement, **extra):
        return {"name": name, "node_type": "transformation", "transformation_type": "sql",
                "config": {"sql_statement": statement}, **extra}

    @staticmethod
    def _target(table, source, **config):
        return {"name": f"target_{table}", "node_type": "target",
                "config": {"table": table, "sources": [source], **config}}

    @staticmethod
    def _specs(result):
        return result if isinstance(result, list) else [result]

    @classmethod
    def _flow_views(cls, result):
        return [v for s in cls._specs(result) for g in s["flowGroups"]
                for fl in g["flows"].values() for v in (fl.get("views") or {})]

    @classmethod
    def _standalone(cls, result):
        return {v: d for s in cls._specs(result) for g in s["flowGroups"]
                for v, d in (g.get("views") or {}).items()}

    def test_sql_chain_defines_intermediate_view_standalone(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._sql("enrich", "SELECT * FROM STREAM(v_clean)"),
            self._target("customer_silver", "enrich"),
        )
        result = NodespecSpecTransformer().transform(spec)
        flow = result["flowGroups"][0]["flows"]["f_enrich"]
        assert flow["flowDetails"]["sourceView"] == "v_enrich"
        # the transformation the target reads stays on the target's flow
        assert set(flow["views"]) == {"v_enrich", "v_source_customer"}
        # the intermediate one is standalone, independent of any flow
        assert self._standalone(result) == {
            "v_clean": {"mode": "batch", "sourceType": "sql",
                        "sourceDetails": {"sqlStatement": "SELECT * FROM STREAM(v_source_customer)"}}}

    def test_multi_level_chain_defines_every_step(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._sql("enrich", "SELECT * FROM STREAM(v_clean)"),
            self._sql("shape", "SELECT * FROM STREAM(v_enrich)", output_view_name="v_shaped"),
            self._target("customer_silver", "shape"),
        )
        result = NodespecSpecTransformer().transform(spec)
        assert set(self._standalone(result)) == {"v_clean", "v_enrich"}
        assert "v_shaped" in self._flow_views(result)

    def test_transformation_defined_even_when_no_target_reads_one(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._target("customer_silver", "v_source_customer"),
        )
        assert set(self._standalone(NodespecSpecTransformer().transform(spec))) == {"v_clean"}

    def test_standalone_view_survives_disabled_flow(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._sql("enrich", "SELECT * FROM STREAM(v_clean)"),
            {**self._target("customer_silver", "enrich"), "enabled": False},
        )
        result = NodespecSpecTransformer().transform(spec)
        assert result["flowGroups"][0]["flows"]["f_enrich"]["enabled"] is False
        assert "v_clean" in self._standalone(result)

    def test_sql_can_read_python_transformation(self, pipeline_context):
        spec = _spec(
            _source(),
            {"name": "py_clean", "node_type": "transformation", "transformation_type": "python",
             "config": {"function_path": "clean.py"}},
            self._sql("enrich", "SELECT * FROM STREAM(v_py_clean)"),
            self._target("customer_silver", "enrich"),
        )
        standalone = self._standalone(NodespecSpecTransformer().transform(spec))
        assert standalone["v_py_clean"]["sourceDetails"]["pythonTransform"] == {"functionPath": "clean.py"}

    def test_disabled_transformation_is_not_defined(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("unused", "SELECT 1", enabled=False),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._target("customer_silver", "clean"),
        )
        result = NodespecSpecTransformer().transform(spec)
        assert "v_unused" not in self._standalone(result)
        assert "v_unused" not in self._flow_views(result)

    def test_single_transformation_unchanged(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._target("customer_silver", "clean"),
        )
        result = NodespecSpecTransformer().transform(spec)
        assert "views" not in result["flowGroups"][0]
        assert set(result["flowGroups"][0]["flows"]["f_clean"]["views"]) == {"v_clean", "v_source_customer"}

    def test_every_view_defined_once_across_specs(self, pipeline_context):
        # A streaming target and an MV target split into separate specs in the
        # same pipeline; standalone views must only be emitted once.
        spec = _spec(
            _source(),
            self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._sql("enrich", "SELECT * FROM STREAM(v_clean)"),
            self._target("customer_silver", "enrich"),
            self._target("customer_mv", "v_source_customer", table_type="mv"),
        )
        result = NodespecSpecTransformer().transform(spec)
        assert len(self._specs(result)) == 2
        standalone = [v for s in self._specs(result) for g in s["flowGroups"] for v in (g.get("views") or {})]
        assert standalone == ["v_clean"]
        assert "v_clean" not in self._flow_views(result)


class TestNodespecPythonTransformationSource:
    """A python transformation has no textual reference, so ``config.source``
    names its upstream. Without it, it falls back to the first source node."""

    @staticmethod
    def _py(name, source=None, **config):
        cfg = {"function_path": f"{name}.py", **config}
        if source:
            cfg["source"] = source
        return {"name": name, "node_type": "transformation", "transformation_type": "python", "config": cfg}

    @staticmethod
    def _sql(name, statement):
        return {"name": name, "node_type": "transformation", "transformation_type": "sql",
                "config": {"sql_statement": statement}}

    @staticmethod
    def _target(source):
        return {"name": "target_out", "node_type": "target", "config": {"table": "out", "sources": [source]}}

    @staticmethod
    def _all_views(result):
        group = result["flowGroups"][0]
        views = dict(group.get("views") or {})
        for flow in group["flows"].values():
            views.update(flow.get("views") or {})
        return views

    def _reads(self, result, view):
        return self._all_views(result)[view]

    def test_python_after_sql_reads_the_sql_view(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("v_clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._py("v_enrich", source="v_clean"),
            self._target("v_enrich"),
        )
        result = NodespecSpecTransformer().transform(spec)
        details = self._reads(result, "v_enrich")
        assert details["mode"] == "stream"
        assert details["sourceDetails"] == {"database": "live", "table": "v_clean",
                                            "pythonTransform": {"functionPath": "v_enrich.py"}}
        assert "v_clean" in result["flowGroups"][0]["views"]

    def test_mode_applies_when_upstream_is_sql(self, pipeline_context):
        spec = _spec(
            _source(),
            self._sql("v_clean", "SELECT * FROM v_source_customer"),
            self._py("v_enrich", source="v_clean", mode="batch"),
            self._target("v_enrich"),
        )
        assert self._reads(NodespecSpecTransformer().transform(spec), "v_enrich")["mode"] == "batch"

    def test_python_after_python_inherits_upstream_mode(self, pipeline_context):
        batch_source = {**_source(), "config": {**_source()["config"], "mode": "batch"}}
        spec = _spec(
            batch_source,
            self._py("v_first", source="v_source_customer"),
            self._py("v_second", source="v_first"),
            self._target("v_second"),
        )
        views = self._all_views(NodespecSpecTransformer().transform(spec))
        assert views["v_second"]["sourceDetails"]["table"] == "v_first"
        assert views["v_second"]["mode"] == "batch"
        assert views["v_first"]["sourceDetails"]["table"] == "v_source_customer"

    def test_source_can_be_a_node_name_or_its_view_name(self, pipeline_context):
        for ref in ("clean", "v_clean_out"):
            spec = _spec(
                _source(),
                {**self._sql("clean", "SELECT * FROM STREAM(v_source_customer)"), "output_view_name": "v_clean_out"},
                self._py("v_enrich", source=ref),
                self._target("v_enrich"),
            )
            assert self._reads(NodespecSpecTransformer().transform(spec), "v_enrich")["sourceDetails"]["table"] == "v_clean_out"

    def test_without_source_falls_back_to_first_source_and_warns(self, pipeline_context, caplog):
        spec = _spec(
            _source(),
            self._sql("v_clean", "SELECT * FROM STREAM(v_source_customer)"),
            self._py("v_enrich"),
            self._target("v_enrich"),
        )
        transformer = NodespecSpecTransformer()
        transformer.logger.propagate = True
        with caplog.at_level("WARNING"):
            result = transformer.transform(spec)
        assert self._reads(result, "v_enrich")["sourceDetails"]["table"] == "v_source_customer"
        assert "set config.source" in caplog.text

    @pytest.mark.parametrize("ref, message", [
        ("v_missing", "not a node in this spec"),
        ("target_out", "is a target node"),
        ("v_disabled", "is disabled"),
    ])
    def test_invalid_source_is_rejected(self, pipeline_context, ref, message):
        spec = _spec(
            _source(),
            {**self._sql("v_disabled", "SELECT 1"), "enabled": False},
            self._py("v_enrich", source=ref),
            self._target("v_enrich"),
        )
        with pytest.raises(ValueError, match=message):
            NodespecSpecTransformer().transform(spec)

    def test_python_cycle_is_rejected(self, pipeline_context):
        spec = _spec(
            _source(),
            self._py("v_a", source="v_b"),
            self._py("v_b", source="v_a"),
            self._target("v_b"),
        )
        with pytest.raises(ValueError, match="cycle via config.source: v_a -> v_b -> v_a"):
            NodespecSpecTransformer().transform(spec)


class TestNodespecSnapshotFlows:
    """Snapshot targets read their source directly; the SDP snapshot API takes no
    flow name, so we must not synthesize a differently-named flow for a *staging*
    snapshot (the runtime builds it from the staging table's own settings)."""

    _SNAP = {
        "keys": ["id"], "scd_type": "1", "snapshot_type": "historical",
        "source_type": "file", "source": {"format": "csv", "path": "/data/s_{version}.csv"},
    }

    def test_terminal_historical_snapshot_keeps_its_flow(self, pipeline_context):
        spec = _spec({
            "name": "target_dim",
            "node_type": "target",
            "config": {"database": "db", "table": "dim", "cdc_snapshot_settings": self._SNAP},
        })
        result = NodespecSpecTransformer().transform(spec)
        flows = result["flowGroups"][0]["flows"]
        # terminal snapshot target needs a flow entry to drive the runtime
        assert len(flows) == 1
        assert next(iter(flows.values()))["flowDetails"]["targetTable"] == "db.dim"

    def test_staging_snapshot_emits_no_synthetic_flow(self, pipeline_context):
        # staging snapshot target (feeds the terminal target) + an append into the
        # terminal target. The staging snapshot must NOT get its own synthesized
        # flow — only the authored append flow should appear.
        spec = _spec(
            {
                "name": "target_stg",
                "node_type": "target",
                "config": {"table": "stg", "cdc_snapshot_settings": self._SNAP},
            },
            {
                "name": "v_stg_read",
                "node_type": "source",
                "source_type": "delta",
                "config": {"mode": "stream", "table": "stg", "as_view": False},
            },
            {
                "name": "target_final",
                "node_type": "target",
                "config": {
                    "database": "db", "table": "final",
                    "sources": [{"view": "v_stg_read", "flow": "f_stg_append"}],
                },
            },
        )
        result = NodespecSpecTransformer().transform(spec)
        fg = result["flowGroups"][0]
        # staging table is still registered (runtime drives its snapshot flow)
        assert "stg" in (fg.get("stagingTables") or {})
        # only the authored append flow — no f_historical_snapshot_for_stg
        assert set(fg["flows"]) == {"f_stg_append"}


class TestNodespecFactory:
    def test_factory_creates_nodespec_transformer(self, pipeline_context):
        assert isinstance(
            SpecTransformerFactory.create_transformer("nodespec"),
            NodespecSpecTransformer,
        )
