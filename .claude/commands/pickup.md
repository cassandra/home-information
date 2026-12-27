---
allowed-tools: Bash, Read, Write, TodoWrite, Grep, Glob
description: Pick up a GitHub issue — check readiness, prepare branch, and produce a proposed phased work breakdown for review
argument-hint: "[issue-number]"
---

# Pick up GitHub issue #$0

Prepare issue #$0 for supervised, incremental implementation: check the requirements are settled enough, set up the branch, and produce a **proposed phased work breakdown** for the user to review and refine before implementation begins.

This command does not write code. After the user approves the breakdown, `/implement $0` builds it one phase at a time, stopping after each for review.

## Workflow

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md`. Use TodoWrite to track the steps.

2. **Read the issue** per "Reading an Issue". Build on the requirements and design comments if present; do not re-derive them.

3. **Check readiness** per "Assessing Readiness", for both requirements and design. Read enough code to judge it. If the result is to stop, report the material gaps and the recommended command (`/investigate` or `/design ui|arch`), and stop without creating a branch. Ask about a few material gaps directly and continue once they are answered.

4. **Start the branch** per "Starting an Issue Branch".

5. **Investigate** (read-only):
   - Affected apps, modules and files
   - Existing patterns and utilities the work should follow
   - Code the change touches whose structure should be improved along the way, per "Implementation Principles" in `docs/dev/workflow/workflow-guidelines.md`
   - Dependencies between parts of the work

6. **Produce the work breakdown.** Split the work into phases that can each be reviewed on their own and respect dependencies (for example, a migration before code that uses the new field, or behavior-preserving restructuring before new behavior). Simple issues have one phase.

   Each phase specifies:
   - Title and intent
   - Files to modify or create
   - Tests to add or update
   - What the user can verify manually after the phase
   - Dependencies on earlier phases

   Include "Assumptions" and "Design decisions" sections for anything resolved inline during the readiness check.

7. **Post the breakdown** per "Posting Stage Output", beginning:

   ```markdown
   ## Work Breakdown (from /pickup)

   > **Proposed, pending user review.** Phases may be added, removed, merged, reordered or rewritten before implementation begins.
   ```

8. **Report and stop.** Summarize the branch, the findings and the posted breakdown. The next step is for the user to review and refine it, then run `/implement $0`. Do not begin implementation.

If the user asks for a phase directly ("start phase 1") instead of running `/implement`, read `.claude/commands/implement.md` and follow it.

**Issue to pick up:** #$0
