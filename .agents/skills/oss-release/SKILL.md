---
name: oss-release
description: >-
  Tags and publishes a Lakeflow Framework release after a pull request merges
  to main, verifies the main-docs.yml docs deployment, and drafts reporter
  comments in chat. Use after a pull request is merged, or when the user asks to
  tag, publish, or write release notes for a merged change. Requires maintainer
  GitHub access. Never posts comments automatically.
---

# OSS release

Runs after Gate 2. Tags the merged change, publishes the release, verifies the docs build, and drafts reporter comments.

## Preconditions

- The pull request is merged. Confirm with `gh pr view <N> --json state,mergedAt,mergeCommit,headRefName`.
- The `gh` account matches `github_account` in the agent settings (see [AGENTS.md](../../../AGENTS.md#local-settings)). Ask for it if it is missing. Then confirm write access with `gh repo view databricks-solutions/lakeflow_framework --json viewerPermission`. If the account is not a maintainer, stop and report.

## Steps

1. Update the local `main`: `git fetch origin main && git switch main && git merge --ff-only origin/main`. Do not reset or rewrite branches.
2. Confirm `VERSION` on `main` matches the merged pull request. If the change was release-bound and `VERSION` is not the new value, stop and report.
3. Confirm the tag exists: `git ls-remote --tags origin vX.Y.Z`. The `tag-release.yml` workflow creates it when a merge changes `VERSION`, so do not tag by hand. There is no tag for `chore/*` changes that do not ship. If the tag is missing after a few minutes, check the `tag-release.yml` run and report it.
4. Verify the docs build. The tag workflow starts `main-docs.yml` for the tag. Poll `gh run list --workflow main-docs.yml --limit 3 --json databaseId,headBranch,event,status,conclusion` until the run for the tag completes. It takes about 5 minutes. If it fails, stop and report the run URL.
5. Publish the GitHub release: `gh release create vX.Y.Z --verify-tag --notes-file <file>`. Follow the repository style, using the previous release as a reference: `gh release view <previous> --json body`.

   Release notes use these sections:
   - `Summary`: what changed and who is affected.
   - `Credits`: the contributor (the issue acceptor who opened the pull request) and the reviewer (the maintainer who approved it).
   - `What's new or fixed`: grouped by area, with issue references.
   - `Upgrade notes`: **Unaffected users:** no action. **Affected users:** what to change or retest.

6. Draft reporter comments in chat only. Follow the templates below. Do not post them.

## Reporter comment templates

Single issue:

```text
Thanks for the report @<author>. This is fixed in #<PR> and will be available in vX.Y.Z.

Root cause: <one or two sentences>.

Please retest on vX.Y.Z and reopen if anything still fails.
```

Related issues with one root cause:

```text
Thanks for the reports @<author>. #<A> and #<B> have the same root cause, and both are fixed in #<PR>, available in vX.Y.Z.

Root cause: <shared cause and why the symptoms looked different>.

Please retest on vX.Y.Z with <concrete scenario> and reopen if anything still fails.
```

Keep comments short. Do not include internal process details.

## Gate behaviour

- Publishing the release is automatic after a successful merge and docs verification.
- Posting a reporter comment is never automatic. Post only when the user explicitly asks, and name the issue.
- In `supervised` mode, confirm with the user before publishing the release and before posting any comment.

## Output

```markdown
## Release result
- Tag: vX.Y.Z at <sha> (created by tag-release.yml)
- Docs (main-docs.yml): success | failure (<run URL>)
- GitHub release: <url>
- Reporter drafts: below (not posted)
```
