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
            index.setdefault("*", set()).update(canonical_numbers(n))
    return index


def canonical_numbers(value: str) -> set[str]:
    """Every equivalent written form of one numeric value.

    `0.8` in a config and `80` in a split ratio (or `1,200` and `1200`) are the same fact;
    without this, a section that says "80/10/10 split" looks unsourced next to
    `train_fraction: 0.8`.
    """
    raw = str(value).strip().replace(",", "")
    out = {raw}
    try:
        f = float(raw)
    except ValueError:
        return out
    out.add(f"{f:g}")
    if 0 < f <= 1:
        out.add(f"{f * 100:g}")
    if f == int(f):
        out.add(str(int(f)))
    return out


def is_sourced(number: str, index: dict) -> bool:
    known = index.get("*", set())
    if not known:
        return True  # no material at all: cannot be checked, reported elsewhere
    return bool(canonical_numbers(number) & known)


def canon_text(text: str) -> str:
    """Strip thousands separators so `1,200` is read as 1200 and not as 1 and 200."""
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)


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
    for n in sorted(set(NUM.findall(canon_text(json.dumps(doc.get("steps", ""), ensure_ascii=False))))):
        if not is_sourced(n, index):
            issues.append(issue("error", "steps", "unsourced_number",
                                f"Step value '{n}' does not appear anywhere in the supplied material"))
    for n in sorted(set(NUM.findall(canon_text(json.dumps(doc.get("setup", ""), ensure_ascii=False))))):
        if not is_sourced(n, index):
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

    # rubric-shaped element checks (steps / datasets / setup / limitations / gaps)
    try:
        from completeness import check_all
    except ImportError:
        from .completeness import check_all
    existing = {(i["owner"], i["code"]) for i in issues}
    for extra in check_all(doc):
        if (extra["owner"], extra["code"]) not in existing:
            issues.append(extra)

    # 写得准 / 做得着: cross-source consistency, command agreement, environment, statistics
    try:
        from sources import check_all as sources_check
    except ImportError:
        from .sources import check_all as sources_check
    existing = {(i["owner"], i["code"]) for i in issues}
    for extra in sources_check(doc, facts):
        if (extra["owner"], extra["code"]) not in existing:
            issues.append(extra)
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
        if index and not is_sourced(n, index):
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
        elif key == "setup" and isinstance(value, dict):
            lines += _render_setup(value)
        elif key == "data" and isinstance(value, list):
            lines += _render_data(value)
        elif key == "steps" and isinstance(value, list):
            lines += _render_steps(value)
        elif key == "parameters" and isinstance(value, list):
            lines += _render_parameters(value)
        elif key == "baselines" and isinstance(value, list):
            lines += _render_baselines(value)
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
    for field in ("command", "code_version", "environment", "data_access", "seeds", "hardware"):
        lines.append(f"- **{field.replace('_', ' ')}**: {repro.get(field) or '— not reported —'}")
    resolved = doc.get("resolved_conflicts") or []
    if resolved:
        lines += ["", "## Conflicting sources and how they were resolved", "",
                  "| Parameter | Which source the section follows | Why |", "| --- | --- | --- |"]
        for r in resolved:
            lines.append(f"| {cell(r.get('parameter') or r.get('key'))} | "
                         f"{cell(r.get('used_source') or r.get('source'))} | {cell(r.get('reason'))} |")
    gaps = doc.get("gaps") or []
    if gaps:
        lines += ["", "## Open questions for the authors", "",
                  "| Missing detail | Why it matters | Who must confirm |", "| --- | --- | --- |"]
        for g in gaps:
            lines.append(f"| {cell(g.get('item'))} | {cell(g.get('impact'))} | {cell(g.get('owner'))} |")
    return "\n".join(lines).rstrip() + "\n"


def _render_setup(setup: dict) -> list[str]:
    out: list[str] = []
    for phase in ("train", "validation", "test"):
        block = setup.get(phase)
        if not block:
            out.append(f"- **{phase}**: — not reported —")
            continue
        if isinstance(block, dict):
            parts = "; ".join(f"{k} = {v}" for k, v in block.items() if str(v).strip())
        else:
            parts = str(block)
        out.append(f"- **{phase}**: {parts}")
    repeats = setup.get("repeats")
    if repeats not in (None, ""):
        out.append(f"- **repeats**: {repeats}")
    out.append("")
    return out


