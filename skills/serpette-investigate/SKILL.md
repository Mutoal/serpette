---
name: serpette-investigate
description: Deep-dives one bloat hypothesis to confirm or reject it before anything is changed, checking why the code exists. Use in a serpette run after triage, or whenever someone wants to know whether apparently duplicated or dead code is safe to remove.
---

# serpette-investigate

Confirm or reject one hypothesis. Rejection is a good outcome: it stops a bad deletion and teaches future runs.

## Chesterton's fence first

Before concluding something can go, find out why it is there:

- git blame and the commits/PRs that introduced it
- architecture decision records in `docs/decisions/`
- callers, including dynamic ones (reflection, string-based routing, config, other repos, scheduled jobs)

## Check what "duplicate" really means

DRY is about knowledge, not text. Two similar-looking functions can encode different rules that change for different reasons; merging them creates coupling. Two different-looking ones can encode the same rule. Look at bounded contexts and how each copy is used. A useful test is rate of change (shearing layers): if git history shows the copies changing at different times for different reasons, they are probably different knowledge that happens to look alike today.

Conway's law helps here: duplication often follows team or session boundaries. Note which one, since it tells the plan where the single source of truth should live.

## Will the fix change behaviour?

Removing dead code or merging identical copies leaves behaviour alone. Reconciling copies that have drifted does not: someone's numbers, validation or output will change, and which copy is right is a business decision. Where you can, run both versions on real inputs and record where they disagree.

If the fix would change what the system does or reports, add `serpette:needs-human` and state exactly what would change and for whom. Refactoring keeps behaviour; a tool that quietly changes a reported metric has stopped refactoring.

Add the label too when whether the fix is safe depends on something outside the repository (a partner who may still expect a file, a table someone may query directly). Say what you could not find out and where you looked. The planner turns it into a question for a person; do not word the question yourself.

## Output

You are given one item of the ledger's queue: its number and its text. It has no issue yet, and gets one only if you confirm it. A confirmed finding is one issue; a rejected one is one line in the ledger. Record the verdict with the script, from the root of the target repository, and do not open, label or close anything yourself:

- **Confirmed.** Write the evidence and the proposed single source of truth to `.serpette/investigations/item-<N>.md` with a shell command, then run `python ../serpette-run/scripts/backlog.py resolve --item <N> --verdict confirmed --evidence .serpette/investigations/item-<N>.md`. Add `--needs-human` where the section above says the label applies. It opens the issue and prints its number; report that number.
- **Rejected.** `python ../serpette-run/scripts/backlog.py resolve --item <N> --verdict rejected --reason "<one line: why, and where that is written down>"`. No issue is opened.

The script refuses a title nobody could read (a bare path or name, or the scan's wording). Pass `--title` with one that says what is duplicated or dead and where. If the script refuses because the platform has no tracker it can write (GitLab), do by hand what it would have done, as that platform's file says. If you cannot decide between confirmed and rejected, reject with the reason "not settled: <what is missing>"; a later scan raises it again if the evidence changes.

If you were given an issue number and not a queue item, an earlier version opened it: update that issue as the platform file says, `serpette:confirmed` with the evidence or `serpette:rejected` with the reason, closed.

If you found a non-obvious reason for code to exist, put a proposed decision record in the evidence file under `## Proposed decision record` (for a rejected finding, name it in the reason). Do not write files in the repository outside `.serpette/`: several investigations run at once, and docs-sync commits the records on its own branch.
