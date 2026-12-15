# Questions for a person

Some findings wait on a fact or a decision the repository cannot supply: whether a retailer still expects a file, which of two formulas the business means. Each run loses whatever a person told the last one unless it is written down (Naur), so questions and answers have one place, one format and one writer: `scripts/questions.py`.

## Where the list lives

`.serpette/questions.md` in the target repo, on every platform. On GitHub and GitLab the same text is also the body of one issue labelled `serpette:questions`, so people can answer where they already work; the platform file has the two commands that copy it in and out. Open questions come first, answered ones stay underneath.

```
## Q-0c8b1e Does anyone outside this repository still need `backend/app/legacy_export.py`?

- Kind: still-needed
- About: backend/app/legacy_export.py
- Finding: 003
- Asked: 2026-12-03
- Why it matters: Nothing in the repo calls it. Deleting it removes 22 lines; if Northmart still expects the EDI 852 file, it has been missing since the endpoint was retired.
- Who probably knows: Sam (last changed `backend/app/legacy_export.py`, 2026-07-08)

- [ ] A: Yes: keep it
- [ ] B: No: remove it

Answer:
```

A person answers by ticking one box or writing after `Answer:`. On an issue they can also comment `Q-0c8b1e: B`, or `Q-0c8b1e:` followed by a sentence.

## Asking (the planner only)

The planner asks, because it runs one finding at a time and knows exactly which steps wait. In a run that plans nothing (`action` is `report` or `safe`) it still asks, in the `ask` phase, and writes no plan: a person can then answer before any run changes code. Ask only what the repository cannot answer; if git history, a decision record or a config file settles it, it is not a question. One question per decision. A choice that only arises under one option (restate past reports or not) is part of that decision: put it in the option's wording, not in a second question.

Pick the first kind that fits:

| Kind | Use when | You supply |
| --- | --- | --- |
| `still-needed` | Unused here, but something outside the repo may depend on it (a partner feed, a warehouse query, a scheduled job) | nothing more; the question and options are fixed |
| `which-is-right` | Two or more places in the repo disagree and the fix must pick one | `--about` for each place, `--question`, and one `--option` per variant, naming what each would change |
| `intended` | The code does something that looks wrong and may be deliberate | `--question` stating what it does today, as "Is it intended that ...?" |

```
python ../serpette-run/scripts/questions.py add --kind <kind> --finding <issue> \
  --about <path#name> [--about ...] --why "<what waits, and what would change for whom>"
```

`--about` is every place the question is about: `path#name`, where the name is the function, constant, column or model as written in that file, or the path alone for a whole file. These anchors, with the kind, are what makes two questions the same; the wording is not compared, so a later run that describes the finding differently still lands on the same question. Who probably knows comes from git history; add `--ask` only when a file in the repo names an owner.

The script answers one of:

- `added` or `open`: the question is on the list. Mark the waiting steps in the plan with its id.
- `answered`: a person has already settled it. Do not ask. Read the answer (or the decision record named) and plan accordingly. The match is by kind and anchor, so check the question printed: if it is plainly a different decision about the same function, run again with `--new`.
- refused with candidates: another question concerns the same file. Run again with `--same <id>` if it is the same decision, and also when unsure, since asking twice costs a person's patience; `--new` only when it is plainly about something else (a different metric in the same file).

## Picking answers up (start of every run)

`python ../serpette-run/scripts/questions.py status` lists open and answered questions and, for each finding labelled `serpette:needs-human`, one action:

| Action | Meaning | What the orchestrator does |
| --- | --- | --- |
| `wait` | A question is still open | Nothing |
| `close` | Every answer says to leave the code as it is | Close the finding as `serpette:rejected`, quoting the answer and the question id |
| `replan` | Every question is answered and at least one lets the fix proceed | Send the finding to the planner with the answers. The planner rewrites the plan for the chosen option and removes `serpette:needs-human`; the finding then goes on to specify like any other |

`needs_human_without_question` lists waiting findings nobody has been asked about; send those to the planner too (in a run that plans nothing, for its `ask` phase). If the script refuses the file as malformed, leave it alone, add no questions this run, and put the script's message at the top of the summary so a person can repair it.

## Publishing (end of every run)

`python ../serpette-run/scripts/questions.py publish` puts the list where people answer it: on GitHub it takes in any answer given since the last read, then writes the file into the questions issue, opening the issue when the list has its first question. On the local platform the file is the list and nothing is copied. It prints where to answer (`answer_in`).

## Recording answers (docs-sync)

`python ../serpette-run/scripts/questions.py records` writes one decision record in `docs/decisions/` per answered question that has none. Each carries a line `Answers: <id> <kind> <anchors>`. That line is the durable memory: `add` reads it, so the question is not asked again even if `.serpette/` is lost. Do not edit or remove it.