def _render_data(items: list) -> list[str]:
    out: list[str] = []
    for ds in items:
        if not isinstance(ds, dict):
            out.append(f"- {ds}")
            continue
        out.append(f"- **{ds.get('name') or 'dataset'}** (version {ds.get('version') or '—'}), "
                   f"size {ds.get('size') or '—'}; split by {ds.get('split_method') or '—'}.")
        for s in ds.get("splits") or []:
            if isinstance(s, dict):
                out.append(f"  - {s.get('name')}: {s.get('fraction')} — {s.get('purpose') or 'no purpose stated'}")
    out.append("")
    return out


def _render_steps(steps: list) -> list[str]:
    out: list[str] = []
    for i, s in enumerate(steps, start=1):
        if not isinstance(s, dict):
            out.append(f"{i}. {s}")
            continue
        out.append(f"{i}. {s.get('action') or '—'}")
        out.append(f"   - input: {s.get('input') or '—'}; output: {s.get('output') or '—'}"
                   + (f"; check: {s.get('judgement')}" if s.get("judgement") else ""))
    out.append("")
    return out


def _render_parameters(params: list) -> list[str]:
    out: list[str] = []
    for p in params:
        if not isinstance(p, dict):
            out.append(f"- {p}")
            continue
        unit = p.get("unit") or "-"
        out.append(f"- `{p.get('name')}` = {p.get('value')} {unit}"
                   f" (source: {p.get('source') or '—'}; scope: {p.get('scope') or '—'})")
    out.append("")
    out.append("Full table with every source locator: `parameter-table.md`.")
    out.append("")
    return out


def _render_baselines(items: list) -> list[str]:
    out: list[str] = []
    for b in items:
        if not isinstance(b, dict):
            out.append(f"- {b}")
            continue
        out.append(f"- **{b.get('name') or 'baseline'}** (version {b.get('version') or '—'}); "
                   f"metric {b.get('metric') or '—'}; dispersion {b.get('statistics') or '—'}; "
                   f"equal budget: {b.get('budget_equal')}"
                   + (f" — {b.get('notes')}" if b.get("notes") else ""))
    out.append("")
    return out


