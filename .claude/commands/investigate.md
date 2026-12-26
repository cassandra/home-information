---
allowed-tools: Bash, Read, Write, TodoWrite, Grep, Glob, Task
description: Refine an issue's requirements, informed by the code, and decide what it needs next
argument-hint: "[issue-number]"
---

# Investigate GitHub issue #$0

Refine what issue #$0 should deliver. Reading the code informs the requirements (what exists today, what it constrains, where the issue is ambiguous against current behavior), but the output is requirements, not an implementation plan.

This is interactive: expect to ask questions and iterate with the user before posting. It does not create a branch, write code, or plan phases.

## Workflow

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md`. Use TodoWrite to track the steps.

2. **Read the issue** per "Reading an Issue", including any earlier stage outputs.

3. **Understand current behavior.** Read the code the issue touches far enough to know what exists, what constraints it imposes, and where the issue's wording is ambiguous or conflicts with it. Use agents only when the area is unfamiliar or spans several apps. Do not design the solution.

4. **Identify gaps.** Unstated behavior, edge cases, missing acceptance criteria, conflicts with existing behavior, unclear scope boundaries. Classify each as minor or material per "Assessing Readiness".

5. **Resolve with the user.** Ask the material questions together, proposing an answer where the code suggests one. Iterate until each is resolved or explicitly deferred. State assumptions for minor gaps.

6. **Decide scope.** Recommend splitting when parts deliver value independently, so that each would be worth having even if the others never happen. Give `/createissue` commands for the split; do not create issues without approval.

7. **Decide the next step**, using the design criteria in "Assessing Readiness":
   - `/design ui`: a UI surface whose layout or interaction is unsettled
   - `/design arch`: data model or module-structure decisions with real alternatives
   - `/pickup` (or `/execute`): the shape of the change follows from existing patterns. A brief note of the likely affected areas is useful here; it is not the plan.

8. **Post the requirements** after the user agrees with the draft, per "Posting Stage Output":

   ```markdown
   ## Requirements (from /investigate)

   ### Summary
   ### Current Behavior
   ### Requirements
   ### Acceptance Criteria
   ### Out of Scope
   ### Decisions
   (each resolved question with its answer)
   ### Assumptions
   ### Deferred Questions
   ### Split Recommendation
   (omit if none)
   ### Next Step
   (`/design ui`, `/design arch`, or `/pickup`, with the reason)
   ```

**Investigation target:** GitHub issue #$0
