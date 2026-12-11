"""Unit tests for dlt_pipeline_builder.py - mandatory / optional pipeline configuration."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor as RealThreadPoolExecutor
from types import SimpleNamespace
import threading

import pytest

from lakeflow_framework.constants import DLTPipelineSettingKeys, FrameworkSettings
from lakeflow_framework.dlt_pipeline_builder import DLTPipelineBuilder


class _FakeConf:
    def __init__(self, values):
        self._values = values

    def get(self, key, default=None):
        return self._values.get(key, default)


def _builder_with_conf(conf_values):
    """Bare instance (no __init__) so only _load_mandatory_paths is exercised."""
    builder = DLTPipelineBuilder.__new__(DLTPipelineBuilder)
    builder.spark = SimpleNamespace(conf=_FakeConf(conf_values))
    return builder


def _base_conf(framework_src_path):
    return {
        DLTPipelineSettingKeys.BUNDLE_SOURCE_PATH: "/Workspace/bundle/src",
        DLTPipelineSettingKeys.FRAMEWORK_SOURCE_PATH: str(framework_src_path),
    }


def _builder_for_initialize(pipeline_config, dataflow_specs=("spec-a", "spec-b")):
    builder = DLTPipelineBuilder.__new__(DLTPipelineBuilder)
    builder.pipeline_config = pipeline_config
    builder.dataflow_specs = list(dataflow_specs)
    builder.default_max_workers = 2
    builder.logger = SimpleNamespace(info=lambda *a, **k: None)
    builder.framework_path = "/fw"
    builder.bundle_path = "/bundle"
    return builder


class TestInitializePipelineThreading:
    def test_threading_disabled_when_key_omitted(self, monkeypatch):
        builder = _builder_for_initialize({})
        pool_sizes = []

        class TrackingPool(RealThreadPoolExecutor):
            def __init__(self, *args, **kwargs):
                pool_sizes.append(kwargs.get("max_workers"))
                super().__init__(*args, **kwargs)

        created = []

        class FakeDataFlow:
            def __init__(self, dataflow_spec=None):
                created.append(dataflow_spec)

            def create_dataflow(self):
                return None

        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.run_init_scripts",
            lambda *a, **k: None,
        )
        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.ThreadPoolExecutor",
            TrackingPool,
        )
        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.DataFlow",
            FakeDataFlow,
        )

        builder.initialize_pipeline()

        assert pool_sizes == []
        assert created == ["spec-a", "spec-b"]

    def test_threading_disabled_uses_sequential_path(self, monkeypatch):
        builder = _builder_for_initialize(
            {FrameworkSettings.PIPELINE_BUILDER_DISABLE_THREADING_KEY: True}
        )
        pool_sizes = []
        order = []

        class TrackingPool(RealThreadPoolExecutor):
            def __init__(self, *args, **kwargs):
                pool_sizes.append(kwargs.get("max_workers"))
                super().__init__(*args, **kwargs)

        class FakeDataFlow:
            def __init__(self, dataflow_spec=None):
                order.append(dataflow_spec)

            def create_dataflow(self):
                return None

        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.run_init_scripts",
            lambda *a, **k: None,
        )
        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.ThreadPoolExecutor",
            TrackingPool,
        )
        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.DataFlow",
            FakeDataFlow,
        )

        builder.initialize_pipeline()

        assert pool_sizes == []
        assert order == ["spec-a", "spec-b"]

    def test_threaded_build_then_register_on_main_thread_in_spec_order(self, monkeypatch):
        """Regression for #190: SDP registration must never run on a worker thread.

        When pipeline_builder_disable_threading is explicitly False, DataFlow construction
        may run in parallel, but create_dataflow (which makes the SDP calls) runs on the
        main thread, in spec order, after every build has finished.
        """
        builder = _builder_for_initialize(
            {FrameworkSettings.PIPELINE_BUILDER_DISABLE_THREADING_KEY: False},
            dataflow_specs=("spec-a", "spec-b", "spec-c"),
        )
        main_thread = threading.get_ident()
        events = []

        class FakeDataFlow:
            def __init__(self, dataflow_spec=None):
                self.spec = dataflow_spec
                events.append(("build", dataflow_spec, threading.get_ident()))

            def create_dataflow(self):
                events.append(("register", self.spec, threading.get_ident()))

        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.run_init_scripts",
            lambda *a, **k: None,
        )
        monkeypatch.setattr(
            "lakeflow_framework.dlt_pipeline_builder.DataFlow",
            FakeDataFlow,
        )

        builder.initialize_pipeline()

        builds = [event for event in events if event[0] == "build"]
        registers = [event for event in events if event[0] == "register"]
        # Builds run on parallel workers, so their finish order is not deterministic.
        assert sorted(spec for _, spec, _ in builds) == ["spec-a", "spec-b", "spec-c"]
        # Registration is sequential, so its order is the spec order.
        assert [spec for _, spec, _ in registers] == ["spec-a", "spec-b", "spec-c"]
        assert events[: len(builds)] == builds
        assert all(thread != main_thread for _, _, thread in builds)
        assert all(thread == main_thread for _, _, thread in registers)


class TestLoadMandatoryPaths:
    def test_workspace_host_is_not_mandatory(self):
        # Regression for #138: a DAB target that follows the CLI profile resolves
        # ${workspace.host} to "" and every pipeline failed at startup.
        assert DLTPipelineSettingKeys.WORKSPACE_HOST not in DLTPipelineBuilder.MANDATORY_CONFIG_PARAMS

    def test_missing_source_paths_still_raise(self, framework_src_path):
        builder = _builder_with_conf({})
        with pytest.raises(ValueError, match="Missing mandatory config parameters"):
            builder._load_mandatory_paths()

    def test_workspace_host_from_pipeline_configuration(self, framework_src_path):
        conf = {**_base_conf(framework_src_path), DLTPipelineSettingKeys.WORKSPACE_HOST: "https://adb-1.azuredatabricks.net"}
        builder = _builder_with_conf(conf)
        builder._load_mandatory_paths()
        assert builder.workspace_host == "https://adb-1.azuredatabricks.net"
        assert builder.bundle_path == "/Workspace/bundle/src"
        assert builder.framework_path == str(framework_src_path)

    def test_workspace_host_falls_back_to_spark_workspace_url(self, framework_src_path):
        conf = {
            **_base_conf(framework_src_path),
            DLTPipelineSettingKeys.WORKSPACE_HOST: "",  # what an unpinned ${workspace.host} resolves to
            DLTPipelineBuilder.SPARK_WORKSPACE_URL_CONF: "adb-1.azuredatabricks.net",
        }
        builder = _builder_with_conf(conf)
        builder._load_mandatory_paths()
        assert builder.workspace_host == "adb-1.azuredatabricks.net"

    def test_workspace_host_none_when_neither_available(self, framework_src_path):
        builder = _builder_with_conf(_base_conf(framework_src_path))
        builder._load_mandatory_paths()
        assert builder.workspace_host is None
