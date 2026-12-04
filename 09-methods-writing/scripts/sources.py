#!/usr/bin/env python3
"""Cross-source consistency for a Methods/Experiments section.

The 写作09 rubric names two properties that a single-file audit cannot see:

    写得准 — 参数取值、数据集版本与划分、训练与评测条件是否与**配置文件、日志和代码**一致，
             有没有为了段落顺畅而补出的数值
    做得着 — 复现所需的版本、环境、随机种子和**命令**是否给全

`methods_audit.check` proves each written value exists *somewhere* in the material. That is
weaker than consistency: if `config.yaml` says `epochs: 40` and `train.log` says
`epochs=30`, both numbers exist, and the old checker accepted either. This module compares
the sources with each other and with the section:

  * **source conflicts** — the same key with different values in two material files is an
    error, with both `file:line` locators, until `resolved_by` says which one the section uses;
  * **material values only in the log** — a key that appears in the material but not in the
    parameter table is reported, so 写得全 is measured against the config rather than against
    the author's memory;
  * **command ↔ table agreement** — a flag in the reproduction command that disagrees with the
    parameter table is exactly how a reader fails to reproduce the paper;
  * **environment pinning** — framework and interpreter versions, data access, seed;
  * **statistical treatment** — a baseline comparison needs the metric and the dispersion or
    test, otherwise "outperforms" is an assertion;
  * **placeholders** — every `[待确认]` / `TODO` in the prose must have a matching gap entry.

Stdlib only, offline, read-only.
"""
from __future__ import annotations

import json
import re

PARAM_NAME = re.compile(
    r"(?:^|[._-])(epochs?|steps?|iterations?|lr|learning_rate|batch_size|batch|seed|"
    r"weight_decay|dropout|warmup|max_len|seq_len|hidden|layers?|heads?|dim|"
    r"temperature|threshold|momentum|optimizer|scheduler|precision|device|gpus?|workers?)$", re.I)

PLACEHOLDER = re.compile(r"\[(?:待确认|待补|tbd|todo|unknown|待核|待查)[^\]]*\]|\bTODO\b|\bTBD\b|待确认|待核实", re.I)

_ENV_PIN = re.compile(r"\b(?:python|pytorch|torch|tensorflow|jax|cuda|numpy|scipy|"
                      r"transformers|scikit-learn|sklearn|r|julia)\s*[<>=~!]*\s*\d+(?:\.\d+)+", re.I)

_STAT = re.compile(r"±|\\pm|\bstd\b|s\.?\s?d\.|\bCI\b|confidence|t-test|wilcoxon|anova|"
                   r"bootstrap|significan|p\s*[<=]\s*0?\.\d|标准差|置信区间|显著性|"
                   r"single run|one run|no dispersion|not measured|not reported", re.I)

_BUDGET_WORDS = re.compile(r"\b(?:same|equal|identical|matched|re-?tuned?|fair)\b|同预算|相同预算|等量", re.I)


def _values_by_key(facts: dict) -> dict[str, list[dict]]:
    """key -> every (file, line, value) that mentions it, normalised."""
    out: dict[str, list[dict]] = {}
    for f in facts.get("facts", []):
        key = str(f.get("key") or "").strip().lower()
        if not key:
            continue
        out.setdefault(key, []).append(
            {"file": f.get("file"), "line": f.get("line"), "value": str(f.get("value") or "").strip(),
             "numeric": f.get("numeric") or []})
    return out


def check_source_conflicts(doc: dict, facts: dict) -> list[dict]:
    """写得准: two material files disagreeing about one parameter."""
    issues: list[dict] = []
    by_key = _values_by_key(facts)
    resolved = {str(r.get("parameter") or r.get("key") or "").lower(): r
                for r in (doc.get("resolved_conflicts") or []) if isinstance(r, dict)}
    for key, entries in by_key.items():
        if not PARAM_NAME.search(key):
            continue
        values = {re.sub(r"\s+", "", e["value"]).lower() for e in entries if e["value"]}
        if len(values) < 2:
            continue
        locators = [f"{e['file']}:{e['line']} = {e['value']}" for e in entries]
        if key not in resolved:
            issues.append(issue("error", key, "parameter_source_conflict",
                                "The supplied material gives more than one value for this parameter; "
                                "say which one the section uses (add a resolved_conflicts entry) "
                                "instead of picking one silently", {"sources": locators}))
        elif not str(resolved[key].get("reason") or "").strip():
            issues.append(issue("warning", key, "conflict_resolution_without_reason",
                                "A resolved conflict must say why that source wins (newer run, "
                                "overriding flag, author confirmation)"))
    return issues


