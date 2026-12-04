#!/usr/bin/env python3
"""Element-level completeness for a Methods/Experiments section, checked against the rubric.

The challenge names six things that must all be present and sourced:
    steps, setup, parameters, datasets & splits, baselines, reproducibility & limitations
plus two properties:
    "写得准" — every value must be traceable to config/log/code
    "说得住" — every gap must be an explicit question for the author

`methods_audit.check` already rejects unsourced numbers. This module adds the *shape*
checks: a step without input/output/judgement, a dataset without version or split ratios,
a training/validation/test block that mixes conditions, a limitation written as boilerplate,
and a repeat count that is never stated.

Stdlib only, offline.
"""
from __future__ import annotations

import re

# "避免套话" — limitation phrases that say nothing about the failure mode
VAGUE_LIMITATION = re.compile(
    r"future work|there are (?:some |certain )?limitations|limited by (?:time|resources|data)|"
    r"may not generali[sz]e|could be improved|not perfect|有待改进|存在不足|受条件限制|未来可|有待完善|"
    r"仍然存在(?:一些)?问题|具有一定的局限性", re.I)

# a limitation is concrete when it names a condition, a scope or a failure mode
CONCRETE_MARKERS = re.compile(
    r"\b(?:single|one|only|because|when|if|under|absent|without|no |fails?|breaks|degrades?|"
    r"cannot|does not|unable|restricted|limited to|only on|at most|up to)\b|"
    r"仅|只|单一|当|若|仅在|无法|不适用|失效|退化|上限|最多|受制于", re.I)

STEP_FIELDS = ("action", "input", "output")


def check_steps(steps: list) -> list[dict]:
    issues = []
    for i, step in enumerate(steps or [], start=1):
        if isinstance(step, str):
            issues.append(issue("warning", f"step{i}", "step_is_plain_sentence",
                                "A step given as prose cannot be executed item by item; "
                                "split it into action / input / output / judgement"))
            continue
        sid = step.get("id") or f"step{i}"
        missing = [f for f in STEP_FIELDS if not str(step.get(f) or "").strip()]
        if missing:
            issues.append(issue("error", sid, "step_incomplete",
                                f"Step lacks {', '.join(missing)}", {"missing": missing}))
        action = str(step.get("action") or "")
        if re.search(r"\b(?:and then|, then|after that)\b|，然后|，再", action):
            issues.append(issue("warning", sid, "step_packs_several_actions",
                                "One step packs several operations; a reader cannot tell what "
                                "state each expects"))
        if not str(step.get("judgement") or "").strip() and re.search(
                r"\b(?:check|verify|validate|confirm|assert|ensure)\b|\bif\b|评估|判断|检查|校验", action, re.I):
            issues.append(issue("warning", sid, "step_judgement_missing",
                                "The action mentions a check but no pass/fail criterion is given"))
    return issues


def check_datasets(data) -> list[dict]:
    issues = []
    items = data if isinstance(data, list) else ([data] if data else [])
    if not items:
        return [issue("error", "data", "no_dataset_entry",
                      "Dataset must be described as a structured entry, not only prose")]
    for i, ds in enumerate(items, start=1):
        if not isinstance(ds, dict):
            issues.append(issue("error", f"dataset{i}", "dataset_not_structured",
                                "Dataset needs name/version/size/splits as fields"))
            continue
        name = ds.get("name") or f"dataset{i}"
        for field in ("name", "version", "size"):
            if not str(ds.get(field) or "").strip():
                issues.append(issue("error", name, f"dataset_without_{field}",
                                    f"Dataset is missing '{field}'; without it the split cannot be rebuilt"))
        splits = ds.get("splits")
        if not splits:
            issues.append(issue("error", name, "dataset_without_splits",
                                "State the split ratios and the randomisation method"))
        else:
            ratios = [s.get("fraction") for s in splits if isinstance(s, dict)]
            numeric = [r for r in ratios if isinstance(r, (int, float))]
            if numeric and abs(sum(numeric) - 1.0) > 0.011 and abs(sum(numeric) - 100) > 1.1:
                issues.append(issue("warning", name, "split_ratios_do_not_sum",
                                    "Split fractions do not add to 1 (or 100%)", {"fractions": ratios}))
            for s in splits:
                if isinstance(s, dict) and not str(s.get("purpose") or "").strip():
                    issues.append(issue("warning", name, "split_without_purpose",
                                        "Each subset must say what it is for (train/validation/test/…)"))
            if not re.search(r"seed|random|stratified|shuffle|随机|种子", str(ds.get("split_method") or ""), re.I):
                issues.append(issue("warning", name, "split_method_unstated",
                                    "How the split was formed (seed, stratification, ordering) is not stated"))
    return issues


