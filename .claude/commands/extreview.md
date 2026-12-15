---
allowed-tools: Bash, Read, Edit, Write, TodoWrite, Grep, Glob, Task, Skill
description: Review a pull request from an external contributor, in phases with maintainer checkpoints
argument-hint: "[pr-number] \"[notes]\""
---

# External contributor review of PR #$0

Maintainer notes: "$1"

The notes are the maintainer's own first pass: what they saw, concerns, things to watch for, references. Treat every concern in them as something this review must resolve explicitly.

## Philosophy

- **Appreciative and encouraging, always.** This is a niche project, and every contributor is welcome, even a misguided one. Nothing written for the contributor should read as a correction of them.
- **Streamlined.** When the design is sound, the maintainer makes small changes themselves and pushes them to the contributor's branch, rather than describing them and waiting a round trip. When the design is off or the needed changes are large, the contributor gets a written review to act on.
- **Never hijack the PR.** Do not replace the contributor's design with a different one. Fill gaps and fix defects; leave their approach intact.
- **Not every nit is worth making.** Many nits are subjective. Propose them as candidates with reasoning; the maintainer picks. The bar is "would this matter to a future reader?", not "is this how I would write it?"
- **Problems that predate the PR are not the contributor's to fix.** If the contributor followed an existing pattern that turns out to be wrong, do not ask them to change it; handle it outside the PR (see Follow-up issues).

## Ground rules

- **The maintainer posts everything on GitHub.** Draft all reviews and comments; never post them.
- **Ask before every push**, and push only after the maintainer has done the code and (if needed) UI checks.
- **Never commit without the maintainer's approval.** Leave each change uncommitted in the working tree so the maintainer can review it in their editor (magit), then commit it once approved: one logical change per commit, with a message that explains why. No attribution lines.
- **Never force-push a contributor branch.** If it is behind `staging`, merge; never rebase.
- **Never start or stop dev servers.** The maintainer runs them and does the UI checks.
- End each phase with an explicit question asking whether to continue to the next phase.

## Phase 0: Detect where the review stands

The command may run more than once on the same PR (after the contributor responds, to merge, to clean up). Before anything else, read the PR's state and resume at the right phase:

```bash
gh pr view $0 --json state,mergedAt,isDraft,headRefName,headRefOid,commits,reviews,comments,latestReviews
git branch --list pr-$0
```

- Merged: go to Cleanup.
- Maintainer feedback already given (commits pushed or a review posted), and the contributor has since replied, pushed or marked the PR ready for review: go to Follow-up round.
- Maintainer feedback already given and the PR is still a draft with no new activity: it is waiting on the contributor. Report how long it has waited and stop, unless the maintainer wants to proceed (see Wait window).
- Otherwise: run the Template check and the Priority check, then start at Phase 1.

### Template check (new reviews only)

CONTRIBUTING.md asks contributors to use the pull request template (`.github/PULL_REQUEST_TEMPLATE.md`) and to describe their manual testing in it. GitHub fills the template in only for pull requests opened in the web UI, so it is often missing. Check this first, so the maintainer does not spend review effort on a pull request that will go back anyway.

Judge substance, not headings. A missing section matters only when its content is missing too:

- **Matters:** what changed and why (the summary), the linked issue, and above all **manual testing**: how the change was run in the app itself, in what environment (browser and device, integration and version, simulator or real install), what was observed, and what was not tested. "Unit tests pass" is not manual testing.
- **Minor:** the category checkboxes, the checklist, or a section that does not apply (a docs-only change has little to test by hand). Mention these in passing, if at all.

Content that covers the same ground under different headings counts. Weigh the manual testing against what the change touches: a UI, browser or integration change needs more than a refactor covered by unit tests.

If the contributor opened the linked issue, also note whether it follows an issue template (`.github/ISSUE_TEMPLATE/`). Report only; this is never a reason to send a pull request back.

Report what is present and what is missing. When something that matters is missing, recommend the Template kick-back outcome and draft its comment (see Writing for the contributor). The maintainer decides whether to send it back or review anyway; do not judge this alone.

### Priority check (new reviews only)