def check_material_coverage(doc: dict, facts: dict) -> list[dict]:
    """写得全: experimental keys the material states but the section never mentions."""
    issues: list[dict] = []
    by_key = _values_by_key(facts)
    written = {str(p.get("name") or "").lower() for p in doc.get("parameters") or []}
    blob = " ".join(str(p.get("name") or "") for p in doc.get("parameters") or [])
    blob += " " + " ".join(str(p.get("source") or "") for p in doc.get("parameters") or [])
    blob += " " + re.sub(r"\s+", " ", str(doc.get("setup") or ""))
    blob = blob.lower()
    for key, entries in by_key.items():
        m = PARAM_NAME.search(key)
        if not m:
            continue
        # compare on the parameter token, not the full key: `split_seed` in a dataset card and
        # `seed` in the config are the same thing to a reader.
        token = m.group(1).lower()
        if token in written or token in blob:
            continue
        first = entries[0]
        issues.append(issue("warning", key, "material_value_not_written",
                            "The material states this experimental value but the section never "
                            "mentions it; 写得全 is measured against the config, not memory",
                            {"source": f"{first['file']}:{first['line']} = {first['value']}"}))
    return issues


def check_command(doc: dict) -> list[dict]:
    """做得着: the reproduction command must agree with the parameter table."""
    issues: list[dict] = []
    repro = doc.get("reproducibility") or {}
    command = str(repro.get("command") or "")
    if not command.strip():
        return issues  # already reported by methods_audit as missing_command
    flags = dict(re.findall(r"--([A-Za-z][\w-]*)[\s=]+([^\s-][^\s]*)", command))
    params = {re.sub(r"[-_]", "", str(p.get("name") or "")).lower(): p
              for p in doc.get("parameters") or []}
    for flag, value in flags.items():
        norm = re.sub(r"[-_]", "", flag).lower()
        param = params.get(norm)
        if not param:
            continue
        table_value = re.sub(r"\s+", "", str(param.get("value") or ""))
        if re.sub(r"\s+", "", value) != table_value:
            issues.append(issue("error", flag, "command_parameter_mismatch",
                                f"the command passes --{flag} {value} but the parameter table says "
                                f"{table_value}; a reader following one of them will not reproduce the run",
                                {"command": f"--{flag} {value}", "table": table_value}))
    seeds = str(repro.get("seeds") or "")
    if seeds and not re.search(r"seed", command, re.I) and not re.search(r"seed", str(doc.get("setup")), re.I):
        issues.append(issue("warning", "reproducibility", "seed_not_in_command",
                            "A seed is reported but neither the command nor the setup says how it is set"))
    if re.search(r"<[a-z_ ]+>|\{[a-z_ ]+\}|\.\.\.", command):
        issues.append(issue("warning", "reproducibility", "command_has_placeholder",
                            "The command contains an unfilled placeholder; a reproduction command "
                            "must be runnable as written"))
    return issues


def check_environment(doc: dict) -> list[dict]:
    """做得着: versions, environment and data access must be pinned."""
    issues: list[dict] = []
    repro = doc.get("reproducibility") or {}
    env = str(repro.get("environment") or repro.get("env") or "")
    if not env.strip():
        issues.append(issue("error", "reproducibility", "environment_not_pinned",
                            "State the interpreter/framework versions and the container or image used"))
    elif not _ENV_PIN.search(env):
        issues.append(issue("warning", "reproducibility", "environment_without_version",
                            "Environment is named but no version number is pinned "
                            "(e.g. 'python 3.11, torch 2.3.1')"))
    for field, code in (("code_version", "code_version_unpinned"), ("data_access", "data_access_vague")):
        value = str(repro.get(field) or "")
        if value and len(value.strip()) < 4:
            issues.append(issue("warning", "reproducibility", code,
                                f"'{field}' is too short to be actionable"))
    hardware = str(repro.get("hardware") or "")
    if not hardware.strip():
        issues.append(issue("warning", "reproducibility", "hardware_missing",
                            "Hardware is needed to judge whether the runtime and batch size are reproducible"))
    return issues


