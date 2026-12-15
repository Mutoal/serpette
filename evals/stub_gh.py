#!/usr/bin/env python3
"""A stand-in for the `gh` CLI, for checks that must not touch the network.

Test equipment only: evals/test_backlog.py copies it to a temporary folder as `gh` and puts
that folder first on PATH. It keeps issues and pulls in the JSON file named by STUB_GH_DATA,
answers the handful of commands the scripts use in the shapes the real CLI returns, applies
writes to that file, and appends every call to STUB_GH_LOG. STUB_GH_FAIL makes every call fail
with that text, as an unauthenticated CLI does. Like the real one it refuses a label the
repository does not have, and with STUB_GH_OWN_PULLS it refuses a verdict on a pull request, as
GitHub does for the account that opened it.
"""
import json
import os
import sys
from pathlib import Path

DATA, LOG = Path(os.environ["STUB_GH_DATA"]), Path(os.environ["STUB_GH_LOG"])


def option(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def options(args, name):
    return [args[i + 1] for i, a in enumerate(args) if a == name]


def pick(item, args):
    return {field: item.get(field) for field in option(args, "--json").split(",")}


def main():
    args = sys.argv[1:]
    with LOG.open("a") as handle:
        handle.write(json.dumps(args) + "\n")
    if os.environ.get("STUB_GH_FAIL"):
        sys.exit(os.environ["STUB_GH_FAIL"])
    data = json.loads(DATA.read_text())
    issues, pulls = data["issues"], data["pulls"]
    kind, verb, rest = args[0], args[1], args[2:]
    number = int(rest[0]) if rest and rest[0].isdigit() else None
    find = lambda rows: next(r for r in rows if r["number"] == number)  # noqa: E731
    labels = {l["name"] for i in issues for l in i["labels"]} | {"bug", "serpette:questions"} | set(data.get("labels", []))
    unknown = [name for flag in ("--label", "--add-label") for name in options(rest, flag) if name not in labels]
    if unknown and kind in ("issue", "pr"):
        sys.exit(f"could not add label: '{unknown[0]}' not found")
    if (kind, verb) == ("label", "list"):
        print(json.dumps([{"name": name} for name in sorted(labels)]))
    elif (kind, verb) == ("label", "create"):
        if rest[0] in labels:
            sys.exit(f'label with name "{rest[0]}" already exists; use `--force` to update its color and description')
        data.setdefault("labels", []).append(rest[0])
    elif (kind, verb) == ("pr", "review"):
        if os.environ.get("STUB_GH_OWN_PULLS") and "--comment" not in rest:
            sys.exit("failed to create review: GraphQL: Review Can not approve your own pull request (addPullRequestReview)")
        state = "APPROVED" if "--approve" in rest else "CHANGES_REQUESTED" if "--request-changes" in rest else "COMMENTED"
        find(pulls)["reviews"].append({"state": state, "body": Path(option(rest, "--body-file")).read_text()})
    elif (kind, verb) == ("issue", "list"):
        wanted = option(rest, "--label")
        print(json.dumps([pick(i, rest) for i in issues if wanted in [l["name"] for l in i["labels"]]]))
    elif (kind, verb) == ("issue", "view"):
        print(json.dumps(pick(find(issues), rest)))
    elif (kind, verb) == ("pr", "list"):
        print(json.dumps([pick(p, rest) for p in pulls]))
    elif (kind, verb) == ("pr", "view"):
        print(json.dumps(pick(find(pulls), rest)))
    elif (kind, verb) == ("issue", "close"):
        issue = find(issues)
        issue["state"] = "CLOSED"
        issue["comments"].append({"body": option(rest, "--comment", "")})
    elif (kind, verb) == ("issue", "edit"):
        issue = find(issues)
        if "--body-file" in rest:
            issue["body"] = Path(option(rest, "--body-file")).read_text()
        gone = options(rest, "--remove-label")
        issue["labels"] = [l for l in issue["labels"] if l["name"] not in gone] + [{"name": n} for n in options(rest, "--add-label")]
    elif (kind, verb) == ("issue", "create"):
        new = max([r["number"] for r in issues + pulls], default=0) + 1
        issues.append({"number": new, "title": option(rest, "--title"), "state": "OPEN", "comments": [],
                       "body": Path(option(rest, "--body-file")).read_text(),
                       "labels": [{"name": name} for name in options(rest, "--label")]})
        print(f"https://github.com/example/repo/issues/{new}")
    else:
        sys.exit(f"stub gh: unknown command {args}")
    DATA.write_text(json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
