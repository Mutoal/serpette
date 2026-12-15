# Glossary

Shared vocabulary for all serpette skills. Using the same words across runs, issues and people keeps findings comparable and points the agent at the right body of knowledge.

## Code smells (Fowler, *Refactoring*)
- **Shotgun surgery**: one small change forces edits in many scattered places.
- **Divergent change**: one module keeps changing for many unrelated reasons.
- **Speculative generality**: abstractions, parameters or hooks built for a future that never came.
- **Dead code**: never run or called, but still costs readers attention.
- **Data clumps**: values that always travel together and should be one object.

## Working safely (Feathers, Beck)
- **Characterisation tests**: tests that record current behaviour, right or wrong, so you can refactor without changing it.
- **Seams**: places where behaviour can change without editing the code itself.
- **Make the change easy, then make the easy change**: tidy structure first, in a separate step.

## Design (Ousterhout, Parnas)
- **Deep module**: simple interface, a lot of functionality behind it.
- **Shallow module**: an interface nearly as complex as what it hides. A common agent output.
- **Information hiding**: each module keeps its design decisions private.
- **Cognitive load**: how much must be held in mind to change code safely.

## History as evidence (Tornhill)
- **Hotspot**: code that is both complex and frequently changed.
- **Temporal coupling**: files that always change together in git history.

## Principles (*The Pragmatic Programmer* and others)
- **DRY**: every piece of knowledge has one authoritative place. Knowledge, not identical-looking text.
- **Tracer bullets**: a thin end-to-end slice built early, then refined.
- **Broken windows**: neglect invites more neglect. Agents copy the patterns they see.
- **Rule of three**: wait for the third duplicate before abstracting.
- **YAGNI**: don't build what isn't needed yet.
- **Chesterton's fence**: don't remove something until you know why it is there.

## Domain-driven design (Evans)
- **Ubiquitous language**: the same domain terms in code, docs and conversation.
- **Bounded context**: an explicit border inside which a term has one meaning.

## Large changes
- **Mikado method**: try a change, note what breaks, revert, do prerequisites first, building a graph of safe steps.
- **Strangler fig**: grow the new around the old, move callers over, then delete the old.

## Complexity and evolution
- **Essential vs accidental complexity** (Brooks): only the accidental kind is a target.
- **Lehman's laws**: used software grows in complexity unless work is done to reduce it.
- **Conway's law**: systems mirror the communication structure that builds them. For agents, that structure is often disconnected sessions.
- **Gall's law**: a complex system that works evolved from a simple system that worked.
- **Programming as theory building** (Naur): the program's real substance is the understanding in its builders' heads. Agents lose it every session; write it down.
- **Question for a person**: a fact or decision a finding waits on that the repository cannot supply. Kept on one list per repository and identified by its kind and anchors, not its wording; its answer becomes a decision record.
- **Declined**: a finding whose pull request a person closed without merging. No run works on it or closes it again; what happens next is that person's call.
- **Vision**: where a run reads: what the person touched and its neighbours, an area, or the whole repository.
- **Action**: what a run may do: report, make script-proven removals only, or make full changes.
- **Reach**: the files a run may change: within the vision, plus files the run itself adds there, and, when the run names its own `owner`, never a file the repository gives to another owner. Under `repo` owners are listed on findings and pull requests and do not limit it.
- **Area**: a part of a repository named by paths (the `scope` setting) or by an owner's files.
- **Profile**: a preset for vision and action: `repo` (what setup proposes: one person or a small team that owns the whole repository), `team` or `mine`. Written at setup, with the platform; no run assumes one.
- **Scope**: one team's or person's vision and reach on a repository, with its own run state, ledger and questions when it has a name. (The `scope` setting holds only the paths of an area.)
- **Neighbour**: a file read because it changes together with a touched file or copies one. Never changed.
- **Anchor**: a place a question is about, written `path#name` (or the path alone for a whole file).

## From other engineering fields
- **Muda** (lean): waste. Over-production = generated code nobody needs.
- **Kaizen**: small continuous improvement. The daily run.
- **Poka-yoke**: mistake-proofing. Automated checks before each commit.
- **Jidoka**: stop the line when a defect appears. A failed verification blocks further execute work.
- **Value engineering**: list the functions a thing performs; cut cost that serves no function.
- **Design for assembly**: reduce part count; every part must justify existing separately (different reason to change, a real boundary, or independent testing/replacement).
- **Shearing layers** (Brand): parts of a system change at different rates. Do not merge fast-changing and slow-changing code; shared knowledge lives in the stable layer.
- **Traceability** (systems engineering): every change links back to a requirement, and every requirement to its evidence.
- **Interface control**: public interfaces are listed and changed only on purpose.
- **Baseline** (configuration management): the known-good commit a change is measured against.
- **Normal accidents** (Perrow): tight coupling plus many interactions makes surprising failures likely. A risk signal in triage.
- **Robust design** (Taguchi): choose the design whose result changes least when conditions vary, not the one that scores best under ideal conditions. Shrink the spread first, then centre it.
- **Factor of safety**: build in margin for errors you cannot rule out. Act only when the evidence clears the bar with room to spare.
- **Fail-obvious** (the stirrup rule): stirrups in a concrete beam are placed at 90 degrees although 45 would be more efficient, because a 45-degree stirrup placed the wrong way round looks right and does nothing. Prefer the option where a mistake is impossible or shows at once over the option that is better only when done perfectly.
- **Fast lane**: removals a script can prove safe from two independent signals, which skip investigation. Rules in `fast-lane.md`.
- **Take the choice away**: where a step can be done two ways, runs will differ. Make the mechanical part a script and the judgement part a fixed list of questions, so the worker's judgement affects how well the step is done, not whether or how.
- **Process capability**: how narrow and how centred the spread of outcomes is, compared with what is acceptable. One good run says little; the spread over many runs is the measure.
- **Common and special causes** (Shewhart, Deming): some variation is built into the process and some comes from a specific fault. Fix the process for the first kind and the fault for the second.
- **Axiomatic design** (Suh): independence axiom (one element per function) and information axiom (the best design needs the least information to understand).
