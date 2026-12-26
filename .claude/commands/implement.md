---
allowed-tools: Bash, Read, Edit, Write, TodoWrite, Grep, Glob, Task
description: Implement a picked-up issue's approved work breakdown without pausing between phases, stopping at PR-ready state
argument-hint: "[issue-number]"
---

# Implement GitHub issue #$0

Implement the approved work breakdown for issue #$0, working through every phase without pausing, and stop when the branch is ready for a pull request. This is the hands-off alternative to implementing phase by phase in conversation after `/pickup`.

## Prerequisites

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md` and `docs/dev/workflow/workflow-guidelines.md`. Use TodoWrite with one item per phase.

2. **Check the branch.** The current branch must be this issue's branch (`<type>/$0-*`) with a clean working tree. Run `git pull`. Stop if either check fails.

3. **Load the plan.** Read the issue per "Reading an Issue". The plan is the latest work breakdown comment, as refined by later comments. If the plan was refined in this conversation beyond what the issue shows, post the refined version as a new work breakdown comment first, so the issue records what was built. If there is no work breakdown, stop and recommend `/pickup $0` (or `/execute $0` for hands-off end to end).

## Phases

For each phase in order:

1. **Implement** it, following existing patterns and "Implementation Principles" in `workflow-guidelines.md`. For work clearly in one domain, delegate to the matching specialist agent (`backend-dev`, `frontend-dev`, `integration-dev`, `domain-expert`) with the phase's scope and context. Implement mixed work directly.
2. **Test** it: add or update the tests the phase specifies.
3. **Check** it: `make lint` (no output), then `make test` (passes).
4. **Commit** it, following the message standards in `.claude/commands/commit.md`.

**Deviations.** If a phase turns out to need something different from the plan, proceed when the difference is in how the phase is built, and record it for the final report. Stop and report when it would change behavior, scope, or the design.

## Review

1. **Run review agents** in parallel, each scoped to its own expertise: `code-quality` and `test-engineer` always; `backend-dev`, `frontend-dev`, `integration-dev` or `domain-expert` according to what changed.
2. **Address every finding**, or record why one was declined. Commit the fixes.
3. **Re-run** `make lint` and `make test`. Push the branch.

## Report

Summarize:
- What each phase delivered
- Deviations from the plan
- Review findings and how they were addressed
- Confirmation that lint and tests pass

Stop here. Do not create the pull request; the user reviews and runs `/pr`.

**Issue to implement:** #$0
