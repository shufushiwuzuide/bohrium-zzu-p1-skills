#!/usr/bin/env python3
"""Decomposition granularity and evidence minimality for the Nanopublication rubric.

The rubric names four properties with a measurable core:

    拆得细 — 一段结论拆成若干各自可判真假的断言，保留条件与限定范围，处理并列与因果
    对得上 — 每条断言有最小充分证据片段，且片段位置可指出；区分直接证据与间接推论
    追得回 — 断言、证据、论文、作者、年份、版本的链路完整
    读得懂 — 导出结构符合字段约定，下游程序无需人工清洗

`nanopub.check` already enforces controlled relations, verbatim quotes, provenance fields and
a confidence enum. This module adds what it could not see:

  * **复合断言检测** — a claim joining two predicates with coordination or causal connectives
    is one paragraph in one field, which is the failure the rubric calls 把整段话塞进一个字段;
  * **条件丢失** — a comparative or numeric claim with no dataset/split/condition qualifier;
  * **证据最小性** — a quote that is the whole paragraph (not the minimal span) or one that
    spans several sentences is reported, so evidence can be checked rather than skimmed;
  * **链路完整性** — evidence.source_id must match the provenance identifier, so an assertion
    cannot point at a different paper than the one it claims;
  * **受控词表覆盖** — the export must declare its field dictionary and relation vocabulary so a
    downstream reader does not have to guess.

Stdlib only, offline.
"""
from __future__ import annotations

import re

# coordination / causal connectives that usually join two checkable claims
COMPOUND = re.compile(
    r";|\band\b(?!\s*(?:co-)?authors?)|、|并且|而且|同时|此外|以及|"
    r"\b(?:because|therefore|thus|hence|so that|resulting in|leading to)\b|"
    r"因此|从而|所以|进而|导致", re.I)

COMPARATIVE = {"OUTPERFORMS", "UNDERPERFORMS", "COMPARABLE_TO", "CAUSES", "CORRELATES_WITH",
               "SUPPORTS", "CONTRADICTS", "MEASURED_AS", "REPORTS"}

CONDITION = re.compile(
    r"\b(?:on|in|under|for|with|when|at|across|compared|versus|vs\.?)\b|"
    r"\b(?:dataset|split|sample|n\s*=|seed|dose|concentration|temperature|budget|epoch|"
    r"condition|setting|baseline|metric)\b|"
    r"在|条件下|数据集|样本|相对于|相比|指标|设置", re.I)

SENTENCE_SPLIT = re.compile(r"(?<=[.!?。！？])\s+|(?<=[；;])")


def check_compound(assertions: list[dict]) -> list[dict]:
    """拆得细: one assertion must carry one checkable claim."""
    issues: list[dict] = []
    for a in assertions:
        aid = a.get("id") or "?"
        text = str(a.get("text") or "")
        if len(text) > 300:
            issues.append(issue("warning", aid, "assertion_too_long_for_one_claim",
                                "Assertion exceeds 300 characters; a single claim usually does not "
                                "need that much, and a long assertion hides several claims"))
        hits = COMPOUND.findall(text)
        if len(hits) >= 2 or (hits and len(text) > 80):
            issues.append(issue("error", aid, "compound_assertion",
                                "Assertion joins several claims; split it so each can be judged "
                                "true or false on its own",
                                {"connectives": list(dict.fromkeys(hits))[:5]}))
        if text.count(".") > 1 and not re.search(r"\d\.\d", text):
            issues.append(issue("warning", aid, "multi_sentence_assertion",
                                "Assertion spans more than one sentence; that is a paragraph in one "
                                "field, not a single claim"))
    return issues


def check_conditions(assertions: list[dict]) -> list[dict]:
    """保留条件和限定范围: a comparative or numeric claim needs its scope."""
    issues: list[dict] = []
    for a in assertions:
        aid = a.get("id") or "?"
        relation = str(a.get("relation") or "")
        text = str(a.get("text") or "")
        qualifiers = a.get("qualifiers") or {}
        has_scope = bool(qualifiers) or CONDITION.search(text)
        if relation in COMPARATIVE and not has_scope:
            issues.append(issue("error", aid, "claim_without_scope",
                                f"A {relation} claim states no dataset, metric or condition, so it "
                                "cannot be checked or reused"))
        if re.search(r"\bmore\b|\bless\b|\bbetter\b|\bhigher\b|\blower\b|更|优于|高于|低于", text, re.I) \
                and not qualifiers.get("metric"):
            issues.append(issue("warning", aid, "comparison_without_metric",
                                "Comparison claim does not name the metric it compares on"))
    return issues


