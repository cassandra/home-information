---
allowed-tools: Bash, Read, Write, TodoWrite
description: Create pull request following our workflow and template requirements
argument-hint: "[title]"
---

Create pull request with title "$0" following our workflow from `docs/dev/workflow/workflow-guidelines.md`:

## Pull Request Creation Process

Execute the complete PR creation workflow:

1. **Use TodoWrite to plan PR creation steps** - Track all required checks

2. **MANDATORY pre-PR requirements** - Both must pass before PR creation:
   ```bash
   # Run full test suite (must pass)
   make test

   # Run code quality check (must pass with no output)
   make lint
   ```
   **CRITICAL**: Do not create PR if either check fails. Fix all issues first.

3. **Gather PR information** - Collect required details:
   - Current branch name and recent commits
   - **Detect correct base branch** using `git remote show origin` to find HEAD branch
   - Related GitHub issue number(s)
   - Summary of changes made
   - Testing performed
   - Documentation updates needed

4. **Write the PR body from the repo's template** - Read `.github/PULL_REQUEST_TEMPLATE.md` now, every time. It is the only source for the body's structure:
   - Keep all of its sections, in order, and add no others.
   - Replace every placeholder and instruction with real content, including the title and issue number.
   - Check a category or checklist box only if it is true of this change.
   - Report only testing that was actually done, and say what was not tested.
   - Write the result to a file in the session's scratchpad directory, using the Write tool. This avoids shell escaping problems.

5. **Create PR using GitHub CLI**:
   ```bash
   # Detect the correct base branch from remote HEAD
   BASE_BRANCH=$(git remote show origin | grep 'HEAD branch:' | cut -d' ' -f5)
   if [ -z "$BASE_BRANCH" ]; then
     echo "Warning: Could not detect base branch, falling back to 'main'"
     BASE_BRANCH="main"
   fi
   echo "Using base branch: $BASE_BRANCH"

   gh pr create --title "$0" --body-file <path-to-body-file> --base "$BASE_BRANCH"
   ```

6. **Verify PR creation** - Check that:
   - PR was created successfully
   - Sections match the template, with no placeholders left
   - Proper category is selected
   - Issue is properly linked

**Requirements:**
- Follow exact workflow from `docs/dev/workflow/workflow-guidelines.md`
- Read the template from `.github/PULL_REQUEST_TEMPLATE.md`; never reproduce it from memory or keep a copy in this file
- **Automatically detect base branch** - Never assume 'main' or 'master', always detect from remote HEAD
- Must pass all pre-PR checks before creation
- Pass the body with `--body-file` to prevent formatting issues
- No Claude attribution in PR description

**PR Title:** "$0"

Begin PR creation process now.