def check_setup(setup) -> list[dict]:
    issues = []
    if not isinstance(setup, dict):
        return [issue("error", "setup", "setup_not_structured",
                      "Setup must separate train / validation / test conditions as fields")]
    for phase in ("train", "validation", "test"):
        block = setup.get(phase)
        if not block:
            issues.append(issue("warning", "setup", f"{phase}_condition_missing",
                                f"No separate {phase} condition; conditions are easy to mix up"))
            continue
        if isinstance(block, dict):
            # include the field NAMES: a seed is usually written as seed: 1234, and the value
            # alone would look like an unsourced number rather than a declared seed.
            blob = " ".join(f"{k} {v}" for k, v in block.items())
        else:
            blob = str(block)
        if not re.search(r"seed|种子", blob, re.I):
            issues.append(issue("warning", "setup", f"{phase}_seed_missing",
                                f"{phase} conditions do not state a random seed"))
    if not re.search(r"repeat|n\s*=|trials?|runs?\b|重复|次", str(setup), re.I):
        issues.append(issue("warning", "setup", "repeat_count_missing",
                            "The number of repetitions is not stated; a single run cannot support "
                            "a variance claim"))
    return issues


def check_limitations(text: str) -> list[dict]:
    if not str(text or "").strip():
        return [issue("error", "limitations", "limitations_empty",
                      "Limitations must name the conditions under which the result does not hold")]
    issues = []
    if VAGUE_LIMITATION.search(text):
        issues.append(issue("warning", "limitations", "limitations_boilerplate",
                            "Phrase is generic ('future work', 'some limitations'); name the failure mode"))
    if not CONCRETE_MARKERS.search(text):
        issues.append(issue("warning", "limitations", "limitations_not_concrete",
                            "No concrete scope or failure condition found (e.g. 'only on single "
                            "split', 'fails when n < 30')"))
    return issues


def check_gaps(gaps: list) -> list[dict]:
    issues = []
    for i, gap in enumerate(gaps or [], start=1):
        gid = gap.get("item") or f"gap{i}"
        if not str(gap.get("item") or "").strip():
            issues.append(issue("error", gid, "gap_without_item", "Gap entry needs the missing detail"))
        if not str(gap.get("owner") or "").strip():
            issues.append(issue("warning", gid, "gap_without_owner",
                                "Say who must confirm it (author / reviewer / experiment owner)"))
        if not str(gap.get("impact") or "").strip():
            issues.append(issue("warning", gid, "gap_without_impact",
                                "Say what breaks if the detail stays missing (e.g. 'split cannot be rebuilt')"))
    return issues


def check_all(doc: dict) -> list[dict]:
    issues = []
    issues += check_steps(doc.get("steps"))
    issues += check_datasets(doc.get("data"))
    issues += check_setup(doc.get("setup"))
    issues += check_limitations(doc.get("limitations"))
    issues += check_gaps(doc.get("gaps"))
    return issues


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    demo = {
        "steps": [{"id": "s1", "action": "Train the model, then evaluate on the test split",
                   "input": "train split", "output": "checkpoint"}],
        "data": [{"name": "SyntheticSet", "version": "", "size": "1k", "splits": [
            {"name": "train", "fraction": 0.7, "purpose": "fit"}, {"name": "test", "fraction": 0.2,
                                                                   "purpose": ""}]}],
        "setup": {"train": {"device": "1 GPU"}},
        "limitations": "There are some limitations and future work will address them.",
        "gaps": [{"item": "dataset version"}],
    }
    for i in check_all(demo):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
