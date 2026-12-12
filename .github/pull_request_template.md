## Summary

<!-- What changed and why. Keep it short. -->

Fixes #

## Type of change

- [ ] Bug fix (`fix/*`, PATCH bump in VERSION)
- [ ] Feature (`feature/*`, MINOR bump in VERSION)
- [ ] Chore, CI, tooling, or docs only (`chore/*`, no VERSION change)

## Test plan

<!-- Paste the verification evidence block, or list the commands and results. Write "not run" with a reason for any tier you did not run. -->

- [ ] Unit: `pytest tests/ -m "not integration and not spark" -q`
- [ ] Integration and sample validation (if `src/`, schemas, or samples changed)
- [ ] Docs spelling and HTML checks (if `docs/` changed)
- [ ] Sample end-to-end on Databricks (if runtime behaviour changed). State "not run" if you have no workspace; a maintainer will run it during review.

## Assumptions and decisions

<!-- Gaps resolved without asking, and any human decision on reversing prior behaviour or design. Delete the section if none. -->

## Deferred items

<!-- Nits or follow-ups intentionally left out of this PR. Delete the section if none. -->

## AI assistance disclosure

- [ ] AI assistance was used for this pull request. I reviewed every change and I am responsible for it. Assisted commits carry an `Assisted-by: <tool> (<model>)` trailer.
- [ ] No AI assistance was used.
