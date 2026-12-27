---
allowed-tools: Bash, Read, Edit, Write, TodoWrite, Grep, Glob, Task
description: Implement a picked-up issue's approved work breakdown one phase at a time, stopping after each for the user's review
argument-hint: "[issue-number]"
---

# Implement GitHub issue #$0

Implement the approved work breakdown for issue #$0 one phase at a time. Each phase stops, uncommitted, for the user to review. This is the supervised path after `/pickup`; for hands-off work, use `/execute $0`.

## Prerequisites

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md` and `docs/dev/workflow/workflow-guidelines.md`. Use TodoWrite with one item per phase.

2. **Check the branch.** The current branch must be this issue's branch (`<type>/$0-*`); stop if it is not. If there are uncommitted changes, stop and ask what they are, unless they are a phase from this conversation that is waiting at its checkpoint. Otherwise run `git pull`.

3. **Load the plan.** Read the issue per "Reading an Issue". The plan is the latest work breakdown comment, as refined by later comments. If the plan was refined in this conversation beyond what the issue shows, post the refined version as a new work breakdown comment first, so the issue records what was built. If there is no work breakdown, stop and recommend `/pickup $0`.

4. **Find the starting phase.** Compare the plan with the branch's commits (`git log staging..HEAD`) and start with the first phase not yet built.

## Workflow

1. **Build the next phase** per "Building a Phase" below.
2. **Stop at the checkpoint** per "Review Checkpoint" in `workflow-guidelines.md`. Include what the user can verify manually, and any deviations from the plan.
3. **Repeat** once the user approves, until no phases remain.
4. **Review the branch** per "Reviewing the Branch" below, once the last phase is approved. Stop at the checkpoint again if this produced any changes.
5. **Finish.** Summarize what was delivered and the deviations from the plan. Do not create the pull request; the user runs `/pr`.

## Building a Phase

1. **Implement** it, following existing patterns and "Implementation Principles" in `workflow-guidelines.md`. For work clearly in one domain, delegate to the matching specialist agent (`backend-dev`, `frontend-dev`, `integration-dev`, `domain-expert`) with the phase's scope and context. Implement mixed work directly.
2. **Test** it: add or update the tests the phase specifies.
3. **Check** it: `make lint` (no output), then `make test` (passes).

**Deviations.** If a phase turns out to need something different from the plan, proceed when the difference is in how the phase is built, and record it for the report. Stop and report when it would change behavior, scope, or the design.

## Reviewing the Branch

1. **Run review agents** in parallel, each scoped to its own expertise: `code-quality` and `test-engineer` always; `backend-dev`, `frontend-dev`, `integration-dev` or `domain-expert` according to what changed.
2. **Address every finding**, or record why one was declined.
3. **Re-run** `make lint` and `make test`.

**Issue to implement:** #$0
