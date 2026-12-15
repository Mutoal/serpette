#!/usr/bin/env python3
"""Check scripts/fast_lane.py against the cpg-analytics answer key. No model is involved.

  test_fast_lane.py WORKDIR     WORKDIR must not exist; the fixture repo is built there

Needs knip and vulture to be reachable (npx, and pipx or uvx), as scan.py does. The date is pinned
to the day after the fixture's last commit so the age rule gives the same answer on any day.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cpg_analytics as spec  # noqa: E402

ROOT = Path(__file__).parent.parent
TODAY = ["--today", "2026-12-03"]
failures = []


def expect(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(what)


def main():
    repo = Path(sys.argv[1])

    def run(*command, check=True):
        return subprocess.run(command, cwd=repo, capture_output=True, text=True, check=check)

    def lane(*extra):
        run(sys.executable, str(ROOT / "skills/serpette-run/scripts/fast_lane.py"), *TODAY, *extra)
        plan = json.loads((repo / ".serpette/fast_lane.json").read_text())
        taken = {g["group"]: [f"{i['path']} {i['name']}".strip() for i in g["items"]] for g in plan["groups"]}
        return plan, taken, {h["item"]: h["reason"] for h in plan["held"]}

    subprocess.run([sys.executable, str(ROOT / "evals/make_fixture_repo.py"), str(repo)], check=True, capture_output=True)
    run(sys.executable, str(ROOT / "skills/serpette-run/scripts/scan.py"), "--full")
    signals_file = repo / ".serpette/signals.json"
    signals = json.loads(signals_file.read_text())
    expect("scan ran every outside tool", not any(s["kind"] == "tooling" for s in signals))

    plan, taken, held = lane()
    expect("takes exactly the answer key's list", taken == spec.FAST_LANE_TAKE, json.dumps(taken))
    expect("holds everything the key says to hold", set(spec.FAST_LANE_HOLD) <= set(held), str(sorted(held)))
    expect("order_totals.py is held for its age", "within the last 14 days" in held.get("backend/app/order_totals.py", ""))
    first = (repo / ".serpette/fast_lane.json").read_bytes()
    lane()
    expect("a second run writes the same file", first == (repo / ".serpette/fast_lane.json").read_bytes())

    # The traps, as if a tool had flagged each one as unused.
    fake = [{"id": f"S-trap{n}", "kind": "dead-code", "source": "vulture", "subject": "", "locations": [where],
             "evidence": "unused function, 60% confidence"} for n, where in enumerate(
        [f"backend/app/retailer_adapters/{name}.py:8 parse_feed" for name in ("northmart", "valuco", "greenbasket")]
        + ["backend/app/pricing.py:7 round_shelf_price", "backend/app/pricing.py:13 round_invoice_amount",
           "backend/app/dates.py:9 week_start_for", "backend/app/config.py:5 RETAILER_ADAPTERS"])]
    signals_file.write_text(json.dumps(signals + fake))
    _, taken_with_traps, held = lane()
    trap_files = {path for trap in spec.TRAPS for path, _ in trap["keep"]}
    # A held dependency is recorded as "<manifest> <package>", so match a trap's file as a prefix too.
    trap_held = all(any(h == path or h.startswith((path + " ", path + ":")) for h in held) for path in trap_files)
    expect("flagged traps are all held", taken_with_traps == spec.FAST_LANE_TAKE and trap_held, str(sorted(held)))
    signals_file.write_text(json.dumps(signals))

    # Switch, cap, keep list.
    config = repo / ".serpette/config.yaml"
    original = config.read_text()
    for setting, test in [
        ("fast_lane: off\n", lambda p, t, h: not p["enabled"] and not t),
        ("fast_lane_max_lines: 20\n", lambda p, t, h: p["lines"] <= 20 and "backend/app/legacy_export.py" in h and bool(t)),
        ("fast_lane_keep: [pandas, frontend/src/components/PromoBanner.tsx]\n",
         lambda p, t, h: "backend-dependencies" not in t and len(t["frontend-code"]) == 1),
    ]:
        config.write_text(original + setting)
        expect(setting.strip(), test(*lane()))
    config.write_text(original)
    plan, taken, held = lane()

    # A correct branch passes the check; a branch that also touches a trap fails it.
    def check(group):
        result = run(sys.executable, str(ROOT / "skills/serpette-run/scripts/fast_lane.py"), "--check", group, check=False)
        return json.loads(result.stdout)

    def commit(message):
        run("git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", message)

    run("git", "checkout", "-q", "-b", "serpette/001-fast-frontend-code")
    run("git", "rm", "-q", "frontend/src/components/PromoBanner.tsx")
    target = repo / "frontend/src/utils/format.ts"
    target.write_text(target.read_text().split("\nexport function formatCaseWeightKg")[0])
    commit("remove")
    report = check("frontend-code")
    expect("check passes a correct branch", report["pass"] and report["lock"] == plan["groups"][2]["lock"], str(report))
    both = subprocess.run([sys.executable, str(ROOT / "skills/serpette-run/scripts/branch_check.py"), "serpette/001-fast-frontend-code", "--base", "main"],
                          cwd=repo, capture_output=True, text=True)
    expect("a correct removal branch passes the duplication and test-count checks", both.returncode == 0, both.stdout[-400:] + both.stderr)
    target.write_text(target.read_text().replace("toFixed(1)", "toFixed(2)"))
    commit("extra edit")
    expect("check fails when a line is added", not check("frontend-code")["pass"])
    run("git", "checkout", "-q", "main")
    _, taken, held = lane()
    expect("an open fast-lane branch holds its group", "frontend-code" not in taken and len(taken) == 3)

    run("git", "checkout", "-q", "-b", "serpette/002-fast-backend-code")
    run("git", "rm", "-q", "backend/app/legacy_export.py", "backend/app/retailer_adapters/valuco.py")
    commit("remove too much")
    expect("check fails when a trap file is deleted", not check("backend-code")["pass"])
    run("git", "checkout", "-q", "main")

    run("git", "checkout", "-q", "-b", "serpette/003-fast-frontend-dependencies")
    manifest = repo / "frontend/package.json"
    manifest.write_text("".join(l for l in manifest.read_text().splitlines(True) if "axios" not in l and "moment" not in l))
    commit("remove deps")
    expect("check passes removed dependencies", check("frontend-dependencies")["pass"])
    run("git", "checkout", "-q", "main")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
