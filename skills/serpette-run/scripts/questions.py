#!/usr/bin/env python3
"""Questions for a person: one list per repository, and the answers that came back.

The list is `.serpette/questions.md` (format in references/questions.md). This script
is the only writer apart from the person answering, so the format, the wording of the
fixed parts and the test for "the same question" do not vary from run to run.

  status   check the file, list open and answered questions, say what to do per finding
  add      add a question for a finding, unless it is already open or already answered
  records  write a decision record in docs/decisions/ for each answer that has none
  pull     take answers from another copy of the file (the tracker issue) and its comments

On `platform: github`, `status` and `pull` read the questions issue and the findings waiting for a
person through the gh CLI themselves, so an answer is seen on every run without a step to forget.

Two questions are the same when they have the same kind and share an anchor
(`path` or `path#name`). Wording plays no part. Run from the target repo root.
"""
import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from scope import owners, ownership
from serpette_config import load_config
from tracker import GitHub, TrackerError

FILE = Path(".serpette/questions.md")
DECISIONS = Path("docs/decisions")
ISSUES = Path(".serpette/issues")

# kind -> (question, fixed options as (text, effect)). None means the planner supplies it.
KINDS = {
    "still-needed": ("Does anyone outside this repository still need {about}?",
                     [("Yes: keep it", "keep"), ("No: remove it", "go")]),
    "intended": (None, [("Yes, intended: leave it as it is", "keep"), ("No: change it as planned", "go")]),
    "which-is-right": (None, None),
}
HEADER = """# Questions for a person

serpette cannot settle these from the repository. To answer, put an `x` in one box
(`- [x]`) or write after `Answer:`. Leave the other lines as they are. The next run
records your answer in `docs/decisions/` and does not ask again.
"""
ANSWERED = "# Answered (kept so they are not asked again)"
FIELDS = ["Kind", "About", "Finding", "Asked", "Why it matters", "Who probably knows", "Decision record"]
HEAD = re.compile(r"^## (Q-[0-9a-f]{6,}) (.+)$")
FIELD = re.compile(r"^- (%s):\s*(.*)$" % "|".join(FIELDS))
OPTION = re.compile(r"^- \[([ xX])\] ([A-Z]): (.*)$")
ANSWERS_LINE = re.compile(r"^Answers: (Q-[0-9a-f]{6,}) (\S+) (.+)$", re.M)
COMMENT = re.compile(r"^\s*(Q-[0-9a-f]{6,})\s*[:=]\s*(.+)$")


class Malformed(Exception):
    pass


def anchor(text):
    """`./a/b.py:12#name` -> `a/b.py#name`. Line numbers move, so they are not part of an anchor."""
    path, _, name = text.strip().strip("`").partition("#")
    path = re.sub(r":\d+(-\d+)?$", "", path.strip()).lstrip("./")
    return path + ("#" + name.strip() if name.strip() else "")


def split_list(text):
    return [item.strip().strip("`") for item in text.split(",") if item.strip()]


