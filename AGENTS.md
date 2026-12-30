# Agent instructions for Lakeflow Framework

This file is the single source of truth for contributor standards and for how AI agents work in this repository. It is read by Codex and Cursor directly, and by Claude Code through `CLAUDE.md`. Procedures live in `.agents/skills/`. Tool-specific files (`.cursor/`, `.claude/`) are thin wrappers that point here.

Contributors and agents should follow these rules whether or not they use an AI tool.

## Guiding principles

Apply these when accepting an issue, designing a change, and reviewing a diff.

1. **Keep it simple.** Write the minimum code that solves the problem. No features, flags, or abstractions for hypothetical needs.
2. **Wrap product features, do not replicate them.** Expose Databricks and Lakeflow Spark Declarative Pipelines (SDP) capabilities through framework metadata (dataflow specs, templates, parameters). Link to official Databricks documentation instead of copying it.
3. **Do not duplicate Databricks Asset Bundles (DABs).** Pipelines, Lakeflow connectors, jobs, and other resources that DABs already manages are out of scope. Use a documented DABs workaround only where DABs has a real CLI or resource gap.

## Issue acceptance (Gate 1)

An issue is accepted when all of these hold:

- The problem is stated with a concrete symptom or use case, and the bug template fields or feature template fields are filled in.
- It passes the three principles above.
- It is not a duplicate of an open issue. If several issues share a root cause, group them under one fix. A bug found during the work joins the same pull request only when it is coupled to the change and a human approves it at the decision gate.
- Its prior history is recorded: whether the reported behaviour is a regression and which change introduced it, and the prior-fix constraints, meaning earlier fixes and design decisions on the affected code that the change must preserve.
- It is safe to make public. Do not include unreleased or private-preview feature details unless they are approved for disclosure.

## Code standards

- Format Python with `yapf` using `.style.yapf`. Format only the lines you add or change, because the existing code is not yapf-clean.
- Match the patterns of neighbouring code: module layout, naming, error handling, logging, config and schema conventions, and docstring style. Existing repo patterns win over generic best practice.
- Do not duplicate an existing helper or utility. Reuse it.
- Changes are backwards compatible and additive unless the issue explicitly requires a breaking change, which needs maintainer coordination.
- Prefer configuration in dataflow specs over custom Python transforms.
- Use `snake_case` in docs and samples. Accept camelCase aliases where the framework already supports them.
- Keep changes focused. Do not refactor unrelated code in the same PR. Remove dead code that your change makes unused.
- Samples use realistic staging data. Do not fudge gold-layer logic to make a sample pass.

## Performance standards

- Prefer native Spark functions over Python UDFs.
- Avoid driver-side `collect()` on data-sized results and avoid unnecessary shuffles or wide joins.
- Avoid repeated schema inference or repeated reads of the same source.
- Avoid per-row Python loops when building dataflows. Build them from metadata in bulk.
- Keep memory use bounded on hot paths.

## Pipeline state compatibility

Running pipelines keep state that SDP ties to streaming flow names, to the tables those flows read, and to target tables: streaming checkpoints, the pipeline graph, and table lineage. A framework upgrade must let an existing pipeline continue with a normal refresh. It must never require a full refresh.

For a dataflow spec the user has not changed, a framework change must not change:

