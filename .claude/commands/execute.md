---
allowed-tools: Bash, Read, Edit, Write, TodoWrite, Grep, Glob, Task
description: Take a GitHub issue from its current stage to a pull request, with the user reviewing at the pull request
argument-hint: "[issue-number]"
---

# Execute GitHub issue #$0

Take issue #$0 from wherever it stands to an open pull request. The user reviews the result at the pull request, and is involved earlier only when the issue is not settled enough to build without them, or the work has to depart from the plan.

This command composes the stage commands rather than restating them. Where it says to follow another command's section, follow that section as written.

**No checkpoints.** Running this command approves its commits, pushes and pull request. The "Review Checkpoint" in `docs/dev/workflow/workflow-guidelines.md` does not apply.

## Workflow

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md`. Use TodoWrite to track the stages.

2. **Read the issue** per "Reading an Issue", noting which stage outputs exist.

3. **Assess readiness** per "Assessing Readiness", for requirements and design. This decides which earlier stages are needed:
   - A stage output exists: build on it.
   - A stage is missing but its gaps are minor or its decisions have one clear option: do it inline, recording assumptions and design decisions in the work breakdown.
   - A few material requirements questions: ask them together in one message, then continue.
   - Too much is unresolved: stop before creating a branch. List the open questions and decisions, grouped by the stage that would resolve them, and recommend running that stage (`/investigate` or `/design ui|arch`) before `/execute` again.

4. **Start the branch** per "Starting an Issue Branch" (this reuses an existing branch for the issue).

5. **Plan.** If a work breakdown comment exists, use it. Otherwise follow steps 5 and 6 of `.claude/commands/pickup.md` and post the result per "Posting Stage Output", beginning:

   ```markdown
   ## Work Breakdown (from /execute)

   > Approved automatically by `/execute`. The user reviews the result at the pull request.
   ```

6. **Implement.** For each phase in order, follow "Building a Phase" in `.claude/commands/implement.md`, including its rule for when a deviation requires stopping. Then commit the phase, staging and writing the message per `.claude/commands/commit.md`, and continue without pausing.

7. **Review.** Follow "Reviewing the Branch" in `.claude/commands/implement.md`. Commit the fixes and push the branch.

8. **Create the pull request** with `/pr`. Confirm it was created and check that its CI runs pass.

9. **Report**, with the pull request's URL:
   - What was built, phase by phase
   - Assumptions and design decisions made inline
   - Deviations from the plan
   - Review findings and how they were addressed
   - Confirmation that lint and tests pass, and what was not tested by hand

**Execution target:** GitHub issue #$0