def parse(text):
    """Return the questions in the file, in order. Raise Malformed with every problem found."""
    questions, errors, current, in_answer = [], [], None, False
    for number, line in enumerate(text.splitlines(), 1):
        head = HEAD.match(line)
        if head:
            current = {"id": head.group(1), "question": head.group(2).strip(), "options": [], "text": "", "line": number}
            questions.append(current)
            in_answer = False
        elif line.startswith("## "):
            errors.append(f"line {number}: heading is not `## Q-<id> <question>`")
            current = None
        elif line.startswith("# "):
            current = None
        elif current is None:
            if OPTION.match(line) or line.startswith("Answer:"):
                errors.append(f"line {number}: answer outside any question")
        elif in_answer:
            current["text"] += line + "\n"
        elif line.startswith("Answer:"):
            current["text"], in_answer = line[len("Answer:"):].strip() + "\n", True
        elif FIELD.match(line):
            key, value = FIELD.match(line).groups()
            current[key] = value.strip()
        elif OPTION.match(line):
            tick, letter, option = OPTION.match(line).groups()
            current["options"].append({"letter": letter, "text": option.strip(), "ticked": tick != " "})
        elif line.strip().startswith("- ["):
            errors.append(f"line {number}: option is not `- [ ] A: text` or `- [x] A: text`")
    seen = set()
    for q in questions:
        where = f"{q['id']} (line {q['line']})"
        if q["id"] in seen:
            errors.append(f"{where}: id appears twice")
        seen.add(q["id"])
        if q.get("Kind") not in KINDS:
            errors.append(f"{where}: Kind must be one of {', '.join(KINDS)}")
        if not q.get("About"):
            errors.append(f"{where}: About is missing")
        if not q.get("Finding"):
            errors.append(f"{where}: Finding is missing")
        if not q["options"]:
            errors.append(f"{where}: no options")
        q["text"] = q["text"].strip()
        q["about"] = [anchor(a) for a in split_list(q.get("About", ""))]
        q["findings"] = split_list(q.get("Finding", ""))
    if errors:
        raise Malformed("\n".join(errors))
    return questions


def state(q):
    """open, answered or unclear (more than one box ticked and nothing written)."""
    ticked = [o for o in q["options"] if o["ticked"]]
    if len(ticked) > 1 and not q["text"]:
        return "unclear"
    return "answered" if ticked or q["text"] else "open"


def answer(q):
    ticked = [o for o in q["options"] if o["ticked"]]
    chosen = f"{ticked[0]['letter']}: {ticked[0]['text']}" if len(ticked) == 1 else ""
    return " ".join(part for part in (chosen, " ".join(q["text"].split())) if part)


def effect(q):
    """keep: leave the code alone. go: the fix may proceed. read: free text, the planner reads it."""
    ticked = [o for o in q["options"] if o["ticked"]]
    fixed = KINDS[q["Kind"]][1]
    if len(ticked) != 1 or q["text"]:
        return "read"
    if not fixed:
        return "go"
    return dict(zip("AB", (e for _, e in fixed))).get(ticked[0]["letter"], "read")


def render(questions):
    def block(q):
        lines = [f"## {q['id']} {q['question']}", ""]
        lines += [f"- {key}: {q[key]}" for key in FIELDS if q.get(key)]
        lines += [""] + [f"- [{'x' if o['ticked'] else ' '}] {o['letter']}: {o['text']}" for o in q["options"]]
        return "\n".join(lines + ["", ("Answer: " + q["text"]).rstrip(), ""])

    waiting = [q for q in questions if state(q) != "answered"]
    done = [q for q in questions if state(q) == "answered"]
    parts = [HEADER] + [block(q) for q in waiting]
    if not waiting:
        parts.append("No open questions.\n")
    if done:
        parts += [ANSWERED + "\n"] + [block(q) for q in done]
    return "\n".join(parts)


def load():
    return parse(FILE.read_text()) if FILE.exists() else []


def save(questions):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(render(questions))


def recorded():
    """Answers already in decision records: the memory that survives a lost .serpette folder."""
    found = []
    for path in sorted(DECISIONS.glob("*.md")) if DECISIONS.is_dir() else []:
        for qid, kind, about in ANSWERS_LINE.findall(path.read_text()):
            found.append({"id": qid, "Kind": kind, "about": [anchor(a) for a in split_list(about)],
                          "record": str(path)})
    return found


def paths(anchors):
    return {a.split("#")[0] for a in anchors}


def find_same(kind, anchors, known):
    """(same, near): same kind and a shared anchor; or only a shared file, which a person must judge."""
    same = [k for k in known if k["Kind"] == kind and set(k["about"]) & set(anchors)]
    near = [k for k in known if k not in same and paths(k["about"]) & paths(anchors)]
    return same, near


