---
allowed-tools: Bash, Read, Write, TodoWrite, Grep, Glob, Task
description: Design the UI or the data and module architecture for a GitHub issue
argument-hint: "[issue-number] [ui|arch]"
---

# Design for GitHub issue #$0

Settle how issue #$0 should be shaped before planning the work. There are two modes:

- **ui**: layout, interaction and visual design, with an HTML mockup
- **arch**: data model, module responsibilities and the interfaces between them

This is interactive: present decisions and alternatives, and converge with the user before posting. It does not create a branch or write production code.

## Workflow

1. **Load context.** Read `docs/dev/workflow/issue-workflow.md` and `docs/dev/workflow/design-workflow.md`. Use TodoWrite to track the steps.

2. **Read the issue** per "Reading an Issue", including any earlier stage outputs.

3. **Choose the mode.** Use `$1` if given. Otherwise use the "Next Step" of the requirements comment, or judge from the issue using the design criteria in "Assessing Readiness". If both modes are needed, say so and ask which comes first (usually arch, since the UI depends on the data it presents).

4. **Check requirements readiness** per "Assessing Readiness". If requirements gaps call for `/investigate`, stop and say so. Ask about a few material gaps directly.

5. **Run the mode's steps** (below).

6. **Post the design** after the user agrees with it, per "Posting Stage Output". End the comment with the next step: `/pickup` or `/execute`.

## UI Mode

1. **Orient.** Find existing similar components, templates and styles to reuse. Read `docs/dev/frontend/frontend-guidelines.md` and `docs/dev/frontend/style-guidelines.md`.

2. **Ask the design questions** before building anything: layout and hierarchy, interaction patterns, fit with existing UI, responsive and touch behavior, accessibility.

3. **Build an interactive HTML mockup** at `data/design/issue-$0/mockup.html`, using existing CSS patterns where possible. Iterate with the user until it is final.

4. **Write the design comment** once the mockup is final:

   ```markdown
   ## Design: UI (from /design)

   ### Summary
   ### Key Decisions
   (each with its rationale)
   ### Interaction Patterns
   (flows, component states and transitions, responsive behavior, accessibility)
   ### Implementation Notes
   (components and templates to reuse or create)
   ```

   The mockup stays local. Remind the user it is at `data/design/issue-$0/mockup.html` for attaching to the issue.

## Arch Mode

1. **Map the current structure** of the affected area: models and their relationships, which module owns which responsibility, and the dependencies between them. Read `docs/dev/shared/architecture-overview.md`, `docs/dev/shared/data-model.md` and `docs/dev/shared/coding-patterns.md`.

2. **Name the forces.** What about the current structure makes the requirement hard or awkward to meet? This is what the design has to resolve.

3. **Identify the decisions**: entities, relationships and ownership; where responsibilities live (models, managers, services, views); interfaces between modules; data migration; integration boundaries.

4. **Propose alternatives** for each significant decision, with trade-offs and a recommendation. A `backend-dev` or `domain-expert` agent can give an independent second opinion on contested choices. Converge with the user.

5. **Write the design comment**:

   ```markdown
   ## Design: Architecture (from /design)

   ### Summary
   ### Current Structure and Forces
   ### Data Model
   (fields, relationships, schema and data migrations)
   ### Module Responsibilities
   (new, moved or changed)
   ### Interfaces
   ### Decisions and Alternatives Considered
   ### Sequencing Constraints
   (for example, restructuring before new behavior, migration ordering)
   ### Not Changing
   ### Risks
   ```

   Mermaid diagrams are welcome where they clarify relationships.

**Design target:** GitHub issue #$0
