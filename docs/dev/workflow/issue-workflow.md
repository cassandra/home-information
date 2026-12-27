# Issue Workflow

> **Role**: Process Documentation
> **Purpose**: Steps shared by the issue commands (`/investigate`, `/design`, `/pickup`, `/implement`, `/execute`)

## Stages

Work on an issue moves through stages. Each stage posts its output as an issue comment, and later stages build on it instead of working it out again.

| Stage | Command | Answers | Comment heading |
|-------|---------|---------|-----------------|
| Requirements | `/investigate` | What should be built, and is it one issue? | `## Requirements (from /investigate)` |
| Design | `/design ui` or `/design arch` | How should it be shaped? | `## Design: UI (from /design)` or `## Design: Architecture (from /design)` |
| Work breakdown | `/pickup` | In what order should it be built? | `## Work Breakdown (from /pickup)` |
| Implementation | `/implement` | Build the plan, one reviewed phase at a time | (commits, not a comment) |

`/implement` stops after each phase at the [Review Checkpoint](workflow-guidelines.md#review-checkpoint), before anything is committed. A request to build a phase without the command ("start phase 1") follows the same process.

`/execute` runs every stage through to an open pull request without checkpoints, skipping or condensing the ones the issue does not need (see [Assessing Readiness](#assessing-readiness)).

Not every issue needs every stage. A well-specified bug fix can go straight to `/pickup`.

## Reading an Issue

Read the body **and every comment**. Comments often carry decisive refinements; never work from the body alone.

Use a JSON projection, so that the GitHub Projects-classic deprecation warning (which makes `gh issue view --comments` exit non-zero on some repos) cannot hide the comments:

```bash
gh issue view <N> --json title,body,state,labels,assignees,comments
```

If that command fails, fetch the body and comments separately and confirm that both calls succeeded:

```bash
gh issue view <N> --json title,body,state,labels,assignees
gh api repos/{owner}/{repo}/issues/<N>/comments
```

Do not use `gh api repos/.../issues/<N>` alone: it returns the body without the comments.

Confirm the comments array was retrieved. An empty array is fine; a missing field is not.

### Earlier Stage Outputs

Look for comments with the stage headings above. When a heading appears more than once, the latest comment with that heading is current. Comments posted after a stage output, by the user or others, refine or override it. Treat them as authoritative.

## Assessing Readiness

`/pickup`, `/design` and `/execute` check whether the stages before them have settled enough to build on. A missing earlier stage is not itself a problem; what matters is what remains unresolved.

### Classify each open question

- **Minor**: has a sensible default that follows existing code patterns, and a wrong guess is cheap to change. Resolve it by stating the assumption.
- **Material**: the answer changes what gets built, user-visible behavior, the data model, or module responsibilities. Needs a decision from the user.

### Requirements gaps

| Situation | Action |
|-----------|--------|
| No material gaps | Proceed. Record assumptions for minor gaps. |
| A few material gaps (roughly one to three), none in the core behavior | Ask them together, then proceed. |
| Many material gaps, or any gap in what the issue is fundamentally for | Stop. List the gaps and recommend `/investigate`. |

### Design gaps

Design is needed when the change involves any of:

- **UI**: a new or substantially changed UI surface whose layout or interaction is not specified.
- **Architecture**: new models or relationships, responsibilities moving between modules or apps, a new cross-cutting pattern, or restructuring that cannot be planned as a list of file edits.

| Situation | Action |
|-----------|--------|
| No design needed, or a design comment exists | Proceed. |
| Design is needed, but each decision has one clear option that follows existing patterns | Decide inline and record the decisions in the work breakdown under "Design decisions". |
| Design is needed and decisions have real alternatives or trade-offs | Stop. List the decisions and recommend `/design ui` or `/design arch`. |

When stopping, stop before creating a branch, and say which command to run next and why.

## Starting an Issue Branch

1. `git status`: stop if the working tree is not clean.
2. If a branch for this issue already exists (`git branch --list '*/<N>-*'`), check it out, `git pull`, and skip the remaining steps.
3. `git checkout staging && git pull origin staging`
4. `gh issue edit <N> --add-assignee @me`
5. Choose the branch type from the issue's labels and content, and name the branch per [Branch Naming Conventions](workflow-guidelines.md#branch-naming-conventions): `<type>/<N>-<mnemonic>`, with a short kebab-case mnemonic.
6. `git checkout -b <branch> && git push -u origin <branch>`

## Posting Stage Output

- Begin the comment with the stage heading from the table above, so later stages can find it.
- Write the body to a file in a temporary location outside the repository, then post it with `gh issue comment <N> --body-file <path>`.
- Do not keep a local copy of the posted text. The issue comment is the source of truth.
- When re-running a stage, post a new comment rather than editing the old one, and note what changed.
- Interactive stages (`/investigate`, `/design`) show the draft and post it after the user agrees.

## Related Documentation

- [Workflow Guidelines](workflow-guidelines.md) - Branching, commits, implementation principles, review checkpoint, pre-PR checks
- [Design Workflow](design-workflow.md) - Design deliverables and mockups