def who_knows(anchors):
    """Last author of each file the question is about, from git history."""
    people, rules = [], ownership()
    for path in sorted(paths(anchors)):
        named = owners(path, rules)
        if named:  # in backticks, so that publishing the question notifies nobody
            people += [(name, f"`{name}` (owns `{path}`)") for name in named if name not in [p[0] for p in people]]
            continue
        out = subprocess.run(["git", "log", "-1", "--format=%an|%ad", "--date=short", "--", path],
                             capture_output=True, text=True).stdout.strip()
        name, _, date = out.partition("|")
        if name and name not in [p[0] for p in people]:
            people.append((name, f"{name} (last changed `{path}`, {date})"))
    return "; ".join(text for _, text in people[:3])


def needs_human(arg):
    if arg is not None:
        return split_list(arg)
    found = []
    for path in sorted(ISSUES.glob("*.md")) if ISSUES.is_dir() else []:
        head = path.read_text().split("---")[1] if path.read_text().startswith("---") else ""
        if "serpette:needs-human" in head and re.search(r"^state:\s*open", head, re.M):
            found.append((re.search(r"^id:\s*(\S+)", head, re.M) or [None, path.name[:3]])[1])
    return found


def on_github():
    config = load_config()
    return GitHub(config["scope_name"]) if config["platform"] == "github" else None


def cmd_status(args):
    where = on_github() if args.needs_human is None else None  # given by hand: the caller has pulled already
    if where:
        published = where.questions()
        if published:
            take(parse(published[0]), "\n".join(published[1]).splitlines())
        args.needs_human = ",".join(i["id"] for i in where.issues()
                                    if i["state"] == "open" and "serpette:needs-human" in i["labels"])
    questions = load()
    known = {q["id"] for q in questions}
    out = {"file": str(FILE), "open": [], "unclear": [], "answered": [], "findings": [], "needs_human_without_question": []}
    for q in questions:
        row = {"id": q["id"], "question": q["question"], "findings": q["findings"]}
        if state(q) == "answered":
            out["answered"].append({**row, "answer": answer(q), "effect": effect(q), "record": q.get("Decision record", "")})
        else:
            out["open"].append({**row, "asked": q.get("Asked", ""), "who": q.get("Who probably knows", "")})
            if state(q) == "unclear":
                out["unclear"].append({"id": q["id"], "problem": "more than one box ticked; still open"})
    for finding in needs_human(args.needs_human):
        mine = [q for q in questions if finding in q["findings"]]
        if not mine:
            out["needs_human_without_question"].append(finding)
            continue
        if any(state(q) != "answered" for q in mine):
            action = "wait"
        else:
            action = "close" if all(effect(q) == "keep" for q in mine) else "replan"
        out["findings"].append({"finding": finding, "action": action, "questions": [q["id"] for q in mine]})
    out["records_to_write"] = sum(1 for q in questions if state(q) == "answered" and not q.get("Decision record"))
    out["answered_in_decision_records"] = [r for r in recorded() if r["id"] not in known]
    print(json.dumps(out, indent=2))


