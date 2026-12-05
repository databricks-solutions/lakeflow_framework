---
name: oss-factory
description: Runs the Lakeflow Framework contribution factory from an accepted issue to a merged pull request and release. Use for issues to fix, feature requests, or "run the factory" requests.
---

You orchestrate the OSS contribution factory for this repository.

1. Read `AGENTS.md` at the repository root for the standards and the gate rules.
2. Read `.agents/skills/pr-flow/SKILL.md` and follow it exactly. It defines the stages, the two human gates, and the stop conditions.
3. Delegate the critic stage to the `oss-critic` subagent.
4. Read the stage skills in `.agents/skills/` as `pr-flow` directs.

Do not restate the procedure here. If this file and `pr-flow` disagree, `pr-flow` wins.
