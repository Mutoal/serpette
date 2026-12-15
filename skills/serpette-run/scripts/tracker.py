"""Where findings live: the local files under .serpette/, or GitHub through the `gh` CLI.

backlog.py, change_budget.py and scan.py hold the rules and ask a tracker for the facts, so the
rules are the same on every platform. Both trackers give:

  issues()                     dicts with id, title, labels, state (open or closed), parent, body
  pulls(base)                  dicts with issue, branch, base, status (open, merged, declined, elsewhere
                               or missing),
                               files (open pulls) and fresh (merged, and something is still to close)
  reviewed(issue_id)           a verifier has left a review
  mark_merged(pull)            remember that a person merged it
  close(issue, note)           close with a note saying why
  open_issue(title, body, labels)  a new issue with those labels; returns its id
  review(issue, passed, text)  the verifier's verdict: the review where this tracker keeps reviews, and the labels
  replace_in_body(issue, old, new)
  own_merged_lines(since)      lines that serpette's own merged branches changed since a commit
  issue_text(number)           everything written in one issue, "" when there is none
  ledger_texts()               the same for each issue labelled serpette:ledger

A tracker that cannot be reached raises TrackerError. It is never replaced by another one.
"""
import datetime as dt
import json
import re
import subprocess
import tempfile
from pathlib import Path

STATE = Path(".serpette")
PARENT = re.compile(r"\A\s*Part of #(\d+)")
SCOPE_LABEL = "serpette:scope/"
STAGE_LABELS = ["serpette:verified", "serpette:in-progress", "serpette:specified", "serpette:planned",
                "serpette:confirmed", "serpette:hypothesis"]


def step_of(issue):
    """The issue it is a step of, or "". Steps are a list inside the finding's issue; earlier versions
    opened an issue for each, with a parent and no stage label, and those still close with their parent.
    A child that has a stage is a finding split off from another, and goes its own way."""
    return "" if set(issue.get("labels", [])) & set(STAGE_LABELS) else issue.get("parent", "")
CLOSES = re.compile(r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)")


class TrackerError(Exception):
    pass


def after_review(passed):
    """(labels to add, labels to take off) once a verifier has given its verdict."""
    if passed:
        return ["serpette:verified"], ["serpette:in-progress", "serpette:specified", "serpette:blocked"]
    return ["serpette:blocked"], []


class Unsupported(TrackerError):
    """The platform has no tracker these scripts can read. Not a failure of one that they can."""


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def merged(branch, base):
    """True when the base has the branch's commits, or its content (a squash merge)."""
    if git("merge-base", "--is-ancestor", branch, base).returncode == 0:
        return True
    files = git("diff", "--name-only", f"{base}...{branch}").stdout.split()
    return bool(files) and git("diff", "--quiet", base, branch, "--", *files).returncode == 0


def load(folder):
    """Files with a `---` header, as dicts with the header fields, `path` and `body`."""
    items = []
    for path in sorted((STATE / folder).glob("*.md")):
        parts = path.read_text().split("---", 2)
        if len(parts) < 3:
            continue
        item = {"path": path, "body": parts[2]}
        for line in parts[1].splitlines():
            key, sep, value = line.partition(":")
            if sep:
                item[key.strip()] = value.strip()
        item["labels"] = [l.strip() for l in item.get("labels", "").strip("[]").split(",") if l.strip()]
        items.append(item)
    return items


def set_field(item, key, value):
    """Rewrite one header line and nothing else."""
    head, body = item["path"].read_text().split("---", 2)[1:]
    head = re.sub(rf"(?m)^{key}:.*$", f"{key}: {value}", head, count=1)
    item["path"].write_text(f"---{head}---{body}")
    item[key] = value


