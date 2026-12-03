#!/usr/bin/env python3
"""Audit a Methods/Experiments section against the real config, logs and code.

Stdlib only, offline and read-only.

Commands
  ingest  FILE [FILE ...] --out work/facts.json
  check   work/methods.json --facts work/facts.json --out work/qa.json
  finalize work/methods.json --facts work/facts.json --outdir /app/output [--case-id ID]
  selftest

The point: a number written in the section must be traceable to a value found in the
supplied material. Anything else is reported as unsourced rather than quietly kept.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA = "methods-audit/v1"

KEYVAL = re.compile(r"^\s*(?:-\s*)?([A-Za-z_][\w.\-]{1,60})\s*[:=]\s*(.+?)\s*$")
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
UNITS = ("%", "s", "ms", "h", "min", "GB", "MB", "KB", "K", "eV", "m", "mm", "cm",
         "nm", "µm", "uL", "mL", "L", "mg", "g", "kg", "M", "mM", "µM", "nM", "rpm")
VALUES = {"true", "false", "none", "null", "yes", "no"}

SECTIONS = {
    "steps": "ordered, executable procedure with inputs and outputs",
    "setup": "hardware, software versions, environment, seeds",
    "parameters": "named parameters with values and units",
    "data": "dataset name, version, size, splits, preprocessing",
    "baselines": "compared methods and whether the budget is equal",
    "reproducibility": "command, code version, data access",
    "limitations": "concrete failure modes and scope",
}


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# -------------------------------------------------------------------- ingest
def ingest_file(path: Path) -> list[dict]:
    facts: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        return [{"file": path.name, "error": str(exc)}]
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        m = KEYVAL.match(line)
        if m:
            fact = {"file": path.name, "line": lineno, "key": m.group(1), "value": m.group(2).strip().strip("\"',")}
            fact["numeric"] = [n for n in NUM.findall(fact["value"])]
            facts.append(fact)
            continue
        if stripped.lower() in VALUES or re.match(r"^[A-Za-z_][\w.\-]*$", stripped):
            facts.append({"file": path.name, "line": lineno, "value": stripped, "numeric": []})
    return facts


def cmd_ingest(args) -> int:
    facts: list[dict] = []
    for name in args.files:
        path = Path(name)
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.stat().st_size <= 2_000_000:
                    facts.extend(ingest_file(child))
        else:
            facts.extend(ingest_file(path))
    write_json(args.out, {"schema": SCHEMA, "facts": facts})
    keys = {f.get("key") for f in facts if f.get("key")}
    print(json.dumps({"out": args.out, "facts": len(facts), "keys": len(keys)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------- check
def values_index(facts: dict) -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for f in facts.get("facts", []):
        for key in (f.get("key"), None):
            if key:
                index.setdefault(key.lower(), set()).update(f.get("numeric") or [])
        for n in f.get("numeric") or []:
            index.setdefault("*", set()).add(n)
    return index


def check(doc: dict, facts: dict) -> list[dict]:
    issues: list[dict] = []
    index = values_index(facts)
    all_numbers = index.get("*", set())

    for name, purpose in SECTIONS.items():
        block = doc.get(name)
        if block is None:
            issues.append(issue("error", name, "missing_section", f"Missing '{name}': {purpose}"))
            continue
        body = block if isinstance(block, str) else json.dumps(block, ensure_ascii=False)
        if not body.strip():
            issues.append(issue("error", name, "empty_section", f"'{name}' is empty"))

    for p in doc.get("parameters", []) if isinstance(doc.get("parameters"), list) else []:
        issues.extend(parameter_issues(p, index))

    text = json.dumps(doc, ensure_ascii=False)
    for n in sorted(set(NUM.findall(json.dumps(doc.get("steps", ""), ensure_ascii=False)))):
        if n not in all_numbers:
            issues.append(issue("error", "steps", "unsourced_number",
                                f"Step value '{n}' does not appear anywhere in the supplied material"))
    for n in sorted(set(NUM.findall(json.dumps(doc.get("setup", ""), ensure_ascii=False)))):
        if n not in all_numbers:
            issues.append(issue("warning", "setup", "unsourced_setup_value",
                                f"Setup value '{n}' is not in the supplied material"))

    for b in doc.get("baselines") or []:
        if b.get("budget_equal") is None:
            issues.append(issue("warning", b.get("name"), "baseline_budget_unstated",
                                "State whether the baseline ran under the same budget"))
        if not (b.get("version") or "").strip():
            issues.append(issue("warning", b.get("name"), "baseline_version_missing",
                                "Baseline version/commit is needed for reproducibility"))

    repro = doc.get("reproducibility") or {}
    for field in ("command", "code_version", "data_access"):
        if isinstance(repro, dict) and not (repro.get(field) or "").strip():
            issues.append(issue("error", "reproducibility", f"missing_{field}",
                                f"Reproducibility needs '{field}'"))

    for gap in doc.get("gaps") or []:
        if not (gap.get("item") or "").strip():
            issues.append(issue("error", "gaps", "empty_gap", "Each open gap needs an item"))
        if not (gap.get("owner") or "").strip():
            issues.append(issue("warning", gap.get("item"), "gap_without_owner",
                                "Say who must confirm the missing detail"))
    return issues


def parameter_issues(p: dict, index: dict) -> list[dict]:
    out: list[dict] = []
    name = p.get("name") or "?"
    if not (p.get("value") or "").strip():
        out.append(issue("error", name, "parameter_without_value", "Parameter needs a value"))
    if not (p.get("source") or "").strip():
        out.append(issue("error", name, "parameter_without_source",
                         "Parameter must name the config/log/code line it comes from"))
    else:
        src = str(p["source"]).lower()
        key_match = re.search(r"([a-z_][\w.\-]{1,60})", src)
        if key_match and key_match.group(1) not in index and "*" not in index:
            out.append(issue("warning", name, "parameter_source_unverified",
                             "Parameter source names a key not found in the ingested material"))
    numbers = NUM.findall(str(p.get("value")))
    for n in numbers:
        if index and n not in index.get("*", set()):
            out.append(issue("error", name, "parameter_value_not_in_source",
                             f"Value '{n}' is not present in the ingested material"))
    dimensionless = any(k in str(p.get("name", "")).lower()
                       for k in ("rate", "ratio", "fraction", "probability", "weight", "coefficient", "alpha", "beta"))
    if not (p.get("unit") or "").strip() and numbers and not dimensionless and any(
            k in str(p.get("name", "")).lower() for k in ("epoch", "batch", "temperature", "size", "steps")):
        out.append(issue("warning", name, "unit_missing", "Numeric parameter has no unit"))
    return out


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


def counts(issues):
    by = {}
    for i in issues:
        by[i["code"]] = by.get(i["code"], 0) + 1
    return {"errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues), "by_code": by}


# -------------------------------------------------------------------- output
def render(doc: dict) -> str:
    lines = [f"# {doc.get('title') or 'Methods and experiments'}", ""]
    order = [("setup", "Experimental setup"), ("data", "Data"), ("steps", "Procedure"),
             ("parameters", "Parameters"), ("baselines", "Baselines and controls"),
             ("limitations", "Limitations of this setting")]
    for key, heading in order:
        value = doc.get(key)
        lines += [f"## {heading}", ""]
        if isinstance(value, str):
            lines += [value.strip(), ""]
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    lines.append(f"- **{item.get('name') or item.get('id') or 'item'}** — "
                                 f"{item.get('notes') or item.get('description') or ''}".rstrip(" —"))
                else:
                    lines.append(f"- {item}")
            lines.append("")
        else:
            lines += ["— not reported —", ""]
    lines += ["## Reproducibility checklist", ""]
    repro = doc.get("reproducibility") or {}
    for field in ("command", "code_version", "data_access", "seeds", "hardware"):
        lines.append(f"- **{field.replace('_', ' ')}**: {repro.get(field) or '— not reported —'}")
    gaps = doc.get("gaps") or []
    if gaps:
        lines += ["", "## Open questions for the authors", "",
                  "| Missing detail | Why it matters | Who must confirm |", "| --- | --- | --- |"]
        for g in gaps:
            lines.append(f"| {cell(g.get('item'))} | {cell(g.get('impact'))} | {cell(g.get('owner'))} |")
    return "\n".join(lines).rstrip() + "\n"


def render_params(doc: dict) -> str:
    rows = ["| Parameter | Value | Unit | Source | Scope |", "| --- | --- | --- | --- | --- |"]
    for p in doc.get("parameters") or []:
        if isinstance(p, dict):
            rows.append(f"| {cell(p.get('name'))} | {cell(p.get('value'))} | {cell(p.get('unit'))} | "
                        f"{cell(p.get('source'))} | {cell(p.get('scope'))} |")
    return "\n".join(rows) + "\n"


def cell(value) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def finalize(args) -> int:
    doc = read_json(args.doc)
    facts = read_json(args.facts) if Path(args.facts).exists() else {"facts": []}
    issues = check(doc, facts)
    stats = counts(issues)
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "methods.md").write_text(render(doc), encoding="utf-8")
    (out / "parameter-table.md").write_text(render_params(doc), encoding="utf-8")
    write_json(out / "methods.json", doc)
    write_json(out / "facts.json", facts)
    write_json(out / "qa.json", {"issues": issues, **stats})
    status = "failed" if stats["errors"] else args.status
    if status == "success" and stats["warnings"]:
        status = "partial"
    write_json(out / "result.json", {
        "case_id": args.case_id or doc.get("case_id") or "unknown",
        "status": status,
        "summary": {"parameters": len(doc.get("parameters") or []),
                    "baselines": len(doc.get("baselines") or []),
                    "open_gaps": len(doc.get("gaps") or []),
                    "ingested_facts": len(facts.get("facts") or []), **stats},
        "result": {"manuscript": "methods.md", "parameter_table": "parameter-table.md",
                   "ledger": "methods.json", "facts": "facts.json", "qa_file": "qa.json"},
        "sources": list(doc.get("sources") or []) or [
            {"file": f.get("file"), "locator": f"line {f.get('line')}"}
            for f in (facts.get("facts") or [])[:50] if f.get("file")],
        "uncertainties": list(doc.get("uncertainties") or [])
                        + [i["message"] for i in issues if i["severity"] == "warning"],
        "limitations": doc.get("limitations") or [
            "Values are checked for presence in the supplied material, not for being the values actually used.",
            "This ledger cannot confirm that the described procedure reproduces the reported numbers.",
        ],
        "change_records": doc.get("change_records") or [],
        "qa": stats,
    })
    print(json.dumps({"outdir": str(out), "status": status, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_check(args) -> int:
    doc = read_json(args.doc)
    facts = read_json(args.facts) if Path(args.facts).exists() else {"facts": []}
    issues = check(doc, facts)
    stats = counts(issues)
    write_json(args.out, {"issues": issues, **stats})
    print(json.dumps({"out": args.out, **stats}, ensure_ascii=False))
    return 1 if stats["errors"] else 0


def cmd_selftest(_args) -> int:
    facts = {"facts": [{"file": "config.yaml", "line": 3, "key": "epochs", "value": "40", "numeric": ["40"]},
                       {"file": "config.yaml", "line": 4, "key": "batch_size", "value": "32", "numeric": ["32"]}]}
    doc = {
        "setup": "Trained on one GPU for 40 epochs with batch size 32.",
        "steps": ["Load data.", "Train for 40 epochs.", "Evaluate once on the held-out split."],
        "data": "Synthetic split documented in the fixture.",
        "baselines": [{"name": "baseline", "version": "commit abc", "budget_equal": True}],
        "parameters": [{"name": "epochs", "value": "40", "unit": "", "source": "config.yaml epochs"},
                       {"name": "batch_size", "value": "32", "unit": "", "source": "config.yaml batch_size"}],
        "reproducibility": {"command": "python train.py", "code_version": "abc", "data_access": "fixture"},
        "limitations": "Single split only.",
        "gaps": [],
    }
    assert not [i for i in check(doc, facts) if i["severity"] == "error"], check(doc, facts)

    invented = json.loads(json.dumps(doc))
    invented["steps"].append("Train for 400 epochs.")
    assert "unsourced_number" in {i["code"] for i in check(invented, facts)}

    bad_param = json.loads(json.dumps(doc))
    bad_param["parameters"][0]["value"] = "400"
    assert "parameter_value_not_in_source" in {i["code"] for i in check(bad_param, facts)}

    no_repro = json.loads(json.dumps(doc))
    del no_repro["reproducibility"]["command"]
    assert "missing_command" in {i["code"] for i in check(no_repro, facts)}

    no_budget = json.loads(json.dumps(doc))
    del no_budget["baselines"][0]["budget_equal"]
    assert "baseline_budget_unstated" in {i["code"] for i in check(no_budget, facts)}

    print("selftest: PASS (unsourced number, parameter drift, reproducibility, baseline budget)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("ingest"); i.add_argument("files", nargs="+"); i.add_argument("--out", required=True)
    i.set_defaults(func=cmd_ingest)
    c = sub.add_parser("check"); c.add_argument("doc"); c.add_argument("--facts", required=True)
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_check)
    f = sub.add_parser("finalize"); f.add_argument("doc"); f.add_argument("--facts", required=True)
    f.add_argument("--outdir", required=True); f.add_argument("--case-id")
    f.add_argument("--status", default="success", choices=["success", "partial", "failed", "unable_to_judge"])
    f.set_defaults(func=finalize)
    t = sub.add_parser("selftest"); t.set_defaults(func=cmd_selftest)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"methods: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())