def check_evidence_minimality(assertions: list[dict], source: dict) -> list[dict]:
    """对得上: the quote must be the minimal span, and must not be the whole paragraph."""
    issues: list[dict] = []
    blocks = {b["id"]: b for b in source.get("blocks", [])}
    for a in assertions:
        aid = a.get("id") or "?"
        for ev in a.get("evidence") or []:
            pid = ev.get("paragraph_id")
            quote = str(ev.get("quote") or "").strip()
            block = blocks.get(pid)
            if not block:
                continue
            para = str(block.get("text") or "").strip()
            if quote and para and quote == para:
                issues.append(issue("warning", aid, "evidence_is_whole_paragraph",
                                    f"Evidence quotes the entire paragraph '{pid}'; quote only the "
                                    "sentence or clause that carries the claim"))
            sentences = [s for s in SENTENCE_SPLIT.split(quote) if s.strip()]
            if len(sentences) > 2:
                issues.append(issue("warning", aid, "evidence_spans_many_sentences",
                                    f"Evidence spans {len(sentences)} sentences; the minimal "
                                    "supporting span is usually one"))
            if para and quote and len(quote) > 0.8 * len(para):
                issues.append(issue("warning", aid, "evidence_too_broad",
                                    "Evidence covers most of the paragraph, so it does not "
                                    "isolate what supports the claim"))
    return issues


def check_chain(assertions: list[dict], doc: dict) -> list[dict]:
    """追得回: assertion → evidence → paper must be one chain."""
    issues: list[dict] = []
    identifier = str((doc.get("provenance") or {}).get("identifier") or "").strip()
    for a in assertions:
        aid = a.get("id") or "?"
        for ev in a.get("evidence") or []:
            sid = str(ev.get("source_id") or "").strip()
            if identifier and sid and sid != identifier:
                issues.append(issue("error", aid, "source_id_mismatch",
                                    f"Evidence points at '{sid}' but provenance declares "
                                    f"'{identifier}'; the chain is broken"))
    declared = set(doc.get("vocabulary") or [])
    if not declared:
        issues.append(issue("warning", "export", "vocabulary_not_declared",
                            "Export should declare the relation vocabulary so a downstream reader "
                            "does not have to guess the allowed values"))
    fields = doc.get("field_dictionary")
    if not fields:
        issues.append(issue("warning", "export", "field_dictionary_missing",
                            "Export should carry a field dictionary (读得懂): names, types and "
                            "meaning of every field"))
    return issues


def check_all(doc: dict, source: dict) -> list[dict]:
    assertions = doc.get("assertions") or []
    return (check_compound(assertions)
            + check_conditions(assertions)
            + check_evidence_minimality(assertions, source)
            + check_chain(assertions, doc))


def issue(severity, owner, code, message, details=None):
    x = {"severity": severity, "owner": owner, "code": code, "message": message}
    if details is not None:
        x["details"] = details
    return x


if __name__ == "__main__":
    source = {"blocks": [{"id": "p0001-b001", "page": 1, "readable": True,
                          "text": "Model A outperforms Model B by 2.5% on set C, and it is also "
                                  "cheaper to train."}]}
    doc = {
        "provenance": {"identifier": "10.1000/xyz"},
        "assertions": [{
            "id": "a001", "relation": "OUTPERFORMS", "subject": "Model A", "object": "Model B",
            "text": "Model A outperforms Model B by 2.5% on set C, and it is also cheaper to train.",
            "confidence": "direct", "qualifiers": {},
            "evidence": [{"source_id": "10.9999/other", "paragraph_id": "p0001-b001",
                          "quote": "Model A outperforms Model B by 2.5% on set C, and it is also cheaper to train.",
                          "kind": "direct"}],
        }],
    }
    for i in check_all(doc, source):
        print(f"[{i['severity']}] {i['owner']}: {i['code']} — {i['message']}")
