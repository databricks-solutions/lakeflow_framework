"""
Nodespec Spec Transformer.

Converts a node-based dataflow spec (source -> transformation -> target nodes)
into the framework's flow-based spec. Sources/transformations become views;
targets become the spec target table or staging tables (each carrying its own
CDC / data quality / quarantine settings). The terminal target (not consumed by
another node) becomes the backend ``targetDetails``; the rest become staging
tables. ``table_type: "mv"`` targets each become their own flow spec, so a mixed
spec returns a list.

The snake_case -> camelCase translation is centralised: one global key map
(``_KEYS``) plus ``_camel`` (flat) / ``_deep_camel`` (nested blobs). Each builder
copies every config key that isn't "structural" (``_HANDLED`` — sources,
cdc_*, data_quality, quarantine, sink_*, ...); everything else is passthrough
table/source detail.
"""
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple, Set, Union

import lakeflow_framework.utility as utility
from lakeflow_framework.dataflow.enums import FlowType, Mode, QuarantineMode, TableType, TargetType

from .base import BaseSpecTransformer


# The single snake_case -> camelCase map. Identity keys (database, table, path,
# comment, name, tokens, private, ...) need no entry. Used both for flat detail
# conversion and recursive conversion of nested blobs (snapshot CDC, table
# migration, sink config).
_KEYS = {
    "schema_path": "schemaPath", "table_properties": "tableProperties",
    "partition_columns": "partitionColumns", "cluster_by_columns": "clusterByColumns",
    "cluster_by_auto": "clusterByAuto", "spark_conf": "sparkConf", "row_filter": "rowFilter",
    "config_flags": "configFlags", "cdf_enabled": "cdfEnabled", "table_path": "tablePath",
    "reader_options": "readerOptions", "sql_path": "sqlPath", "sql_statement": "sqlStatement",
    "function_path": "functionPath", "python_module": "pythonModule", "select_exp": "selectExp",
    "where_clause": "whereClause", "refresh_policy": "refreshPolicy",
    "starting_version_from_dlt_setup": "startingVersionFromDLTSetup",
    "cdf_change_type_override": "cdfChangeTypeOverride",
    # nested snapshot-CDC / table-migration keys
    "snapshot_type": "snapshotType", "source_type": "sourceType", "version_type": "versionType",
    "version_column": "versionColumn", "starting_version": "startingVersion",
    "datetime_format": "datetimeFormat", "deduplicate_mode": "deduplicateMode",
    "recursive_file_lookup": "recursiveFileLookup",
    "catalog_type": "catalogType", "auto_starting_versions_enabled": "autoStartingVersionsEnabled",
    "table_name": "tableName",
    # delta_join nested source/join keys
    "join_mode": "joinMode", "join_type": "joinType",
}

# Keys a target config handles specially, so they are NOT copied into details.
_HANDLED = {
    "sources", "table", "table_type", "enabled", "once", "name",
    "cdc_settings", "cdc_snapshot_settings",
    "data_quality", "table_migration",
    "sink_type", "sink_config", "sink_options", "source_view",
}


def _camel(cfg: Dict, drop: Set[str] = frozenset()) -> Dict:
    """Flat snake->camel rename of top-level keys (values copied verbatim)."""
    return {_KEYS.get(k, k): v for k, v in cfg.items() if k not in drop}