def check_statistics(doc: dict) -> list[dict]:
    """对照实验: a comparable conclusion needs a metric, a dispersion and a budget statement."""
    issues: list[dict] = []
    for b in doc.get("baselines") or []:
        name = b.get("name") or "baseline"
        if not str(b.get("metric") or "").strip():
            issues.append(issue("warning", name, "baseline_metric_missing",
                                "Say which metric the comparison uses; 'better' is not a metric"))
        stat = str(b.get("statistics") or b.get("dispersion") or "")
        if not stat.strip():
            issues.append(issue("warning", name, "baseline_statistics_missing",
                                "State the dispersion or test (mean ± sd over n runs, CI, paired test) "
                                "so the comparison is a result rather than an assertion"))
        elif not _STAT.search(stat):
            issues.append(issue("warning", name, "statistics_not_quantified",
                                f"'{stat}' does not name a dispersion measure or test"))
        if b.get("budget_equal") is True and not _BUDGET_WORDS.search(
                str(b.get("notes") or "") + " " + stat):
            issues.append(issue("info", name, "budget_equality_unexplained",
                                "budget_equal is true but no note says what was equalised "
                                "(tuning trials, epochs, preprocessing)"))
    text = " ".join(str(doc.get(k) or "") for k in ("setup", "limitations", "seed_notes"))
    claims = re.search(r"outperform|better than|优于|超过|显著提升", json.dumps(doc, ensure_ascii=False), re.I)
    repeats = doc.get("repeats") or (doc.get("setup") or {}).get("repeats") if isinstance(
        doc.get("setup"), dict) else doc.get("repeats")
    if claims and not repeats and not _STAT.search(json.dumps(doc, ensure_ascii=False)):
        issues.append(issue("warning", "baselines", "superiority_claim_without_repeats",
                            "The text claims one method is better but no repeat count or dispersion "
                            "is reported; a single run cannot support that claim"))
    return issues


def check_placeholders(doc: dict) -> list[dict]:
    """说得住: anything left open in the prose must also be a gap the author can answer."""
    issues: list[dict] = []
    gap_text = " ".join(str(g.get("item") or "") for g in doc.get("gaps") or []).lower()
    for key in ("steps", "setup", "data", "parameters", "limitations", "baselines"):
        blob = json.dumps(doc.get(key), ensure_ascii=False)
        for m in PLACEHOLDER.finditer(blob):
            token = m.group(0)
            inner = re.sub(r"[\[\]]", "", token).strip().lower()
            if inner and inner not in gap_text and inner[:6] not in gap_text:
                issues.append(issue("warning", key, "placeholder_without_gap_entry",
                                    f"'{token}' is left open in the section but has no matching gaps "
                                    "entry; the author cannot see it in the question list"))
    return issues


def check_all(doc: dict, facts: dict) -> list[dict]:
    return (check_source_conflicts(doc, facts)
            + check_material_coverage(doc, facts)
            + check_command(doc)
            + check_environment(doc)
            + check_statistics(doc)
            + check_placeholders(doc))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    facts = {"facts": [
        {"file": "config.yaml", "line": 4, "key": "epochs", "value": "40", "numeric": ["40"]},
        {"file": "train.log", "line": 9, "key": "epochs", "value": "30", "numeric": ["30"]},
        {"file": "config.yaml", "line": 6, "key": "batch_size", "value": "64", "numeric": ["64"]},
        {"file": "config.yaml", "line": 7, "key": "weight_decay", "value": "0.01", "numeric": ["0.01"]},
    ]}
    doc = {
        "steps": [{"id": "s1", "action": "Load the split", "input": "raw ids", "output": "split"}],
        "setup": {"train": {"device": "1 GPU", "seed": "1234"}, "repeats": "3"},
        "parameters": [{"name": "epochs", "value": "40", "unit": "epochs",
                        "source": "config.yaml epochs"}],
        "data": [{"name": "S", "version": "v1", "size": "1k",
                  "splits": [{"name": "train", "fraction": 1.0, "purpose": "fit"}],
                  "split_method": "seeded 1234"}],
        "baselines": [{"name": "linear", "version": "abc", "budget_equal": True, "notes": "same split"}],
        "reproducibility": {"command": "python train.py --config config.yaml --epochs 30",
                            "code_version": "abc123", "data_access": "internal fixture",
                            "seeds": "1234"},
        "limitations": "Only on a single split.",
        "gaps": [{"item": "dataset version", "impact": "split cannot be rebuilt", "owner": "author"}],
    }
    for i in check_all(doc, facts):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