PRs are reviewed in the priority order of their issues on the roadmap, and the maintainer may have started this review without checking. Before Phase 1:

```bash
gh issue view <linked-issue> --json title,labels,milestone,projectItems,assignees
gh pr list --author <pr-author> --state open --json number,title,createdAt
```

Report the linked issue's roadmap status, labels and milestone, whether the PR author is assigned to it, and the author's other open PRs. If there is no linked issue, or the author was not assigned, say so. Also say whether the issue has the `open-to-contributors` label: only those issues are open to outside contributors (CONTRIBUTING.md), so a PR for any other issue was not invited, even if the author was assigned. If the PR already has the `review-queued` label, the maintainer deferred it earlier; say so. Then ask whether to proceed or defer. The maintainer decides; do not judge priority alone.

- **Defer:** draft the queued comment (see Writing for the contributor) and, once the maintainer approves, add the label with `gh pr edit $0 --add-label review-queued`. Then stop. The label marks PRs the maintainer has looked at and queued; `gh pr list --label review-queued` lists them.
- **Proceed:** if the PR has the `review-queued` label, remove it (`gh pr edit $0 --remove-label review-queued`) and continue to Phase 1.

## Phase 1: Shape review (no checkout)

Gather the context without touching the working tree:

```bash
gh pr view $0 --json number,title,author,baseRefName,headRefName,headRepositoryOwner,maintainerCanModify,mergeable,isDraft,additions,deletions,changedFiles,body,closingIssuesReferences,statusCheckRollup,commits,files,comments,reviews
gh pr diff $0
gh issue view <linked-issue> --json title,body,comments
```

Note: `gh pr view --comments` cannot be combined with `--json`; use `--json comments,reviews`. To read whole new files, fetch the PR head into a temporary ref (`git fetch origin pull/$0/head:pr-$0-preview`) and delete it before checking out in Phase 2.

Check and report:

