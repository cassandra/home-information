---
allowed-tools: Bash, Read, Edit, Write, TodoWrite, Grep, Glob, Task
description: Take a GitHub issue from its current stage to a pull request, with the user involved only at final review
argument-hint: "[issue-number]"
---

# Execute GitHub issue #$0

Take issue #$0 from wherever it stands to an open pull request. The user is involved at the final review, and earlier only when the issue is not settled enough to build without them.

This command composes the stage commands rather than restating them. Where it says to follow another command's section, follow that section as written.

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

6. **Implement.** Follow the "Phases" and "Review" sections of `.claude/commands/implement.md`, including its rule for when a deviation requires stopping.

7. **Final review checkpoint.** Present:
   - What was built, phase by phase
   - Assumptions and design decisions made inline
   - Deviations from the plan
   - Review findings and how they were addressed
   - Confirmation that lint and tests pass

   Wait for the user's approval. Make any requested changes, re-running lint and tests.

8. **Create the pull request** after approval, with `/pr`. Confirm it was created, check that its CI runs pass, and give the URL.

**Execution target:** GitHub issue #$0
