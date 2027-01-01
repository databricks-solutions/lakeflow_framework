"""Run the nodespec transformer over every nodespec sample spec and dump the output as JSON.

usage: python snap.py <framework_src_dir> <samples_dir> <out.json>

Relies on the private ``NodespecSpecTransformer._process_spec``. If its signature
differs between base and change, every spec shows as changed; compare by hand then.
"""
import glob
import json
import logging
import re
import sys


def main():
    src, samples, out_path = sys.argv[1:4]
    sys.path.insert(0, src)
    from lakeflow_framework.dataflow_spec_builder.transformer.nodespec import NodespecSpecTransformer

    out = {}
    for path in sorted(glob.glob(f"{samples}/**/*.json", recursive=True)):
        try:
            spec = json.load(open(path))
        except ValueError:
            continue
        if not isinstance(spec, dict):
            continue
        spec = {
            re.sub(r"_([a-z])", lambda m: m.group(1).upper(), k) if k.startswith("data_flow") else k: v
            for k, v in spec.items()
        }
        if spec.get("dataFlowType") != "nodespec" or "nodes" not in spec:
            continue
        transformer = NodespecSpecTransformer.__new__(NodespecSpecTransformer)
        transformer.logger = logging.getLogger("snap")
        transformer.logger.disabled = True
        key = path.split("samples/", 1)[1]
        try:
            out[key] = transformer._process_spec(spec)
        except Exception as e:  # a spec that fails is recorded, not fatal
            out[key] = f"ERROR {type(e).__name__}: {e}"
    json.dump(out, open(out_path, "w"), indent=1, sort_keys=True, default=str)
    print(len(out), "nodespec specs;", sum(1 for v in out.values() if isinstance(v, str)), "errors")


if __name__ == "__main__":
    main()