def _deep_camel(obj: Any) -> Any:
    """Recursive snake->camel for nested blobs (snapshot CDC, migration, sink config)."""
    if isinstance(obj, dict):
        return {_KEYS.get(k, k): _deep_camel(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_camel(i) for i in obj]
    return obj


# nodespec authors enum VALUES in snake_case; the backend/legacy formats expect
# camelCase for a few of them. Map those back on the transformer's output.
_SOURCE_TYPE_TO_BACKEND = {"cloud_files": "cloudFiles", "batch_files": "batchFiles", "delta_join": "deltaJoin"}
_CONFIG_FLAG_TO_BACKEND = {"disable_operational_metadata": "disableOperationalMetadata"}


def _values_to_backend(obj: Any) -> Any:
    """Recursively map nodespec snake_case enum values back to backend values
    (sourceType: cloud_files->cloudFiles etc.; configFlags entries). Applied to
    the final flow spec, so it also covers the file/table snapshot sourceType and
    the sql/delta transform sourceType, which are simply left unchanged."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "sourceType" and isinstance(v, str):
                obj[k] = _SOURCE_TYPE_TO_BACKEND.get(v, v)
            elif k == "configFlags" and isinstance(v, list):
                obj[k] = [_CONFIG_FLAG_TO_BACKEND.get(x, x) if isinstance(x, str) else x for x in v]
            else:
                _values_to_backend(v)
    elif isinstance(obj, list):
        for i in obj:
            _values_to_backend(i)
    return obj


def _first(cfg: Dict, *keys: str) -> Dict:
    """{camel(key): value} for the first present snake key (e.g. sql_path|sql_statement)."""
    for k in keys:
        if k in cfg:
            return {_KEYS.get(k, k): cfg[k]}
    return {}


class NodespecSpecTransformer(BaseSpecTransformer):
    """Transform a nodespec node-graph spec into a flow spec (or list of them)."""

    WARN_INLINE_SOURCE_TRANSFORMATIONS_FROM_OUTPUT = False
    FLOW_GROUP_ID = "nodespec_main"
    FLOW_PREFIX = "f_"
    VIEW_PREFIX = "v_"
    SOURCE, TRANSFORMATION, TARGET = "source", "transformation", "target"

    def _process_spec(self, spec_data: Dict) -> Union[Dict, List[Dict]]:
        """Transform a nodespec spec into one flow spec, or a list (streaming + MV)."""
        nodes = spec_data.get("nodes", [])
        if not nodes:
            raise ValueError("Nodespec spec must contain at least one node")

        sources = [n for n in nodes if n.get("node_type", "").lower() == self.SOURCE]
        targets = [n for n in nodes if n.get("node_type", "").lower() == self.TARGET]
        self._warn_inline_sources(sources)
        self._validate(sources, targets, nodes)

        self.lookup = {n.get("name"): n for n in nodes}
        st = [t for t in targets if not self._is_mv(t)]
        mv = [t for t in targets if self._is_mv(t)]

        specs: List[Dict] = []
        if st:
            self.internal = self._internal_sources(sources, st)
            spec_target, others = self._select_spec_target(st, sources, nodes)
            specs.append(self._streaming_spec(spec_data, spec_target, others))
        mv_registered: Dict[str, Optional[str]] = {}  # view -> quarantine mode that shapes it
        for target in mv:
            specs.append(self._mv_spec(spec_data, target, sources, mv_registered))

        if not specs:
            raise ValueError("Nodespec spec must contain at least one target node")
        self._add_standalone_transformations(specs)
        for s in specs:
            _values_to_backend(s)
        return specs if len(specs) > 1 else specs[0]

    @staticmethod
    def _is_mv(target: Dict) -> bool:
        return target.get("config", {}).get("table_type") == "mv"

    # -- validation / warnings --

    def _warn_inline_sources(self, sources: List[Dict]) -> None:
        for node in sources:
            st = node.get("source_type", "delta")
            if st in ("sql", "python"):
                self.logger.warning(
                    "Source node '%s' defines an inline %s transformation (source_type: '%s'). "
                    "This conflates where the data comes from with how it is transformed. Define a "
                    "plain source node and chain a dedicated transformation node off it instead.",
                    node.get("name"), st, st)

    def _validate(self, sources: List[Dict], targets: List[Dict], nodes: List[Dict]) -> None:
        names = {n.get("name") for n in nodes}
        for t in targets:
            for view in self._inputs(t):
                if view[1] not in names:
                    raise ValueError(f"Node '{t.get('name')}' references non-existent input '{view[1]}'")
            if self._is_mv(t) and "source_view" in t.get("config", {}):
                raise ValueError(
                    f"Materialized view target '{t.get('name')}' defines an inline 'source_view'. "
                    "Declare a source node and chain it into the materialized view target via its "
                    "'sources' array instead, the same way every other target is fed.")
        if not targets:
            raise ValueError("Nodespec spec must contain at least one target node")
        self._validate_python_sources(nodes)

        mv_inline_sql = all(
            self._is_mv(t) and (t["config"].get("sql_path") or t["config"].get("sql_statement")) for t in targets)
        snapshot = all(t.get("config", {}).get("cdc_snapshot_settings") for t in targets)
        if not sources and not (mv_inline_sql or snapshot):
            raise ValueError("Nodespec spec must contain at least one source node")

    def _validate_python_sources(self, nodes: List[Dict]) -> None:
        """``config.source`` on a python transformation must name an enabled source
        or transformation node, and python-to-python chains must not cycle."""
        by_name = {n.get("name"): n for n in nodes}
        by_view = {(n.get("output_view_name") or self._view_name(n.get("name", ""))): n for n in nodes}

        def upstream(node):
            ref = node.get("config", {}).get("source")
            if not ref:
                return None
            up = by_name.get(ref) or by_view.get(ref)
            name = node.get("name")
            if up is None:
                raise ValueError(f"Python transformation '{name}' has config.source '{ref}', which is not a node in this spec")
            if up.get("node_type", "").lower() not in (self.SOURCE, self.TRANSFORMATION):
                raise ValueError(f"Python transformation '{name}' has config.source '{ref}', which is a "
                                 f"{up.get('node_type')} node; it must be a source or transformation node")
            if up.get("enabled", True) is False:
                raise ValueError(f"Python transformation '{name}' has config.source '{ref}', which is disabled")
            return up

        for node in nodes:
            if node.get("node_type", "").lower() != self.TRANSFORMATION or node.get("transformation_type") != "python":
                continue
            chain, cur = [node.get("name")], node
            while (up := upstream(cur)) is not None:
                if up.get("name") in chain:
                    raise ValueError("Python transformations form a cycle via config.source: "
                                     + " -> ".join(chain + [up.get("name")]))
                if up.get("node_type", "").lower() != self.TRANSFORMATION or up.get("transformation_type") != "python":
                    break
                chain.append(up.get("name"))
                cur = up

    # -- inputs --

    def _inputs(self, node: Dict) -> List[Tuple[Optional[str], str]]:
        """``sources`` items as (flow_name, view_name).

        Each entry is either a plain view name (the flow name is then derived,
        matching what the runtime would have named it) or a ``{view, flow}``
        object when the flow name was explicitly authored.
        """
        pairs = []
        for item in node.get("config", {}).get("sources", []) or []:
            if isinstance(item, dict) and item.get("view"):
                pairs.append((item.get("flow"), item["view"]))
            elif not isinstance(item, dict):
                pairs.append((None, item))
        return pairs

    # -- shared settings --

    def _settings(self, dst: Dict, cfg: Dict, *, cdc=False, migration=False, dq_default=False) -> None:
        """Copy CDC / data-quality / quarantine / table-migration settings onto `dst`."""
        if cdc:
            if cfg.get("cdc_settings"):
                dst["cdcSettings"] = cfg["cdc_settings"]
            if cfg.get("cdc_snapshot_settings"):
                dst["cdcSnapshotSettings"] = _deep_camel(cfg["cdc_snapshot_settings"])
        dq = cfg.get("data_quality") or {}
        if "enabled" in dq:
            dst["dataQualityExpectationsEnabled"] = dq["enabled"]
        elif dq_default:
            dst["dataQualityExpectationsEnabled"] = bool(dq)
        elif dq:
            dst["dataQualityExpectationsEnabled"] = True
        if dq.get("expectations_path"):
            dst["dataQualityExpectationsPath"] = dq["expectations_path"]
        quarantine = dq.get("quarantine") or {}
        if quarantine.get("mode"):
            dst["quarantineMode"] = quarantine["mode"]
        if quarantine.get("target"):
            dst["quarantineTargetDetails"] = quarantine["target"]
        if migration and cfg.get("table_migration"):
            # Nested `source` maps to backend `sourceDetails` (not via global
            # _KEYS — that would also rename cdc_snapshot_settings.source).
            tm = _deep_camel(cfg["table_migration"])
            if "source" in tm:
                tm["sourceDetails"] = tm.pop("source")
            dst["tableMigrationDetails"] = tm

    def _base(self, spec_data: Dict) -> Dict:
        base = {k: spec_data.get(c) for k, c in
                (("dataFlowId", "dataFlowId"), ("dataFlowGroup", "dataFlowGroup"), ("dataFlowType", "dataFlowType"))}
        base["features"] = spec_data.get("features", {})
        if spec_data.get("dataFlowVersion"):
            base["dataFlowVersion"] = spec_data["dataFlowVersion"]
        return base

    # -- streaming targets --

    def _select_spec_target(self, targets, sources, nodes) -> Tuple[Dict, List[Dict]]:
        """Terminal target (not consumed by another node) becomes the spec target."""
        if len(targets) == 1:
            return targets[0], []
        consumed = {v for n in nodes for _, v in self._inputs(n)}
        source_tables = {s.get("config", {}).get("table") for s in sources} - {None}
        terminal, other = [], []
        for t in targets:
            table = t.get("config", {}).get("table")
            (other if t.get("name") in consumed or table in source_tables else terminal).append(t)
        if not terminal:
            raise ValueError("Could not determine spec target: all target nodes are consumed by other nodes")
        if len(terminal) > 1:
            self.logger.warning("Multiple terminal targets found %s. Using last target '%s' as spec target.",
                                [t.get("name") for t in terminal], terminal[-1].get("name"))
        return terminal[-1], other + terminal[:-1]

    def _streaming_spec(self, spec_data: Dict, spec_target: Dict, others: List[Dict]) -> Dict:
        cfg = spec_target.get("config", {})
        fmt = spec_target.get("target_type", "delta")
        has_cdc = bool(cfg.get("cdc_settings") or cfg.get("cdc_snapshot_settings"))

        spec = self._base(spec_data)
        spec["targetFormat"] = fmt
        spec["targetDetails"] = self._target_details(cfg) if fmt == "delta" else self._sink_details(cfg)
        spec["tags"] = spec_data.get("tags", {})
        self._settings(spec, cfg, cdc=True, migration=True, dq_default=True)
        spec["flowGroups"] = [self._flow_group(spec_target, others, has_cdc)]
        return spec

    def _target_details(self, cfg: Dict) -> Dict:
        return {"table": cfg.get("table"), "type": TableType.STREAMING, **_camel(cfg, _HANDLED)}

    def _sink_details(self, cfg: Dict) -> Dict:
        details: Dict[str, Any] = {}
        if "name" in cfg:
            details["name"] = cfg["name"]
        if "sink_type" in cfg:
            details["type"] = cfg["sink_type"]
        if "sink_options" in cfg:
            details["sinkOptions"] = cfg["sink_options"]
        if "sink_config" in cfg:
            details["config"] = _deep_camel(cfg["sink_config"])
        return details

    def _flow_group(self, spec_target: Dict, others: List[Dict], has_cdc: bool) -> Dict:
        group = {"flowGroupId": self.FLOW_GROUP_ID, "flows": {}}
        staging = {}
        for t in others:
            cfg = t.get("config", {})
            table = cfg.get("table")
            if table and table not in staging:
                entry = {"type": "ST", **_camel(cfg, _HANDLED)}
                self._settings(entry, cfg, cdc=True)
                staging[table] = entry
        if staging:
            group["stagingTables"] = staging

        registered: Set[str] = set()  # views already attached (avoid SDP "Cannot redefine")
        by_table: Dict[str, List[Dict]] = defaultdict(list)
        for t in others + [spec_target]:
            cfg = t.get("config", {})
            table = cfg.get("table") or cfg.get("name")
            if table:
                by_table[table].append(t)

        counter = 0
        for table, ts in by_table.items():
            for t in ts:
                counter = self._add_flows(group, t, table, spec_target, has_cdc, registered, counter)
        return group

    def _add_flows(self, group, target, table, spec_target, has_cdc, registered, counter) -> int:
        cfg = target.get("config", {})
        name = target.get("name")
        enabled = target.get("enabled", True)
        inputs = self._inputs(target)

        # Name the flow's target the way the runtime names the table.
        target_ref = utility.qualify_table_name(table, cfg.get("database"))

        if not inputs:  # only valid for snapshot CDC targets (snapshot reads its source directly)
            snap = cfg.get("cdc_snapshot_settings") or {}
            if not snap:
                self.logger.warning(f"Target '{name}' has no inputs, skipping")
                return counter

            # A snapshot target reads its source directly — the SDP
            # `create_auto_cdc_from_snapshot_flow` API is self-contained and takes
            # no flow name (and the framework never passes one), so SDP always
            # names the flow after its target table. It therefore has no incoming
            # flow to model.
            #
            # For a *staging* (non-terminal) snapshot target the runtime builds
            # the snapshot flow directly from the staging table's own
            # ``cdcSnapshotSettings`` (see DataFlow._create_flow_group), so we must
            # NOT synthesize a flow here — doing so would fabricate a second,
            # differently-named flow that the legacy path never had. The staging
            # table (with its settings) is already registered by ``_flow_group``.
            if target is not spec_target:
                return counter

            # The terminal (spec) target still needs a flow entry to drive the
            # runtime's snapshot flow creation. The flow name is cosmetic (SDP
            # ignores it for snapshots), but keep it stable / descriptive.
            if snap.get("snapshot_type") == "historical":
                flow_key = f"{self.FLOW_PREFIX}historical_snapshot_for_{target_ref}"
            else:
                flow_key = f"{self.FLOW_PREFIX}{name}_{counter}"
            group["flows"][flow_key] = {
                "flowType": FlowType.MERGE, "flowDetails": {"targetTable": target_ref}, "enabled": enabled}
            counter += 1
            return counter

        merge = bool(cfg.get("cdc_settings") or (has_cdc and target is spec_target))
        for flow_name, view in inputs:
            node = self.lookup.get(view, {})
            sql_source = node.get("node_type", "").lower() == self.SOURCE and node.get("source_type") == "sql"
            ftype = FlowType.MERGE if merge else (FlowType.APPEND_SQL if sql_source else FlowType.APPEND_VIEW)
            # An unnamed source derives the same flow name the legacy
            # standard/materialized_view transformers produced: ``f_<view>``
            # (e.g. ``v_customer`` -> ``f_v_customer``). That name is what the
            # runtime passes to SDP (``dp.append_flow(name=...)`` /
            # ``create_auto_cdc_flow(flow_name=...)``) and SDP keys a streaming
            # flow's checkpoint by it, so deriving it — rather than requiring it
            # to be spelled out — keeps lineage stable without the spec having to
            # restate a name the author never wrote. Only fall back to a
            # counter-suffixed name if that would collide.
            key = flow_name or f"{self.FLOW_PREFIX}{view}"
            if not flow_name and key in group["flows"]:
                key = f"{self.FLOW_PREFIX}{view}_{counter}"
            counter += 1

            if ftype == FlowType.APPEND_SQL:
                flow = {"flowType": ftype, "flowDetails": {"targetTable": target_ref}, "enabled": enabled}
                flow["flowDetails"].update(_first(node.get("config", {}), "sql_statement", "sql_path"))
            else:
                source_view, views = self._views_for(view)
                if not source_view:
                    self.logger.warning(f"Could not determine source view for target '{name}' input '{view}'")
                    continue
                flow = {"flowType": ftype, "flowDetails": {"sourceView": source_view, "targetTable": target_ref},
                        "enabled": enabled}
                fresh = {k: v for k, v in views.items() if k not in registered}
                if fresh:
                    flow["views"] = fresh
                registered.update(views)

            if cfg.get("once"):
                flow["flowDetails"]["once"] = True
            group["flows"][key] = flow
        return counter

    # -- materialized views --

    def _mv_spec(
            self, spec_data: Dict, target: Dict, sources: List[Dict], registered: Dict[str, Optional[str]]) -> Dict:
        cfg = target.get("config", {})
        mv = cfg.get("table")
        target_ref = utility.qualify_table_name(mv, cfg.get("database"))
        # All table settings (including MV-only `private`) live top-level on the config.
        details = {"table": mv, "type": TableType.MATERIALIZED_VIEW, **_camel(cfg, _HANDLED)}

        spec = self._base(spec_data)
        spec.pop("dataFlowVersion", None)  # MV specs do not carry a version
        spec["targetFormat"] = TargetType.DELTA
        spec["targetDetails"] = details
        spec["localPath"] = spec_data.get("localPath")
        self._settings(spec, cfg, dq_default=True)

        group = {"flowGroupId": self.FLOW_GROUP_ID, "flows": {}}
        inputs = self._inputs(target)
        if inputs:
            self.internal = self._internal_sources(sources, [target])
            flow_name, view = inputs[0]
            source_view, views = self._views_for(view)
            if source_view:
                details["sourceView"] = source_view
                flow = {"flowType": FlowType.MATERIALIZED_VIEW, "flowDetails": {"targetTable": target_ref}}
                # SDP views are pipeline-wide: a view an earlier MV target already
                # defined is read from there, not redefined ("Cannot redefine").
                # Quarantine rules shape only a flow's own sourceView, and only in
                # flag mode, so warn when a shared view's owner and this MV differ.
                fresh = {k: v for k, v in views.items() if k not in registered}
                mode = spec.get("quarantineMode")
                mode = mode if mode not in (QuarantineMode.OFF, QuarantineMode.TABLE) else None
                if source_view in views and source_view not in fresh and registered[source_view] != mode:
                    self.logger.warning(
                        "Materialized view '%s' shares view '%s' with another materialized view target; "
                        "the view is built once with the first target's quarantine settings", mv, source_view)
                if fresh:
                    for v in fresh.values():
                        v["mode"] = Mode.BATCH  # MVs use batch reads (spark.sql)
                    flow["views"] = fresh
                registered.update({k: mode if k == source_view else None for k in fresh})
                # Unnamed: derive `f_<view>` — the same name the legacy
                # materialized_view transformer used (f_{sourceViewName}).
                group["flows"][flow_name or f"{self.FLOW_PREFIX}{view}"] = flow
        spec["flowGroups"] = [group]
        return spec

    # -- views / internal sources --

    def _internal_sources(self, sources: List[Dict], targets: List[Dict]) -> Dict[str, str]:
        """Delta sources that read a table produced by a sibling target here.

        These are tagged to be read via ``live.<table>``, a legacy DLT
        carry-over. Modern SDP resolves an unqualified name against the
        pipeline's catalog/schema and auto-detects the dependency, so ``live.``
        is no longer required; it is kept only because it is harmless, and
        dropping it is a separate change.

        Only tag a source with no ``database`` — an omitted database means "the
        table this pipeline produces". An explicit ``database`` is authoritative
        (e.g. a silver flow reading ``{bronze_schema}.part`` while this pipeline
        also produces ``part``) and must never be rewritten to ``live.``.
        """
        produced = {t["config"]["table"] for t in targets if t.get("config", {}).get("table")}
        internal = {}
        for s in sources:
            if s.get("source_type", "delta") != "delta":
                continue
            cfg = s.get("config", {})
            if cfg.get("database"):  # explicit database is authoritative — never rewrite
                continue
            table = cfg.get("table", "")
            if table in produced:
                internal[s.get("name")] = table
        return internal

    def _view_name(self, name: str) -> str:
        return name if name.startswith(self.VIEW_PREFIX) else f"{self.VIEW_PREFIX}{name}"

    # Config keys on an internal delta source that require a real view: either
    # they reshape the stream (python_transform, select_exp, …) or they change
    # how the table is read (cdf_enabled) — a bare table read cannot express
    # them, so they need a `live.`-reading view built via `_source_view`.
    _INTERNAL_VIEW_KEYS = ("python_transform", "select_exp", "cdf_change_type_override",
                           "reader_options", "where_clause", "cdf_enabled")

    def _views_for(self, view: str) -> Tuple[Optional[str], Dict]:
        """Resolve an input to (source_view_name, views). A transformation also pulls
        in every source node so SDP can resolve its references."""
        if view in self.internal:  # source reading a table produced by a sibling target
            node = self.lookup.get(view, {})
            cfg = node.get("config", {})
            # A plain internal read can reference the produced table directly. But
            # if the source reshapes the stream (python_transform, select_exp, …),
            # it needs a real view reading that table from `live`, or the transform
            # would be silently dropped.
            if not any(cfg.get(k) for k in self._INTERNAL_VIEW_KEYS):
                return self.internal[view], {}
            name = node.get("output_view_name") or self._view_name(view)
            live_node = {**node, "config": {**cfg, "database": "live", "table": self.internal[view]}}
            return name, {name: self._source_view(live_node)}
        node = self.lookup.get(view)
        if not node:
            return self._view_name(view), {}

        name = node.get("output_view_name") or self._view_name(view)
        ntype = node.get("node_type", "").lower()
        views = {}
        if ntype == self.SOURCE:
            views[name] = self._source_view(node)
        elif ntype == self.TRANSFORMATION:
            views[name] = self._transform_view(node)
            for n2, node2 in self.lookup.items():  # register sources so SDP can resolve refs
                if node2.get("node_type", "").lower() != self.SOURCE:
                    continue
                # `as_view: false` sources are not materialized as views — they
                # feed another target by reading a table directly (e.g. an
                # ST->ST CDF chain). Registering them here would add a spurious
                # view and alter lineage, so skip them.
                if node2.get("config", {}).get("as_view") is False:
                    continue
                vn = node2.get("output_view_name") or self._view_name(n2)
                if vn in views:
                    continue
                if n2 in self.internal:  # internal sources need database "live"
                    node2 = {**node2, "config": {**node2.get("config", {}), "database": "live"}}
                views[vn] = self._source_view(node2)
        return name, views

    def _add_standalone_transformations(self, specs: List[Dict]) -> None:
        """Define every enabled transformation no flow defines as a standalone view.

        SQL names its upstream views textually and SDP builds the DAG from those
        references, so a transformation that only feeds another transformation
        (never read by a target) still needs a view. A transformation a target
        reads stays on that target's flow, which applies the target's quarantine
        rules and config flags to it. Standalone views go on the first spec's
        flow group only: SDP views are pipeline-wide, so defining them in every
        spec would redefine them.
        """
        defined = {v for s in specs for g in s.get("flowGroups", [])
                   for f in g.get("flows", {}).values() for v in f.get("views") or {}}
        standalone = {}
        for n, node in self.lookup.items():
            if node.get("node_type", "").lower() != self.TRANSFORMATION or node.get("enabled", True) is False:
                continue
            name = node.get("output_view_name") or self._view_name(n)
            if name not in defined:
                standalone[name] = self._transform_view(node)
        if standalone:
            specs[0]["flowGroups"][0]["views"] = standalone

    def _source_view(self, node: Dict) -> Dict:
        st = node.get("source_type", "delta")
        cfg = node.get("config", {})
        # `as_view` is a transformer directive (materialize as a view or read
        # inline), not a runtime source-read option, so it never reaches details.
        details = _camel(cfg, drop={"mode", "python_transform", "as_view"})
        if st == "delta":
            details.setdefault("cdfEnabled", False)
        if st == "delta_join":
            # delta_join carries nested `sources`/`joins` arrays whose per-item
            # keys (join_mode, cdf_enabled, join_type, ...) are snake_case in
            # nodespec but consumed by camelCase dataclasses (DeltaTable /
            # DeltaJoin) at runtime; deep-convert them like other nested blobs.
            for key in ("sources", "joins"):
                if key in details:
                    details[key] = _deep_camel(details[key])
        if cfg.get("python_transform"):
            details["pythonTransform"] = self._py_transform(cfg["python_transform"])
        return {"mode": cfg.get("mode", Mode.STREAM), "sourceType": st, "sourceDetails": details}

    def _transform_view(self, node: Dict) -> Dict:
        cfg = node.get("config", {})
        if node.get("transformation_type", "sql") != "python":
            return {"mode": Mode.BATCH, "sourceType": "sql",
                    "sourceDetails": _first(cfg, "sql_path", "sql_statement")}
        # python transform: its own view reading the inferred upstream via apply_transform(df).
        view, mode = self._python_upstream(node)
        pt: Dict[str, Any] = {}
        if cfg.get("function_path"):
            pt["functionPath"] = cfg["function_path"]
        elif cfg.get("python_module"):
            pt["module"] = cfg["python_module"]
        if cfg.get("tokens"):
            pt["tokens"] = cfg["tokens"]
        return {"mode": mode, "sourceType": "delta",
                "sourceDetails": {"database": "live", "table": view, "pythonTransform": pt}}

    @staticmethod
    def _py_transform(pt: Dict) -> Dict:
        out: Dict[str, Any] = {}
        if pt.get("function_path") or pt.get("functionPath"):
            out["functionPath"] = pt.get("function_path") or pt.get("functionPath")
        if pt.get("python_module") or pt.get("module"):
            out["module"] = pt.get("python_module") or pt.get("module")
        if pt.get("tokens"):
            out["tokens"] = pt["tokens"]
        return out

    def _node_for_ref(self, ref: str) -> Optional[Dict]:
        """Resolve a node reference by node name, or by the view name it emits."""
        if ref in self.lookup:
            return self.lookup[ref]
        return next((n for n in self.lookup.values()
                     if (n.get("output_view_name") or self._view_name(n.get("name", ""))) == ref), None)

    def _python_upstream(self, node: Dict) -> Tuple[str, str]:
        """The upstream view a python transform reads, and its read mode.

        A python transform has no textual reference, so ``config.source`` names
        its upstream node. Without it, fall back to the first source node.
        """
        ref = node.get("config", {}).get("source")
        if ref:
            up = self._node_for_ref(ref)
            view = up.get("output_view_name") or self._view_name(up.get("name"))
            up_type = up.get("node_type", "").lower()
            if up_type == self.SOURCE:
                if up.get("name") in getattr(self, "internal", {}) and not any(
                        up.get("config", {}).get(k) for k in self._INTERNAL_VIEW_KEYS):
                    view = self.internal[up.get("name")]  # plain read of a sibling target's table
                return view, up.get("config", {}).get("mode", Mode.STREAM)
            if up.get("transformation_type", "sql") == "python":
                return view, self._python_upstream(up)[1]  # cycles rejected in _validate_python_sources
            # A SQL view's streaming-ness can't be inferred; the node's own mode decides.
            return view, node.get("config", {}).get("mode", Mode.STREAM)

        sources = [n for n in self.lookup.values() if n.get("node_type", "").lower() == self.SOURCE]
        if not sources:
            self.logger.warning("Python transformation '%s' has no upstream source node to read from.",
                                node.get("name"))
            return self._view_name(node.get("name")), Mode.STREAM
        if len(sources) > 1:
            self.logger.warning("Python transformation '%s' has multiple upstream sources %s; reading from '%s'. "
                                "Set config.source to choose its input.",
                                node.get("name"), [s.get("name") for s in sources], sources[0].get("name"))
        others = [n.get("name") for n in self.lookup.values()
                  if n.get("node_type", "").lower() == self.TRANSFORMATION and n is not node]
        if others:
            self.logger.warning("Python transformation '%s' has no config.source, so it reads source '%s' directly. "
                                "To run it after one of the transformations %s, set config.source.",
                                node.get("name"), sources[0].get("name"), others)
        up = sources[0]
        return up.get("output_view_name") or self._view_name(up.get("name")), up.get("config", {}).get("mode", Mode.STREAM)