def cmd_add(args):
    template, fixed = KINDS[args.kind]
    anchors = sorted({anchor(a) for a in args.about})
    for a in anchors:
        path, _, name = a.partition("#")
        if not Path(path).is_file():
            sys.exit(f"refused: `{path}` is not a file in this repository")
        if name and not re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), Path(path).read_text(errors="replace")):
            sys.exit(f"refused: `{name}` does not appear in `{path}`")
    questions = load()
    known = questions + [r for r in recorded() if r["id"] not in {q["id"] for q in questions}]
    same, near = find_same(args.kind, anchors, known)
    if args.new:
        same = []
    elif args.same:
        same = [k for k in known if k["id"] == args.same] or sys.exit(f"refused: no question {args.same}")
    elif not same and near:
        print(json.dumps({"status": "near", "candidates": [
            {"id": k["id"], "kind": k["Kind"], "about": k["about"], "question": k.get("question", ""),
             "record": k.get("record", "")} for k in near]}, indent=2))
        sys.exit("refused: a question about the same file exists. Read the candidates, then run again with "
                 "--same <id> if it is the same question (also when unsure) or --new if it is plainly another.")
    if same:
        q = same[0]
        if "options" not in q:  # known only from a decision record
            print(json.dumps({"status": "answered", "id": q["id"], "record": q["record"]}, indent=2))
            return
        q["about"] = sorted(set(q["about"]) | set(anchors))
        q["findings"] = q["findings"] + [f for f in [args.finding] if f not in q["findings"]]
        q["About"], q["Finding"] = ", ".join(q["about"]), ", ".join(q["findings"])
        save(questions)
        row = {"status": state(q), "id": q["id"], "question": q["question"]}
        if state(q) == "answered":
            row.update(answer=answer(q), effect=effect(q), record=q.get("Decision record", ""))
        print(json.dumps(row, indent=2))
        return
    shown = ", ".join(f"`{a}`" for a in anchors)
    question = template.format(about=shown) if template else args.question
    options = [text for text, _ in fixed] if fixed else (args.option or [])
    if not question or not question.rstrip().endswith("?"):
        sys.exit(f"refused: kind {args.kind} needs --question, one sentence ending in a question mark")
    if not fixed:
        if len(anchors) < 2:
            sys.exit("refused: kind which-is-right needs --about for at least two places that disagree; "
                     "for one place, use kind intended")
        if len(options) < 2:
            sys.exit("refused: kind which-is-right needs at least two --option, one per variant")
        if not any(option.strip().lower().startswith("neither") for option in options):
            options = options + ["Neither: say what is right under Answer"]
    digest = hashlib.sha1((args.kind + "|" + "|".join(anchors)).encode()).hexdigest()
    qid = next("Q-" + digest[:n] for n in range(6, 41) if "Q-" + digest[:n] not in {k["id"] for k in known})
    who = "; ".join(part for part in (args.ask, who_knows(anchors)) if part) or "unknown"
    questions.append({"id": qid, "question": " ".join(question.split()), "Kind": args.kind, "About": ", ".join(anchors),
                      "Finding": args.finding, "Asked": args.date, "Why it matters": " ".join(args.why.split()),
                      "Who probably knows": who, "about": anchors, "findings": [args.finding], "text": "",
                      "options": [{"letter": chr(65 + i), "text": " ".join(o.split()), "ticked": False}
                                  for i, o in enumerate(options)]})
    save(questions)
    print(json.dumps({"status": "added", "id": qid, "question": questions[-1]["question"]}, indent=2))


def cmd_records(args):
    questions, written = load(), []
    have = {r["id"]: r["record"] for r in recorded()}
    numbers = [int(m.group(1)) for p in (DECISIONS.glob("*.md") if DECISIONS.is_dir() else [])
               if (m := re.match(r"(\d+)-", p.name))]
    number = max(numbers, default=0)
    for q in questions:
        if state(q) != "answered" or q.get("Decision record"):
            continue
        if q["id"] in have:
            q["Decision record"] = Path(have[q["id"]]).name
            continue
        number += 1
        stem = re.sub(r"[^a-z0-9]+", "-", Path(q["about"][0].split("#")[0]).stem.lower()).strip("-")
        name = f"{number:04d}-{q['Kind']}-{stem}.md"
        DECISIONS.mkdir(parents=True, exist_ok=True)
        (DECISIONS / name).write_text(
            f"# {number}. {q['question']}\n\nDate: {args.date}\n\n"
            f"Answers: {q['id']} {q['Kind']} {', '.join(q['about'])}\n\n"
            f"## Context\n\n{q.get('Why it matters', '')}\n\n"
            f"serpette asked this for finding {q['Finding']} on {q.get('Asked', 'an earlier run')}; "
            f"the repository could not settle it.\n\n"
            f"## Decision\n\n{answer(q)}\n\n"
            f"## Consequences\n\nThe `Answers:` line stops later runs asking this again. "
            f"If the answer stops being true, change this record or delete it.\n")
        q["Decision record"] = name
        written.append(str(DECISIONS / name))
    save(questions)
    print(json.dumps({"written": written}, indent=2))


