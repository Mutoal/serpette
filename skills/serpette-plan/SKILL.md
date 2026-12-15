---
name: serpette-plan
description: Plans the removal of one confirmed serpette finding as small reversible steps, characterisation tests first. The plan phase of a serpette run.
---

# serpette-plan

Plan the change so that every step leaves the code working.

## Method

1. **Protect behaviour.** List the characterisation tests needed to record what the code does today (Feathers). Find the seams where behaviour can be isolated.
2. **Build a Mikado graph.** Start from the goal. Ask what must be true first; each prerequisite becomes a node. Leaves are steps that can be done right now without breaking anything.
3. **Make the change easy, then make the easy change** (Beck). Structural tidying goes in its own steps, separate from behaviour changes.
4. **Large moves use a strangler fig**: route callers to the new single source one by one, then delete the old.

## Choose the robust option, not the optimal one

An agent's work varies from run to run, like any process with human or material variation. Plan for that the way a structural engineer does: stirrups go in at 90 degrees although 45 would be more efficient, because a 45-degree stirrup placed backwards looks right and does nothing.

So among the ways to fix a finding, prefer the one that is hard to get wrong and obvious when it is wrong, even if another removes more lines:

- Deleting an unused copy over merging two copies into a new abstraction.
- A change whose mistakes fail a test or a compile over one whose mistakes produce plausible wrong numbers.
- The repo's existing pattern over a better one that nobody here has used.
- Several steps a reviewer can each check at a glance over one clever step.

If the only available fix could be subtly wrong and still look right, say so in the plan and label the finding `serpette:needs-human`.

## Where the single source of truth goes

- **Evolve, don't rewrite (Gall's law).** A complex system that works grew from a simple one that worked. Pick the copy that is already in use and tested as the survivor and move callers to it. Do not design a new third version to replace both.
- **Respect rates of change (shearing layers).** Code that changes weekly and code that changes yearly should not be merged into one unit, even when they look alike today. Put shared knowledge in the slower, more stable layer and let the fast layer depend on it, never the reverse.
- **Keep the interface small.** The result should be a deeper module: less to know from outside than before.

## Behaviour-changing findings

For a finding labelled `serpette:needs-human`, split the plan in two: steps that keep behaviour (tests, tidying, removing copies that are identical) and steps that change it. Open the first part as a new issue of its own, labelled `serpette:confirmed` only and linked to the original as the platform file says (`Part of` it), so it can go ahead now. In the original, mark the steps that wait.

What a person has to settle goes on the repository's questions list, not only in the plan: run `../serpette-run/scripts/questions.py add` as described in `../serpette-run/references/questions.md`, once per decision, and put the id it returns next to the steps that wait on it. The script says when a question is already open or already answered, so the same thing is not asked twice. A `serpette:needs-human` finding leaves this phase with every waiting step tied to a question id.

When the orchestrator says the phase is `ask`, the run plans nothing: do only the paragraph above. Write no plan, open no issue and change no label; put the questions and report their ids. The plan comes in a later run, once a person has answered.

When the orchestrator passes answers with the issue, plan for the option the person chose and remove `serpette:needs-human`.

## Output

The graph as an ordered list of steps (leaves first), each with: what changes, what proves it is safe, and expected effect on production line count. List every public interface the plan touches (exported functions, API routes, schemas, CLI flags). Attach to the issue.