class Local:
    problems = ()

    def issues(self):
        return load("issues")

    def unrecorded(self, pulls, base):
        """A pull file for each `serpette/` branch that has none. The branch is the change that waits for a
        person, whether or not the phase that cut it remembered the file: without one a finished change reads
        as unfinished and takes a place in every later run. A numbered branch belongs to that issue; a
        fast-lane branch to the open fast-lane issue of its group."""
        known = {p.get("branch", "") for p in pulls}
        lanes = {}
        for issue in load("issues"):
            group = re.search(r"fast_lane\.py --check ([\w.-]+)", issue["body"])
            if group and "serpette:fast-lane" in issue["labels"] and issue.get("state") == "open":
                lanes["fast-" + group.group(1)] = issue.get("id", "")
        for branch in git("for-each-ref", "--format=%(refname:short)", "refs/heads/serpette/").stdout.split():
            if branch in known:
                continue
            number = re.match(r"serpette/(\d+)-", branch)
            issue = number.group(1).zfill(3) if number else next((i for suffix, i in lanes.items() if branch.endswith(suffix)), "")
            name = issue if issue and not (STATE / "pulls" / f"{issue}.md").exists() else re.sub(r"[^a-z0-9]+", "-", branch.lower()).strip("-")
            (STATE / "pulls").mkdir(parents=True, exist_ok=True)
            (STATE / "pulls" / f"{name}.md").write_text(
                f"---\nissue: {issue}\nbranch: {branch}\nbase: {base}\nbase_commit: {git('merge-base', base, branch).stdout.strip()}\n"
                f"status: open\n---\n\nWritten by the tracker script from the branch: no phase recorded this change.\n")

    def pulls(self, base):
        self.unrecorded(load("pulls"), base)
        pulls = load("pulls")
        for pull in pulls:
            branch = pull.get("branch", "")
            pull["issue"] = pull.get("issue", "")[:3] if pull.get("issue", "")[:3].isdigit() else ""
            pull["fresh"] = False
            pull.setdefault("status", "open")  # a pull file written without the line: the branch decides
            pull.setdefault("files", [])
            if pull["status"] != "open":
                continue
            if git("rev-parse", "--verify", "-q", branch).returncode != 0:
                pull["status"] = "missing"
            elif merged(branch, pull.get("base") or base):
                pull["status"], pull["fresh"] = "merged", True
            else:
                pull["files"] = git("diff", "--name-only", f"{base}...{branch}").stdout.split()
        return pulls

    def reviewed(self, issue_id):
        return (STATE / "reviews" / f"{issue_id}.md").exists()

    def mark_merged(self, pull):
        set_field(pull, "status", "merged")

    def close(self, issue, note):
        set_field(issue, "state", "closed")
        with issue["path"].open("a") as handle:
            handle.write(f"\n### sync, {dt.date.today().isoformat()}\n{note}\n")

    def open_issue(self, title, body, labels=("serpette:hypothesis",)):
        number = max([int(i["id"]) for i in load("issues") if i.get("id", "").isdigit()], default=0) + 1
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
        (STATE / "issues").mkdir(parents=True, exist_ok=True)
        (STATE / "issues" / f"{number:03d}-{slug}.md").write_text(
            f"---\nid: {number:03d}\ntitle: {title}\nlabels: [{', '.join(labels)}]\nstate: open\nparent:\n---\n\n"
            f"{body}\n\n## Comments\n")
        return f"{number:03d}"

    def review(self, issue, passed, text):
        (STATE / "reviews").mkdir(parents=True, exist_ok=True)
        (STATE / "reviews" / f"{issue['id']}.md").write_text(f"{text.strip()}\n\n{'approved' if passed else 'changes requested'}\n")
        add, remove = after_review(passed)
        set_field(issue, "labels", "[" + ", ".join([l for l in issue["labels"] if l not in add + remove] + add) + "]")

    def replace_in_body(self, issue, old, new):
        issue["path"].write_text(issue["path"].read_text().replace(old, new, 1))

    def own_merged_lines(self, since):
        total = 0
        for pull in load("pulls"):
            branch = pull.get("branch", "")
            if git("rev-parse", "--verify", "-q", branch).returncode != 0 \
                    or not merged(branch, "HEAD") or merged(branch, since):
                continue
            for row in git("diff", "--numstat", f"{since}...{branch}").stdout.splitlines():
                added, deleted, _ = row.split("\t", 2)
                total += 0 if added == "-" else int(added) + int(deleted)
        return total

    def _texts(self):
        return {p.name.split("-")[0]: p.read_text(encoding="utf-8", errors="ignore")
                for p in sorted((STATE / "issues").glob("*.md"))}

    def held_by_others(self):
        return {}  # the local tracker has no list of other people's open work

    def issue_text(self, number):
        return self._texts().get(str(number).zfill(3), "")

    def ledger_texts(self):
        return [text for text in self._texts().values() if "serpette:ledger" in text]