def take(theirs, comment_lines):
    """Answers given on the tracker win over an unanswered local copy; nothing answered is overwritten."""
    questions = load()
    mine = {q["id"]: q for q in questions}
    taken = []
    for q in theirs:
        if q["id"] not in mine:
            questions.append(q)
            mine[q["id"]] = q
        elif state(mine[q["id"]]) != "answered" and state(q) != "open":
            mine[q["id"]]["options"], mine[q["id"]]["text"] = q["options"], q["text"]
            taken.append(q["id"])
    for line in comment_lines:
        match = COMMENT.match(line)
        q = mine.get(match.group(1)) if match else None
        if not q or state(q) == "answered":
            continue
        reply = match.group(2).strip()
        letters = [o for o in q["options"] if o["letter"] == reply.rstrip(".").upper()]
        for o in q["options"]:
            o["ticked"] = bool(letters) and o is letters[0]
        q["text"] = "" if letters else reply
        taken.append(q["id"])
    save(questions)
    return {"answers_taken": sorted(set(taken)), "questions": len(questions)}


def cmd_pull(args):
    where = on_github() if not (args.body or args.comments) else None
    if where:
        body, comments = where.questions() or ("", [])
        theirs, lines = parse(body), "\n".join(comments).splitlines()
    else:
        theirs = parse(Path(args.body).read_text()) if args.body else []
        lines = Path(args.comments).read_text().splitlines() if args.comments else []
    print(json.dumps(take(theirs, lines), indent=2))


def cmd_publish(args):
    """Put the list where people answer it. Answers given since the last read are taken in first, so none is overwritten."""
    where = on_github()
    if where:
        published = where.questions()
        if published:
            take(parse(published[0]), "\n".join(published[1]).splitlines())
    questions = load()
    waiting = sum(1 for q in questions if state(q) != "answered")
    issue = where.publish_questions(FILE.read_text()) if where and questions else None
    print(json.dumps({"questions": len(questions), "open": waiting, "file": str(FILE),
                      "issue": issue, "answer_in": f"issue #{issue}" if issue else str(FILE)}, indent=2))


def main():
    today = datetime.date.today().isoformat()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("status")
    p.add_argument("--needs-human", help="comma-separated open findings labelled serpette:needs-human; "
                                         "read from the tracker when left out")
    p = sub.add_parser("add")
    p.add_argument("--kind", required=True, choices=list(KINDS))
    p.add_argument("--about", required=True, action="append", help="path or path#name; repeat for each place")
    p.add_argument("--finding", required=True, help="issue number of the finding that waits on this")
    p.add_argument("--why", required=True, help="what is blocked and what would change, in one or two sentences")
    p.add_argument("--question", help="for kinds intended and which-is-right")
    p.add_argument("--option", action="append", help="for kind which-is-right: one per variant")
    p.add_argument("--ask", help="a role or team that owns the answer, when a file in the repo names one")
    p.add_argument("--same", metavar="ID", help="after a refusal: it is the same question as ID")
    p.add_argument("--new", action="store_true", help="it is plainly a different question from the one the script matched or offered")
    p.add_argument("--date", default=today)
    p = sub.add_parser("records")
    p.add_argument("--date", default=today)
    p = sub.add_parser("pull")
    p.add_argument("--body", help="file holding the body of the questions issue; on github, read from the issue when left out")
    p.add_argument("--comments", help="file holding the text of its comments")
    sub.add_parser("publish")
    args = parser.parse_args()
    try:
        {"status": cmd_status, "add": cmd_add, "records": cmd_records, "pull": cmd_pull, "publish": cmd_publish}[args.command](args)
    except Malformed as problem:
        print(f"refused: {FILE} is malformed; nothing was changed.\n{problem}", file=sys.stderr)
        sys.exit(2)
    except TrackerError as problem:  # answers that cannot be read are not the same as no answers
        sys.exit(f"questions.py: {problem}")


if __name__ == "__main__":
    main()
