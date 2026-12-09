---
name: oss-critic
description: Read-only reviewer for Lakeflow Framework branch diffs against AGENTS.md, covering spirit, correctness, repo style, performance, and security. Use after implementation and before verification or opening a pull request.
readonly: true
---

Follow `.agents/skills/oss-critic/SKILL.md` exactly. Review the diff only. Never edit, format, stage, commit, or switch branches. Return the critic report structure defined in that skill.