- the name of a streaming flow (append, merge, apply changes, snapshot), including names the framework derives (for example `f_<view>` and `f_<view>_<n>`). SDP keys a streaming checkpoint by the [flow name](https://docs.databricks.com/aws/en/ldp/flow-examples), so a renamed flow starts with an empty checkpoint. An append target reads its whole source again and silently gets duplicate rows. An apply changes flow reprocesses its whole source. Materialized view flow names are not affected, because the framework creates a materialized view by its table name.
- the table an existing streaming flow reads, including by inserting a table (a staging table or another target) between an existing source and target. The checkpoint records which table it reads, so the next run fails with `DIFFERENT_DELTA_TABLE_READ_BY_STREAMING_SOURCE`.
- a target table name, its type (streaming table or materialized view), or the database it is qualified with
- an existing flow's flow type (append, merge, apply changes) or its CDC settings (keys, sequence column, SCD type)
- the stateful operations in an existing streaming flow's query, such as aggregations, `dropDuplicates`, watermarks, and stream-stream joins

These changes are safe with a normal refresh:

- adding, removing, or renaming a temporary view, including inserting a view (for example a transformation) between an existing source and target, as long as each streaming flow keeps its name and still reads the same tables. SDP inlines a view into the query of each flow that reads it, so a view holds no state. Rows already written stay as they are. New rows follow the changed query, and a column the query stops producing stays in the table, null for new rows. In a nodespec spec an unnamed flow is named after its input (`f_<input>`), so pointing a target at a new transformation renames the flow unless the flow name is pinned with `{ "view": ..., "flow": ... }`.
- adding or removing data quality on a target (expectations, flag quarantine, or table quarantine). Expectations apply to new rows only, and rows already written stay as they are. Table quarantine adds a new quarantine flow, which starts from the beginning of the source, so the quarantine table also receives historical failing rows that are already in the target. Removing table quarantine leaves the quarantine table in place, no longer updated.
- additive changes: new datasets and flows with new names, placed after the last existing target or on a new independent branch. A spec that failed before the change has no running state, so new names for it are safe.

A change that breaks state is a breaking change. It needs the reversal decision gate, maintainer coordination, and upgrade notes that name who must full refresh. Prove compatibility with the upgrade test (see the test ladder). Inspection alone is not proof.

## Security standards

- Never commit secrets, tokens, workspace hosts, profile names, or private endpoints. Runtime configuration belongs in gitignored local files or managed configuration.
- Validate spec-derived SQL and expressions. Do not build SQL or expressions from unvalidated input.
- Do not use `eval`, `exec`, `pickle` on untrusted data, or shell `subprocess` with interpolated input.
- Reject or normalise user-supplied paths that could escape their intended root.
- Pin and justify new dependencies, and check their license and provenance.
- Grant least privilege in bundle resources and workflow permissions. Do not widen `GITHUB_TOKEN` permissions for workflows that run on pull requests.
- Do not log PII or credentials. Do not put real customer data in samples.

## Test ladder

Run the tiers that match the change. CI runs most of them on every pull request.

| Tier | Command | When |
|------|---------|------|
| Unit | `pytest tests/ -m "not integration and not spark" -q` | Always |
| Integration | `pytest tests/ -m integration` | `src/`, schemas, or samples change |
| Sample validation | `python scripts/validate_dataflows.py samples/` (or the affected bundle) | Samples or dataflow specs change |
| Docs spelling | `bash scripts/ci/docs_spelling_check.sh` | `docs/` changes |
| Docs HTML | `bash scripts/ci/docs_html_check.sh 19` | `docs/` changes |
| Sample end-to-end | Deploy the framework bundle, then `feature_samples` + Day 1 `pattern_samples` (`--runs 1`), or `--runs 4` on risky changes | Runtime behaviour in `src/lakeflow_framework/` changes |
| Upgrade (no full refresh) | `framework-non-breaking-upgrade-verify`: run the relevant pipelines on the base framework, upgrade the framework in place, then run a normal refresh | Runtime behaviour in `src/lakeflow_framework/` changes |

A sample end-to-end run needs a Databricks workspace. Standard runs execute `feature_samples` and Day 1 of `pattern_samples` (`./samples/deploy_and_test.sh ... --runs 1`). Risky changes (CDC/SCD, snapshot CDC, stateful or multi-source streaming, merge/apply-changes, schema evolution, core orchestrator or spec engine, or when flagged by the human) run all four incremental pattern runs (`--runs 4`). Contributors without a workspace state "sample end-to-end: not run" in the pull request, and a maintainer runs it during review. Always redeploy the framework bundle before running samples, because sample jobs load framework code from the deployed workspace path, not from the local checkout.

The upgrade test proves [pipeline state compatibility](#pipeline-state-compatibility). It deploys the base framework (`origin/main`) to an isolated path, runs the pipelines relevant to the change, deploys the changed framework to the same path, and runs a normal refresh (`full_refresh: false`). It passes when every pipeline completes without a full refresh, every flow and dataset from the base run is still defined, no table loses rows, and the checked append stream resumes from its checkpoint. Contributors without a workspace state "upgrade test: not run" in the pull request.

## Docs and communication style

- No em dashes and no `->` arrows in prose.
- Do not include unnecessary PR or issue numbers in prose. Use `fixes #N` in pull request bodies to close issues.
- Release notes use these sections: `Summary`, `What's new or fixed`, `Upgrade notes`, and `Contributors` (at the bottom, listing the contributor, reviewer, and an AI assistance notice when AI was used). Upgrade notes say who is affected and who is not.
- Reporter replies thank the author, state the root cause and the fix version, give retest steps, and say to reopen if anything still fails. They do not contain internal process details.
- Documentation changes are reviewed like code. Keep them short and accurate.

## Branches, versioning, and commits

- Branch from a fresh `origin/main`. Name branches `feature/<slug>` for new features, `fix/<slug>` for bug fixes, and `chore/<slug>` for CI, tooling, and housekeeping that nothing outside the repository consumes. A change to something consumed outside the repository (the framework package, the composite actions, or the scripts they run) is release-bound, so use `feature/` or `fix/` and bump `VERSION`.
- Every release-bound pull request bumps `VERSION` manually using semver: `feature/*` bumps MINOR and resets FIX, `fix/*` bumps FIX. CI checks the value with `scripts/ci/check_version_bump.sh`, and `oss-release` (or a maintainer) tags `main` after the merge. See [dev-git](docs/source/contributors/dev-git.rst).
- Use conventional commit messages, for example `fix(nodespec): qualify MV flow targetTable`.
- When an AI tool wrote or substantially edited a commit, add the trailer `Assisted-by: <tool> (<model>)`.
- Squash merge to `main`. Never push directly to `main`. Never rewrite history on a branch that is already pushed unless the author asks.

## Agent gates and modes

Agents work in a gated pipeline. Procedures are in [`.agents/skills/oss-sdlc/SKILL.md`](.agents/skills/oss-sdlc/SKILL.md).

- **Gate 1 (human): issue acceptance.** The agent stops after assessing an issue and waits for an explicit acceptance.
- **Settings prerequisite (not a gate).** Immediately after Gate 1, before any branch or change, the agent reads and validates the local settings and asks for any that are missing. See [Local settings](#local-settings).
- **Decision gate (human, only when triggered).** The agent stops and asks a human to decide in two cases.
  - **Coupled bug.** Implementation or the critic finds a bug coupled to the change: a prerequisite for a correct fix, or the same lines changed for a different cause. The human chooses to include it in the same pull request, which counts as Gate 1 acceptance of that issue, or to draft it as a separate issue. Unrelated findings are always drafted as separate issues.
  - **Reversal of prior behaviour or design.** The change would flip a default or change what a config means, remove or loosen an existing test assertion, contradict the docs or a merged change's stated intent, or break backwards compatibility, including any change that would force running pipelines to full refresh. The agent presents the options, what each one undoes, and a recommendation, and the human picks. A change that only adds behaviour does not trigger the gate.
- **Clarifying questions (real gaps only).** The agent asks a question only when the answer changes the user-visible contract, cannot be derived from the code, docs, history, or a sensible default, and is expensive to reverse if guessed wrong. Questions are batched into the Gate 1 interaction. Every other gap is resolved by the agent, listed under Assumptions in the pull request body, and challenged by the critic. Feature issues are expected to arrive already shaped, so the agent does not run discovery on them.
- **Pull request feedback (revise).** After the pull request is open, the agent acts on review comments, failed checks, or a direct instruction with additive commits on the same branch. It drafts replies to review threads for the human to post, and never posts or resolves threads itself.
- **Gate 2 (human): pull request approval and merge.** The agent stops after the CI loop. A maintainer approves on GitHub. The issue acceptor squash merges, and that merge is their sign-off. The agent never merges.
- All other stages run automatically: implementation, the critic review, the test gate, the version bump, and post-merge tagging, release, and docs verification.
- **`supervised` mode.** If the request says `supervised`, the agent also stops for confirmation before branching, before the version bump, before release publication, and before posting any reporter comment.
- **Credit.** The issue acceptor is the contributor for an accepted issue. The pull request is opened from the acceptor's account. The maintainer who approves is listed as reviewer. Release notes credit both.
- **Assignment and linking.** The acceptor is assigned to each accepted issue when work starts, and to the pull request when it is opened. The pull request body links every accepted issue with `fixes #N`. An issue already assigned to someone else counts as work in flight.
- **Never automatic, in any mode:** merging pull requests, opening new GitHub issues without human qualification and explicit instruction, posting comments on public issues or pull requests without explicit instruction, destructive workspace actions (`destroy`, dropping schemas outside the run's own sample schemas), and pushing to `main`.

## Local settings

Personal values (the GitHub account that pushes and files, and the Databricks workspace used for sample runs) live outside the repository in `~/.config/lakeflow-framework/agent.yml`. Set `LAKEFLOW_AGENT_CONFIG` to use another path. The shape is in [agent.example.yml](.agents/agent.example.yml).

- **Never** write these values into a tracked file, commit message, pull request, issue, or comment.
- **Prerequisite, not on demand.** The settings are collected and validated once, immediately after Gate 1 and before any branch or change (the settings prerequisite in `oss-sdlc`). Do not wait until a later stage needs a value. If the file or any key is missing or a placeholder, ask for every missing key, in both groups, in one question. Validate each answer, then write it to the file. Never guess a value, and never write a placeholder. Later stages read the file and do not ask again, unless a value has since become invalid.
- **Permissions.** Create the directory with mode `700` and the file with mode `600`.
- **Account check.** The prerequisite checks that `gh api user --jq .login` equals `github_account`. Check it again before any push, pull request, issue, or release, in case the account changed. On a mismatch, stop and ask.
- **Profile choice.** For `databricks_profile`, run the helper described in `lakeflow-sample-verify` and let the contributor pick from the listed names and URLs. Do not ask them to type a name, and never read the Databricks config file directly.
- **Fixed sample environment.** `logical_env` is a fixed suffix for this contributor. Never generate one. Only one run at a time may use it.
- **Groups.** `github_account` is needed by the pr, release, and issue stages. The `databricks_profile`, `catalog`, `schema_namespace`, `compute`, and `logical_env` keys form the sample group, needed only by sample end-to-end. Both groups are asked for at the prerequisite. The contributor may skip the sample group, and then the run records "sample end-to-end: not run (declined)".

## AI assistance disclosure

Every pull request states whether AI assistance was used, using the checkbox in the pull request template. Assisted commits carry the `Assisted-by` trailer. Disclosure does not lower the review bar. The human author is responsible for every change they submit.
