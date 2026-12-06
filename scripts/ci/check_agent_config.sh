#!/usr/bin/env bash
# Verify that contributor agent wrappers stay thin and point at the shared procedure.
# The shared standards live in AGENTS.md and .agents/skills/; tool wrappers only delegate.
set -euo pipefail

cd "$(dirname "$0")/../.."

fail=0
err() {
  echo "::error::$*"
  fail=1
}

# 1. Shared standards, procedure, and PR template exist.
for f in AGENTS.md .agents/skills/pr-flow/SKILL.md .github/pull_request_template.md; do
  [ -f "$f" ] || err "missing $f"
done

# 2. Claude Code reads CLAUDE.md and ignores AGENTS.md, so CLAUDE.md must import it.
grep -qx '@AGENTS.md' CLAUDE.md || err "CLAUDE.md must contain the line '@AGENTS.md'"

# 3. Orchestrator wrappers delegate to pr-flow and stay thin.
for f in .cursor/agents/oss-factory.md .claude/agents/oss-factory.md; do
  if [ ! -f "$f" ]; then
    err "missing $f"
    continue
  fi
  grep -q 'pr-flow/SKILL.md' "$f" || err "$f must reference .agents/skills/pr-flow/SKILL.md"
  lines=$(wc -l < "$f")
  [ "$lines" -le 25 ] || err "$f has $lines lines; wrappers must stay thin (25 or fewer)"
done

# 4. Critic wrappers delegate to the oss-critic skill.
for f in .cursor/agents/oss-critic.md .claude/agents/oss-critic.md; do
  if [ ! -f "$f" ]; then
    err "missing $f"
    continue
  fi
  grep -q 'oss-critic/SKILL.md' "$f" || err "$f must reference .agents/skills/oss-critic/SKILL.md"
done

# 5. Tool skill directories resolve to the shared skills.
for link in .cursor/skills .claude/skills; do
  [ -f "$link/pr-flow/SKILL.md" ] || err "$link does not resolve to .agents/skills"
done

# 6. Each shared skill's frontmatter name matches its directory.
for dir in .agents/skills/*/; do
  name=$(basename "$dir")
  head -n 5 "$dir/SKILL.md" | grep -qx "name: $name" \
    || err "$dir/SKILL.md frontmatter name must be '$name'"
done

# 7. Personal settings never reach the repository. The real file lives outside the
#    repo, and the tracked example documents its shape.
[ -f .agents/agent.example.yml ] || err "missing .agents/agent.example.yml"
if [ -n "$(git ls-files -- .cursor/local)" ]; then
  err "tracked files under .cursor/local/ must not exist: $(git ls-files -- .cursor/local | tr '\n' ' ')"
fi
if [ -n "$(git ls-files | grep -E '(^|/)agent\.ya?ml$' || true)" ]; then
  err "tracked agent.yml files are personal settings and must not be committed"
fi
# Skills and docs must read the settings from AGENTS.md, not the retired local file.
if git grep -q -e 'cursor/local/factory' -- . ':!scripts/ci/check_agent_config.sh'; then
  err "a tracked file still refers to .cursor/local/factory; use the agent settings in AGENTS.md"
fi

if [ "$fail" -ne 0 ]; then
  exit 1
fi
echo "Agent config checks passed."