def render_params(doc: dict) -> str:
    rows = ["| Parameter | Value | Unit | Source | Scope |", "| --- | --- | --- | --- | --- |"]
    for p in doc.get("parameters") or []:
        if isinstance(p, dict):
            rows.append(f"| {cell(p.get('name'))} | {cell(p.get('value'))} | {cell(p.get('unit'))} | "
                        f"{cell(p.get('source'))} | {cell(p.get('scope'))} |")
    baselines = [b for b in (doc.get("baselines") or []) if isinstance(b, dict)]
    if baselines:
        rows += ["", "| Baseline | Version | Metric | Dispersion / test | Equal budget | What was equalised |",
                 "| --- | --- | --- | --- | --- | --- |"]
        for b in baselines:
            rows.append(f"| {cell(b.get('name'))} | {cell(b.get('version'))} | {cell(b.get('metric'))} | "
                        f"{cell(b.get('statistics') or b.get('dispersion'))} | "
                        f"{cell(b.get('budget_equal'))} | {cell(b.get('notes'))} |")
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
        "setup": {"train": {"device": "1 GPU", "seed": "1234"},
                   "validation": {"seed": "1234", "split": "dev"},
                   "test": {"seed": "1234", "split": "held-out"},
                   "repeats": 3},
        "steps": [{"id": "s1", "action": "Load the train split", "input": "train split file",
                    "output": "in-memory tensors"},
                   {"id": "s2", "action": "Train for 40 epochs", "input": "tensors",
                    "output": "checkpoint", "judgement": "stop on plateau"},
                   {"id": "s3", "action": "Evaluate once on the held-out split",
                    "input": "checkpoint", "output": "metrics.json"}],
        "data": [{"name": "SyntheticSet", "version": "v1", "size": "1k",
                   "split_method": "seeded shuffle, seed 1234",
                   "splits": [{"name": "train", "fraction": 0.8, "purpose": "fit"},
                              {"name": "test", "fraction": 0.2, "purpose": "final evaluation"}]}],
        "baselines": [{"name": "baseline", "version": "commit abc", "budget_equal": True,
                        "metric": "macro F1",
                        "statistics": "mean ± sd over 3 runs",
                        "notes": "same split, same tuner budget, identical preprocessing"}],
        "parameters": [{"name": "epochs", "value": "40", "unit": "epochs", "source": "config.yaml epochs"},
                       {"name": "batch_size", "value": "32", "unit": "samples", "source": "config.yaml batch_size"}],
        "reproducibility": {"command": "python train.py --epochs 40 --batch_size 32",
                            "code_version": "abc1234",
                            "data_access": "fixture", "seeds": "1234", "hardware": "1 GPU",
                            "environment": "python 3.11, torch 2.3.1, cuda 12.1"},
        "limitations": "Results hold only on a single seeded split; no ablation of component B.",
        "gaps": [{"item": "dataset version", "impact": "split cannot be rebuilt", "owner": "author"}],
    }
    assert not [i for i in check(doc, facts) if i["severity"] == "error"], check(doc, facts)

    invented = json.loads(json.dumps(doc))
    invented["steps"].append({"id": "s4", "action": "Train for 400 epochs", "input": "x", "output": "y"})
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

    vague = json.loads(json.dumps(doc))
    vague["limitations"] = "There are some limitations; future work will address them."
    assert "limitations_boilerplate" in {i["code"] for i in check(vague, facts)}

    unstructured = json.loads(json.dumps(doc))
    unstructured["data"] = "Synthetic split."
    assert "dataset_not_structured" in {i["code"] for i in check(unstructured, facts)}

    no_version = json.loads(json.dumps(doc))
    no_version["data"][0]["version"] = ""
    assert "dataset_without_version" in {i["code"] for i in check(no_version, facts)}

    # --- cross-source consistency (sources.py)
    conflicting = {"facts": facts["facts"] + [
        {"file": "train.log", "line": 9, "key": "epochs", "value": "30", "numeric": ["30"]}]}
    assert "parameter_source_conflict" in {i["code"] for i in check(doc, conflicting)}

    resolved = json.loads(json.dumps(doc))
    resolved["resolved_conflicts"] = [{"parameter": "epochs",
                                       "reason": "the 30-epoch log line is a resumed run; the config value is the one used"}]
    assert "parameter_source_conflict" not in {i["code"] for i in check(resolved, conflicting)}

    unwritten = {"facts": facts["facts"] + [
        {"file": "config.yaml", "line": 7, "key": "weight_decay", "value": "0.01", "numeric": ["0.01"]}]}
    assert "material_value_not_written" in {i["code"] for i in check(doc, unwritten)}

    command_drift = json.loads(json.dumps(doc))
    command_drift["reproducibility"]["command"] = "python train.py --epochs 30 --batch_size 32"
    assert "command_parameter_mismatch" in {i["code"] for i in check(command_drift, facts)}

    no_env = json.loads(json.dumps(doc))
    del no_env["reproducibility"]["environment"]
    assert "environment_not_pinned" in {i["code"] for i in check(no_env, facts)}

    vague_env = json.loads(json.dumps(doc))
    vague_env["reproducibility"]["environment"] = "standard deep learning stack"
    assert "environment_without_version" in {i["code"] for i in check(vague_env, facts)}

    no_stat = json.loads(json.dumps(doc))
    del no_stat["baselines"][0]["statistics"]
    assert "baseline_statistics_missing" in {i["code"] for i in check(no_stat, facts)}

    no_metric = json.loads(json.dumps(doc))
    del no_metric["baselines"][0]["metric"]
    assert "baseline_metric_missing" in {i["code"] for i in check(no_metric, facts)}

    open_placeholder = json.loads(json.dumps(doc))
    open_placeholder["steps"].append({"id": "s5", "action": "Rescale to [待确认：目标分布]",
                                      "input": "tensors", "output": "tensors"})
    assert "placeholder_without_gap_entry" in {i["code"] for i in check(open_placeholder, facts)}

    print("selftest: PASS (unsourced number, parameter drift, reproducibility, baseline budget, "
          "vague limitation, unstructured dataset, missing dataset version, source conflict, "
          "conflict resolution, unwritten config value, command drift, environment pinning, "
          "baseline metric/statistics, open placeholder)")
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