1. **Mechanics.** Base branch must be `staging` (`master` is the release branch; if it targets `master`, the review asks them to retarget). `maintainerCanModify` must be true for the push-the-changes approach; if it is false, say so now. Mergeability, CI status (a first-time contributor's workflows may need approval), whether the contributor ran the full test suite.
2. **Safety before running their code locally.** Scan the diff for changes to `requirements*`, `Makefile`, migrations, management commands, scripts and settings. New dependencies are a design question.
3. **Overlap.** Whether other open PRs (especially from the same author) or recent `staging` commits touch the same files; merge order may matter.
4. **Shape.** Does the solution match the linked issue (read its full thread: designs are often agreed there before the PR)? Is it in the right place architecturally, at the right size, following the project's patterns?
5. **Each concern in the notes.** Resolve each one. For edge-case worries, a table of every combination (states, levels, modes) and the behavior in each is the clearest way to answer.
6. **What to examine closely in Phase 2**, especially areas the notes flag as the maintainer's weaker areas.

Recommend one of: continue to Phase 2, or stop here with a written review (design is off, or changes would be extensive). If stopping, draft the review (see Writing for the contributor).

**Ask whether to continue to Phase 2.**

## Phase 2: Detailed review (local checkout)

### Set up

```bash
git status --short                      # must be clean
git branch -D pr-$0-preview 2>/dev/null
gh pr checkout $0 -b pr-$0
git log --oneline HEAD..origin/staging  # how far behind staging
```

If the branch is behind `staging`, check whether the commits it lacks touch the same areas (`git diff --name-only <branch-point> origin/staging`). Missing changes can make the maintainer's environment behave differently from the PR's.

**Dev database.** The dev DB is ephemeral, but it may hold context the maintainer wants to keep. If the PR has migrations or writes data, ask which starting point to use and suggest a backup first.

### Baseline: run everything on their code as submitted, before changing anything

```bash
make lint
make test        # run in the background; it takes a while
```

QUnit runs headless without the maintainer's browser:

```bash
google-chrome --headless=new --disable-gpu --no-sandbox --virtual-time-budget=120000 \
  --dump-dom "file://$PWD/src/hi/static/tests/test-all.html" > <scratchpad>/qunit.html
grep -o 'id="qunit-testresult-display"[^>]*>[^<]*' <scratchpad>/qunit.html
```

Headless DOM-dump mode does not fire `IntersectionObserver` callbacks, so anything depending on in-view detection must be checked in the UI.

### Review

Read the whole change against `docs/dev/` (coding standards, commenting guidelines, frontend and testing guidelines) and the "-ilities": correctness, factoring and responsibility boundaries, readability, maintainability, performance, usability. Check each acceptance criterion in the linked issue. Look for:

- How the change interacts with existing systems the PR did not touch (antinode content swaps, auto-view, alerts, the live video lifecycle, and so on). The bugs that matter most are usually at these boundaries.
- Behavior that only shows up with real integrations. The simulators do not exercise every path (for example, the Frigate simulator has no live go2rtc stream). Note what the contributor could not have tested.
- Tests: these should cover branching logic, not re-read declarations or wiring.

### Report

1. **Defects**, with the failure scenario. For each, decide whether it belongs to this PR or predates it (follow-up issue).
2. **Candidate changes**, each with reasoning, in a table. Mark the ones that are subjective and recommend skipping those.
3. **Considered and rejected**, briefly, so the maintainer knows they were looked at.
4. **UI checks for the maintainer**: concrete steps, including how to reach hard-to-test modes (for example, forcing the CSS full-screen fallback with `Object.defineProperty(document, 'fullscreenEnabled', { get: () => false })` or Firefox's `full-screen-api.enabled`).
5. **Likely outcome** (see Outcomes).

**Ask which changes to make.**

## Phase 3: Make the changes

For each approved change, in turn:

1. Make the change in the working tree. Leave it uncommitted.
2. Run the relevant tests. When a new test guards a condition, temporarily break that condition to confirm the test fails, then restore it.
3. Show a summary and the proposed commit message. **Ask to commit.**
4. Commit only after approval.

Then run `make lint`, `make test` and QUnit on the final branch.

The maintainer does the UI checks. Problems found there go back through this loop. When a fix seems to need special-case logic for a common situation, look for the general rule first; the special case usually comes from a choice the project made.

## Outcomes

| Outcome | When | What happens |
|---|---|---|
| Merge as-is | Nothing worth changing | Approving review, merge |
| Fast-track | Only small changes the contributor would not plausibly push back on | Push; the message goes in the approving review body; merge without waiting |
| Tweak and wait | Changes the contributor might have opinions on, or requirement refinements | Push; post a comment; convert to draft; wait for their response |
| Hybrid | Small changes plus larger items better owned by the contributor | Push the small ones; review comments for the rest; convert to draft |
| Review only | Design problems or extensive changes | "Request changes" review with detailed feedback; convert to draft |
| Deferred | Lower priority than the maintainer's current work | Short queued comment and `review-queued` label; no review yet |
| Template kick-back | The description lacks something that matters, above all manual testing (see Template check) | Short comment; convert to draft; no review yet |

**What the maintainer does directly:** changes that do not alter the contributor's design, that a reasonable contributor would not dispute, and that would take longer to describe than to make. Purely mechanical refactors count, even large ones, when nothing else needs to go back to the contributor. Gaps in the original issue's requirements, discovered during review, are also the maintainer's to fill.

**What goes back to the contributor:** a different design, substantial new work in their area, or anything they would reasonably want to decide themselves. Never ask for work that exists only because of an earlier mistake in the project.

**Waiting on the contributor.** Whenever the next step is the contributor's, convert the PR to draft after the maintainer has posted the comment and approves (`gh pr ready $0 --undo`). Drafts stand out in the PR list, and `is:pr is:open -is:draft` lists only the PRs waiting on the maintainer. The contributor clicks "Ready for review" when they are done, which returns the PR to that list without anyone keeping a label in sync.

**Wait window.** There is no fixed deadline. The maintainer sets it according to how much they want the change and how responsive the contributor has been; default to wording like "relatively soon". If the window passes, the next run drafts a short "proceeding now" comment that still invites feedback, through a follow-up issue if needed.

## Follow-up issues

File follow-up issues only for defects, or for work the maintainer asks to have filed. Pure code cleanups (duplication, factoring, style debt) are reported in the review and not filed: the backlog should not fill up with cleanup items.

File them (with `/createissue`) before drafting the comment, so the comment can reference their numbers. Put the explanation, including any project convention worth teaching, in the issue, not in the PR comment. The comment mentions them in a short footnote as optional reading.

## Push

After the maintainer approves the push and the UI checks are done:

```bash
git push git@github.com:<head-owner>/<repo>.git pr-$0:<head-branch>
gh pr view $0 --json headRefOid,commits   # confirm the head moved; it can lag a few seconds
```

Use the SSH URL explicitly: `gh pr checkout` configures an HTTPS push URL, which has no credentials here, and the repository's default push remote is the maintainer's local server.

## Writing for the contributor

Draft the text; the maintainer edits and posts it.

- Open with specific thanks: name what they did well (their analysis, test or doc coverage, following the issue's design).
- When changes were pushed, say why the maintainer pushes small changes directly: to save the contributor a round trip. When the changes go beyond nits, also say why the maintainer made them: gaps in the issue's requirements are easier to fill than to explain.
- List the changes, one line each with the reason, matching the commits. Mark requirement refinements as the maintainer's own, so they do not read as corrections.
- When a defect could not have been seen in the contributor's environment, say so, and hedge assumptions about that environment ("if you used the simulator").
- Give context for project-specific terms (for example, "live (Frigate) go2rtc streams").
- Do not describe how the review was done when everything checked out; thoroughness is implied. Include review reasoning only when it explains a problem or a change.
- Invite disagreement or alternatives, plus the wait window when there is one. Do not state the obvious ("it's still your PR").
- Mention follow-up issues last, as optional reading.
- When the PR goes to draft, end with how to hand it back: click "Ready for review" when done, no rush.
- A queued comment (Deferred) is short: thanks, reviews follow the issues' roadmap priority, and this one is queued. Promise no date. If the author was not assigned to the issue, point gently to the contributing guide's ask-to-be-assigned step.
- A template kick-back comment is short: thanks, then what is missing, in a sentence or two (for example, no description of how the change was run in the app). Link the template and the contributing guide's pull request section; let them carry the explanation. Ask the contributor to edit the pull request description (not to open a new pull request) and click "Ready for review" when done. Do not review the code in the same comment.
- Tense follows the posting order: a comment posted before approval says "I will approve and merge". A fast-track message goes in the approving review body (`gh pr review $0 --approve --body-file <file>`) and can say "I'm approving and merging". Tweak and wait uses a regular comment or a "Comment" review; review only uses "Request changes".

## Follow-up round

If the last maintainer feedback was a template kick-back, run the Template check again on the updated description; when it passes, continue as a new review (Priority check, then Phase 1).

Otherwise, when the contributor has replied or pushed: read their reply and any new commits, review the new commits as in Phase 2 (in proportion to their size), and recommend: merge, another small round of changes, or a reply. Draft any reply. If the next step is the contributor's again, the PR goes back to draft (see Waiting on the contributor).

## Cleanup (after merge)

```bash
git status --short                 # must be clean
gh pr view $0 --json state,mergeCommit
git checkout staging && git pull origin staging
```

PRs are squash-merged, so `git branch -d pr-$0` refuses. Before `git branch -D`, prove the squash commit carries the branch's content: the lines it changes must be exactly the lines the branch changed. Compare changed lines without context or line numbers, so the check still works when `staging` touched the same files:

```bash
M=<merge-commit>; BP=$(git merge-base pr-$0 $M~1)
chg(){ git diff -U0 "$1" "$2" | grep -E '^[+-]' | grep -vE '^(\+\+\+|---) '; }
diff <(chg $BP pr-$0) <(chg $M~1 $M) && git branch -D pr-$0
```

Leave the branch on the contributor's fork alone; it is theirs. Do not use `/cleanup` here: it assumes a `/pickup` branch.

Finally, report any follow-up work still open (filed issues, pre-existing fixes for `staging`).
