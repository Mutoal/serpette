#!/usr/bin/env python3
"""The name, version, description and keywords must match in every manifest, since each host reads its own.
The pitch is written once and repeated: no manifest or marketplace file may fall back to the old wording."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
files = [".claude-plugin/plugin.json", "plugin.json", "package.json"]
data = [json.loads((ROOT / f).read_text()) for f in files]
NPM_SCOPE = "@mutoal/"  # the npm package is published under the organisation; the plugin name has no scope
names = [d.get("name", "").removeprefix(NPM_SCOPE) if f == "package.json" else d.get("name") for f, d in zip(files, data)]
problems = [f"{key} differs: " + ", ".join(f"{f}={d.get(key)!r}" for f, d in zip(files, data))
            for key in ("version", "description", "keywords") if len({json.dumps(d.get(key)) for d in data}) > 1]
if len(set(names)) > 1 or not data[2].get("name", "").startswith(NPM_SCOPE):
    problems.append("name differs: " + ", ".join(f"{f}={d.get('name')!r}" for f, d in zip(files, data))
                    + f" (package.json should be {NPM_SCOPE}<plugin name>)")
if data[2].get("publishConfig", {}).get("access") != "public":
    problems.append("package.json needs publishConfig.access public, or the scoped package publishes as private")
pitch = data[0].get("description", "")
for f in files + [".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json"]:
    text = (ROOT / f).read_text().lower()
    problems += [f"{f} says `{word}`: the pitch is duplicate code and conflicting rules" for word in ("prune", "bloat") if word in text]
market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
if market["plugins"][0].get("description") != pitch:
    problems.append(".claude-plugin/marketplace.json: the plugin's description differs from the manifests'")
for word in ("codex", "cursor"):  # no run has been recorded on either; a keyword is a claim
    if word in data[0].get("keywords", []):
        problems.append(f"keyword `{word}`: add it when a run on it is recorded in evals/RESULTS.md")
print("\n".join(problems) or "manifests agree")
sys.exit(1 if problems else 0)
