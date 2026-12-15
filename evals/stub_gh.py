#!/usr/bin/env python3
"""A stand-in for the `gh` CLI, for checks that must not touch the network.

Test equipment only: evals/test_backlog.py copies it to a temporary folder as `gh` and puts
that folder first on PATH. It keeps issues and pulls in the JSON file named by STUB_GH_DATA,
answers the handful of commands the scripts use in the shapes the real CLI returns, applies
writes to that file, and appends every call to STUB_GH_LOG. STUB_GH_FAIL makes every call fail
with that text, as an unauthenticated CLI does. Like the real one it refuses a label the
repository does not have, and with STUB_GH_OWN_PULLS it refuses a verdict on a pull request, as
GitHub does for the account that opened it. With STUB_GH_NO_GRAPHQL it refuses every command but
`gh api`, as a Claude Code cloud session does, and answers the REST calls the scripts fall back to.
"""
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

DATA, LOG = Path(os.environ["STUB_GH_DATA"]), Path(os.environ["STUB_GH_LOG"])


def option(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def options(args, name):
    return [args[i + 1] for i, a in enumerate(args) if a == name]


def pick(item, args):
    return {field: item.get(field) for field in option(args, "--json").split(",")}


def api(data, labels, args):
    """`gh api repos/{owner}/{repo}/<path> --method <M> [--input -]`, answered in the shapes REST returns."""
    issues, pulls = data["issues"], data["pulls"]
    url, method = urlsplit(args[0].removeprefix("repos/{owner}/{repo}/")), option(args, "--method", "GET")
    sent = json.loads(sys.stdin.read()) if "--input" in args else {}
    query = {key: values[0] for key, values in parse_qs(url.query).items()}
    route = re.fullmatch(r"(labels|issues|pulls)(?:/(\d+))?(?:/(comments|labels|files|reviews))?(?:/(.+))?", url.path)
    if not route:
        sys.exit(f"stub gh: unknown path {args}")
    kind, number, part, name = route.groups()
    page = lambda rows: rows[(int(query.get("page", 1)) - 1) * int(query.get("per_page", 30)):][:int(query.get("per_page", 30))]  # noqa: E731
    row = next((r for r in (pulls if kind == "pulls" else issues) if number and r["number"] == int(number)), None)
    if number and row is None:
        sys.exit("gh: Not Found (HTTP 404)")
    unknown = [n for n in sent.get("labels", []) if n not in labels]
    if unknown:
        sys.exit(f"gh: Validation Failed: label '{unknown[0]}' not found (HTTP 422)")
    as_issue = lambda i: {**i, "state": i["state"].lower()}  # noqa: E731
    what = (method, kind, bool(number), part)
    if what == ("GET", "labels", False, None):
        print(json.dumps(page([{"name": n} for n in sorted(labels)])))
    elif what == ("POST", "labels", False, None):
        if sent["name"] in labels:
            sys.exit("gh: Validation Failed (HTTP 422)")
        data.setdefault("labels", []).append(sent["name"])
    elif what == ("GET", "issues", False, None):
        print(json.dumps(page([as_issue(i) for i in issues if query["labels"] in [l["name"] for l in i["labels"]]])))
    elif what == ("POST", "issues", False, None):
        new = max([r["number"] for r in issues + pulls], default=0) + 1
        issues.append({"number": new, "title": sent["title"], "state": "OPEN", "comments": [], "body": sent["body"],
                       "labels": [{"name": n} for n in sent.get("labels", [])]})
        print(json.dumps({"number": new}))
    elif what == ("GET", "issues", True, None):
        print(json.dumps(as_issue(row)))
    elif what == ("PATCH", "issues", True, None):
        row.update({key: value.upper() if key == "state" else value for key, value in sent.items()})
    elif what == ("GET", "issues", True, "comments"):
        print(json.dumps(page(row["comments"])))
    elif what == ("POST", "issues", True, "comments"):
        row["comments"].append({"body": sent["body"]})
    elif what == ("POST", "issues", True, "labels"):
        row["labels"] += [{"name": n} for n in sent["labels"]]
    elif what == ("DELETE", "issues", True, "labels"):
        row["labels"] = [l for l in row["labels"] if l["name"] != unquote(name)]
    elif what == ("GET", "pulls", False, None):
        print(json.dumps(page([{"number": p["number"], "head": {"ref": p["headRefName"]}, "base": {"ref": p["baseRefName"]},
                                "state": "open" if p["state"] == "OPEN" else "closed", "body": p["body"],
                                "merged_at": "2026-07-01T00:00:00Z" if p["state"] == "MERGED" else None,
                                "merge_commit_sha": (p.get("mergeCommit") or {}).get("oid") or "0" * 40} for p in pulls])))
    elif what == ("GET", "pulls", True, None):
        print(json.dumps({"additions": row["additions"], "deletions": row["deletions"]}))
    elif what == ("GET", "pulls", True, "files"):
        print(json.dumps(page([{"filename": f["path"]} for f in row["files"]])))
    elif what == ("GET", "pulls", True, "reviews"):
        print(json.dumps(page(row["reviews"])))
    elif what == ("POST", "pulls", True, "reviews"):
        if os.environ.get("STUB_GH_OWN_PULLS") and sent["event"] != "COMMENT":
            sys.exit("gh: Unprocessable Entity: Review Can not approve your own pull request (HTTP 422)")
        row["reviews"].append({"state": {"APPROVE": "APPROVED", "COMMENT": "COMMENTED"}.get(sent["event"], sent["event"]), "body": sent["body"]})
    else:
        sys.exit(f"stub gh: unknown call {args}")
    return sent


def main():
    args = sys.argv[1:]
    data = json.loads(DATA.read_text()) if DATA.exists() else {"issues": [], "pulls": []}
    issues, pulls = data["issues"], data["pulls"]
    labels = {l["name"] for i in issues for l in i["labels"]} | {"bug", "serpette:questions"} | set(data.get("labels", []))
    if os.environ.get("STUB_GH_FAIL"):
        with LOG.open("a") as handle:
            handle.write(json.dumps(args) + "\n")
        sys.exit(os.environ["STUB_GH_FAIL"])
    if args[0] == "api":
        sent = api(data, labels, args[1:])
        with LOG.open("a") as handle:
            handle.write(json.dumps([*args, sent]) + "\n")
        DATA.write_text(json.dumps(data, indent=1))
        return
    with LOG.open("a") as handle:
        handle.write(json.dumps(args) + "\n")
    if os.environ.get("STUB_GH_NO_GRAPHQL"):
        sys.exit("HTTP 403: GitHub GraphQL is not available from Claude Code sessions; use the REST API")
    kind, verb, rest = args[0], args[1], args[2:]
    number = int(rest[0]) if rest and rest[0].isdigit() else None
    find = lambda rows: next(r for r in rows if r["number"] == number)  # noqa: E731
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
