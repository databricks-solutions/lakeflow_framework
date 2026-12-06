---
name: oss-issue
description: >-
  Assesses a Lakeflow Framework GitHub issue or feature request against the
  repository principles, checks for duplicates and shared root causes, and
  drafts a new issue from the repository templates. Use when the user asks to
  triage, assess, or accept an issue, or describes a new bug or feature to
  file. Stops at issue acceptance (Gate 1).
---

# OSS issue

Assess an issue. Do not change code, branches, or GitHub state.

## Inputs

- An issue number or URL, `gh issue view <N> --repo databricks-solutions/lakeflow_framework --json title,body,labels,author,comments`
- Or a plain description of a bug or feature, to draft as a new issue

## Steps

1. Read the issue, including comments and linked pull requests.
2. Map the symptom or request to the code. Use `Grep` and `Read` to find the relevant framework path, and look at the existing tests. Where it is safe, reproduce the symptom read-only, for example by running an existing unit test or a read-only script. Do not edit files to do this.
3. Check the principles in [AGENTS.md](../../../AGENTS.md):
   - Keep it simple: is the change the minimum needed?
   - Wrap, do not replicate: does the request belong in framework metadata, and does it avoid re-implementing a Databricks feature?
   - Does it avoid duplicating DABs resources such as pipelines, connectors, or jobs?
4. Check for duplicates and shared causes: `gh issue list --repo databricks-solutions/lakeflow_framework --search "<keywords>" --state all`. Note issues that share a root cause, because they should share one fix. Also check for work already in flight: `gh pr list --repo databricks-solutions/lakeflow_framework --search "<issue number or keywords>" --state open` and `git branch -a --list '*<keyword>*'`, which covers both local and remote branches. Local-only branches often hold unpushed fixes. An open pull request for the same fix means the verdict is "needs information", not a second implementation.
5. Check disclosure: if the request refers to unreleased or private-preview behaviour, flag it. Do not put those details in a public issue.
6. Decide: accept, needs information, or decline. A decline must name the principle it fails.

## Output

```markdown
## Assessment
- Verdict: accept | needs information | decline
- Root cause or scope: <one or two sentences>
- Principles: simple: pass/fail | wrap: pass/fail | DABs: pass/fail
- Related issues: #N (same cause) | none
- Disclosure: public-safe | needs approval (<reason>)

## Gate 1 (human)
Accept #N to continue to implementation? Reply "accept #N" to continue.
```

## Drafting a new issue

Use the matching template: [bug.yml](../../../.github/ISSUE_TEMPLATE/bug.yml) or [feature.yml](../../../.github/ISSUE_TEMPLATE/feature.yml). Fill every required field. Show the draft in chat. Create it with `gh issue create` only when the user asks to file it.

## Gate behaviour

- Stop at Gate 1 every time. Acceptance must be explicit.
- Do not comment on issues unless the user asks.
- If the user accepts several issues that share a root cause, recommend one branch and one pull request.