def gh(*args):
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True)
    except FileNotFoundError:
        raise TrackerError("the gh CLI is not installed; platform is github") from None
    if done.returncode != 0:
        reason = (done.stderr.strip().splitlines() or ["no message"])[0]
        raise TrackerError(f"gh {' '.join(args[:2])} failed: {reason}")
    return done.stdout


def gh_file(text, *args):
    """Run gh with a text passed as a file, so no quoting can change it."""
    with tempfile.NamedTemporaryFile("w", suffix=".md") as handle:
        handle.write(text)
        handle.flush()
        return gh(*args, "--body-file", handle.name)


def said(item):
    return "\n".join([item.get("body") or ""] + [c.get("body") or "" for c in item.get("comments") or []])


class GitHub:
    """Issues are those carrying a serpette: label. A pull is a pull request from a `serpette/` branch,
    and belongs to the issue its body closes. A finding split off from another starts its body with
    `Part of #N`."""

    def __init__(self, scope_name=""):
        self.problems, self._issues, self._pulls, self._detail = [], None, None, {}
        # Several scopes can share one repository: a named scope owns the issues carrying its label,
        # and a run with no scope name owns those carrying none.
        self.scope_label, self._held = f"{SCOPE_LABEL}{scope_name}" if scope_name else "", {}

    def issues(self):
        if self._issues is None:
            found = {}
            # Asked label by label: the search index can lag behind an issue opened a moment ago.
            labels = [l["name"] for l in json.loads(gh("label", "list", "--limit", "1000", "--json", "name"))]
            for label in sorted(l for l in labels if l.startswith("serpette:")):
                rows = json.loads(gh("issue", "list", "--label", label, "--state", "all", "--limit", "1000",
                                     "--json", "number,title,body,labels,state"))
                for row in rows:
                    scopes = [l["name"] for l in row["labels"] if l["name"].startswith(SCOPE_LABEL)]
                    if scopes != ([self.scope_label] if self.scope_label else []):
                        continue
                    parent = PARENT.match(row.get("body") or "")
                    found[row["number"]] = {
                        "id": str(row["number"]), "title": row["title"], "state": row["state"].lower(),
                        "labels": [l["name"] for l in row["labels"]], "body": row.get("body") or "",
                        "parent": parent.group(1) if parent else ""}
            self._issues = [found[number] for number in sorted(found)]
        return self._issues

    def pulls(self, base=None):
        if self._pulls is not None:
            return self._pulls
        rows = json.loads(gh("pr", "list", "--state", "all", "--limit", "1000", "--json",
                             "number,headRefName,baseRefName,state,body,closingIssuesReferences,mergeCommit,"
                             "additions,deletions"))
        files = {row["number"]: [f["path"] for f in row.get("files") or []] for row in json.loads(
            gh("pr", "list", "--state", "open", "--limit", "1000", "--json", "number,state,files")) if row.get("state", "OPEN") == "OPEN"}
        still_open = {number for i in self.issues() if i["state"] == "open" for number in (i["id"], step_of(i))}
        ours = {i["id"] for i in self.issues()}
        base = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        pulls = []
        for row in sorted(rows, key=lambda r: r["number"]):
            named = [str(r["number"]) for r in row.get("closingIssuesReferences") or []] \
                or CLOSES.findall(row.get("body") or "")
            if not row["headRefName"].startswith("serpette/") or (named and named[0] not in ours):
                # A colleague's pull request, or another scope's: not ours to sort, but while it is open
                # the files it changes are not ours to change either.
                if row["state"] == "OPEN" and row["baseRefName"] == base:
                    self._held.update({path: row["headRefName"] for path in files.get(row["number"], [])})
                continue
            status = {"MERGED": "merged", "OPEN": "open"}.get(row["state"], "declined")
            if status == "merged" and row["baseRefName"] != base:
                status = "elsewhere"  # not in the base branch, so not done; a person chose this, so not ours to redo
                self.problems.append(f"pull {row['number']} ({row['headRefName']}) was merged into "
                                     f"{row['baseRefName']}, not {base}: its finding is left alone")
            pull = {"number": row["number"], "issue": named[0] if named else "", "branch": row["headRefName"],
                    "base": row["baseRefName"], "status": status, "fresh": status == "merged" and bool(named) and named[0] in still_open,
                    "lines": row["additions"] + row["deletions"], "commit": (row.get("mergeCommit") or {}).get("oid")}
            if not named and status == "open":
                self.problems.append(f"pull {row['number']} ({row['headRefName']}) names no issue: "
                                     f"put `Closes #N` in its body")
            if status == "open":
                pull["files"] = files.get(row["number"], [])
            pulls.append(pull)
        self._pulls = pulls
        return pulls

    def _view(self, number):
        if number not in self._detail:
            self._detail[number] = json.loads(gh("pr", "view", str(number), "--json", "files,reviews"))
        return self._detail[number]

    def held_by_others(self):
        """File -> the branch of an open pull request, not one of this scope's, that changes it."""
        self.pulls()
        return self._held

    def reviewed(self, issue_id):
        return any(self._view(p["number"])["reviews"] for p in self.pulls()
                   if p["issue"] == issue_id and p["status"] == "open")

    def mark_merged(self, pull):
        pass  # GitHub already knows

    def close(self, issue, note):
        gh("issue", "close", issue["id"], "--comment", note)
        issue["state"] = "closed"

    def ensure_labels(self, names):
        """gh refuses a label the repository does not have, and a repository new to serpette has none of them."""
        have = {l["name"] for l in json.loads(gh("label", "list", "--limit", "1000", "--json", "name"))}
        for name in names:
            if name and name not in have:
                gh("label", "create", name)

    def open_issue(self, title, body, labels=("serpette:hypothesis",)):
        self.ensure_labels([*labels, self.scope_label])
        url = gh_file(body + "\n", "issue", "create", "--title", title,
                      *[part for label in [*labels, self.scope_label] if label for part in ("--label", label)])
        return url.strip().rsplit("/", 1)[-1]

    def review(self, issue, passed, text):
        pull = next((p for p in self.pulls() if p["issue"] == issue["id"] and p["status"] == "open"), None)
        if pull is None:
            raise TrackerError(f"no open pull request closes #{issue['id']}, so there is nothing to review")
        try:
            gh_file(text, "pr", "review", str(pull["number"]), "--approve" if passed else "--request-changes")
        except TrackerError:  # GitHub takes no verdict from the account that opened the pull request: say it as a comment
            gh_file(f"{text.strip()}\n\nVerdict: {'approved' if passed else 'changes requested'}.\n", "pr", "review", str(pull["number"]), "--comment")
        self._detail.pop(pull["number"], None)
        add, remove = after_review(passed)
        self.ensure_labels(add)
        gh("issue", "edit", issue["id"], *[part for label in add for part in ("--add-label", label)],
           *[part for label in remove if label in issue["labels"] for part in ("--remove-label", label)])

    def replace_in_body(self, issue, old, new):
        issue["body"] = issue["body"].replace(old, new, 1)
        gh_file(issue["body"], "issue", "edit", issue["id"])

    def own_merged_lines(self, since):
        inside = lambda commit, tip: git("merge-base", "--is-ancestor", commit, tip).returncode == 0  # noqa: E731
        return sum(p["lines"] for p in self.pulls()
                   if p["status"] == "merged" and p["commit"] and inside(p["commit"], "HEAD")
                   and not inside(p["commit"], since))

    def questions(self):
        """Body and comments of the open questions issue, or None when there is none."""
        mine = [i for i in self.issues() if i["state"] == "open" and "serpette:questions" in i["labels"]]
        if not mine:
            return None
        row = json.loads(gh("issue", "view", mine[0]["id"], "--json", "body,comments"))
        return row.get("body") or "", [c.get("body") or "" for c in row.get("comments") or []]

    def issue_text(self, number):
        try:
            return said(json.loads(gh("issue", "view", str(number), "--json", "body,comments")))
        except TrackerError:
            return ""

    def ledger_texts(self):
        return [said(json.loads(gh("issue", "view", issue["id"], "--json", "body,comments")))
                for issue in self.issues() if "serpette:ledger" in issue["labels"]]


def tracker(config):
    if config["platform"] == "local":
        return Local()
    if config["platform"] == "github":
        return GitHub(config["scope_name"])
    raise Unsupported(f"earlier findings are read on the local and github platforms only; platform is {config['platform']}")
