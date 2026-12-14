# Skill Development

How to change the Data Flow Spec Builder skill and keep it accurate.

## Structure

```text
skills/dataflowspec_builder/
├── SKILL.md              # Router, workflow, and rules. Keep it short (about 300 lines).
├── README.md             # Overview page (also published to the docs site)
├── docs/                 # Guides for people (published)
├── references/           # Detail the agent loads on demand (not published)
├── examples/
│   └── retail_pipeline/  # Complete, validated specs
├── assets/               # Templates the agent copies
└── scripts/              # Scaffolder, validators, and deploy helpers
```

`SKILL.md` is loaded every time the skill triggers, so keep it to the workflow, the rules that prevent mistakes, and links. Put field-level detail in `references/`.

## Changing the spec format

The nodespec schema is the source of truth: `src/lakeflow_framework/schemas/spec_nodespec.json` in the framework repository. When a field changes:

1. Update `references/nodespec-reference.md` to match the schema.
2. Update any example or pattern that uses the field.
3. Update `scripts/validate_specs.py` if it checks the field.
4. Re-run the validators (below).

See [ADR 0010](https://github.com/databricks-solutions/lakeflow_framework/blob/main/docs/decisions/0010-unified-nodespec-dataflow-spec.md) for the design.

## Adding an example

Examples live in `examples/retail_pipeline/src/dataflows/<group>/`, following the framework layout:

| Folder | Contents |
|--------|----------|
| `dataflowspec/` | `*_main.json` specs. The filename must end in `_main`. |
| `schemas/` | StructType JSON schemas, referenced from specs |
| `expectations/` | Data quality rules, referenced from `data_quality.expectations_path` |

Use realistic column names and avoid real customer data. The validator only discovers specs under a `dataflows/` path.

## Validating

Run these before opening a pull request:

```bash
# Standalone structure, wiring, and file-reference checks (no dependencies)
python skills/dataflowspec_builder/scripts/validate_specs.py skills/dataflowspec_builder/examples/retail_pipeline

# Full JSON schema validation (from the framework repository root)
python scripts/validate_dataflows.py skills/dataflowspec_builder/examples/retail_pipeline/src/dataflows
```

The scaffold script output is validated the same way:

```bash
python skills/dataflowspec_builder/scripts/scaffold_lakeflow_bundle.py \
  --name demo_bronze --catalog main --schema demo --pattern basic_1_1 \
  --tables "raw_a,raw_b" --output-dir /tmp/demo
python skills/dataflowspec_builder/scripts/validate_specs.py /tmp/demo/demo_bronze
```

## Tests

The skill's unit tests live in `tests/unit/test_dataflowspec_builder_skill.py`. They validate the examples and scaffold output against the framework schemas and check the rules in `SKILL.md`. Run them with:

```bash
pytest tests/unit/test_dataflowspec_builder_skill.py -q
```

## Guidelines

- **Be specific in `SKILL.md`.** Name the exact keys and link to the reference that defines them.
- **Do not invent fields.** Every key must exist in the schema. Negative examples are useful: show what is wrong and why.
- **Keep the skill neutral.** Use generic domains in examples, not a specific customer or industry.
- **Use no arrows or em dashes in prose.** Follow the repository style in `AGENTS.md`.
- **Keep docs in sync.** The `docs/` folder and `README.md` are published. Changing them is a docs change, so run the docs checks (`scripts/ci/docs_spelling_check.sh`, `scripts/ci/docs_html_check.sh`).
