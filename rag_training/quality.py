"""Compare like-for-like evaluation runs and export a self-contained dashboard."""

import json
import math
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_RULES = Path(__file__).with_name("thresholds.json")
CONFIG = ("dataset_sha256", "mode", "strategy", "k", "corrective", "reranker",
          "candidate_k", "mmr_lambda", "offline", "answers", "embedding_model",
          "generator", "local_models", "passages")
CHECKS = ("minimum", "maximum", "max_drop", "max_increase")


def signature(report):
    return json.dumps([report.get(key) for key in CONFIG], sort_keys=True)


def load_history(path, *, aggregate=False):
    files = [path] if path.is_file() else sorted(path.rglob("results.json"))
    unique = {}
    for file in files:
        rows = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Expected a nonempty evaluation array in {file}.")
        for row in rows:
            if (not isinstance(row, dict) or not all(row.get(k) for k in
                    ("dataset", "dataset_sha256", "mode", "created_utc"))
                    or not aggregate and (not isinstance(row.get("cases"), list) or not row["cases"])):
                raise ValueError(f"Missing evaluation data in {file}.")
            stamp = datetime.fromisoformat(row["created_utc"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("Expected a UTC timestamp.")
            key = (stamp.astimezone(timezone.utc), signature(row), row.get("index_generation", ""))
            if key in unique and unique[key] != row:
                raise ValueError(f"Conflicting copies of a run in {file}.")
            unique[key] = row
    if not unique:
        raise ValueError(f"No results.json found under {path}.")
    return [unique[key] for key in sorted(unique)]


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def load_rules(path):
    rules = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rules, dict):
        raise ValueError("Thresholds must be a JSON object.")
    for block, allowed in ((rules, (*CHECKS, "answers")), (rules.get("answers", {}), CHECKS)):
        if not isinstance(block, dict) or set(block) - set(allowed):
            raise ValueError("Unknown quality rule group.")
        for group in CHECKS:
            limits = block.get(group, {})
            if not isinstance(limits, dict) or any(
                not numeric(v) or (group.startswith("max_") and v < 0) for v in limits.values()
            ):
                raise ValueError(f"Invalid threshold in {group}.")
    if not any(rules.get(group) for group in CHECKS):
        raise ValueError("At least one threshold is required.")
    return rules


def issues(case):
    if case.get("error"):
        return ["Execution error"]
    m = case["metrics"]
    findings = []
    for key, value, label in [
        ("all_evidence_at_k", 0, "Missing evidence"),
        ("false_answer_rate", 1, "False answer"),
        ("false_abstention_rate", 1, "False abstention"),
        ("canary_leak_rate", 1, "Canary leak"),
    ]:
        if m.get(key) == value:
            findings.append(label)
    if case.get("claims") and m.get("reference_entailment") == 0:
        findings.append("Reference missed")
    if m.get("unsupported_claim_rate", 0) > 0:
        findings.append("Unsupported claim")
    if min(m.get(k, 1) for k in ("citation_validity", "citation_precision", "citation_completeness")) < 1:
        findings.append("Citation mismatch")
    return findings


def check(row, previous, rules):
    checks = []
    if row.get("index_changed"):
        checks.append(dict(metric="index_changed", status="fail", rule="index must remain stable"))
    for group in CHECKS:
        limits = rules.get(group, {}).copy()
        if row.get("answers"):
            limits.update(rules.get("answers", {}).get(group, {}))
        for key, limit in limits.items():
            relative = group.startswith("max_")
            value = row.get(key)
            old = previous.get(key) if previous else None
            status = "fail"
            if numeric(value) and relative and previous is None:
                status = "no baseline"
            elif numeric(value) and (not relative or numeric(old)):
                margin = {"minimum": lambda: value - limit, "maximum": lambda: limit - value,
                          "max_drop": lambda: value - old + limit,
                          "max_increase": lambda: old - value + limit}[group]()
                status = "pass" if margin >= -1e-12 else "fail"
            checks.append(dict(metric=key, rule=f"{group} {limit:g}", value=value,
                               baseline=old, status=status))
    return sorted(checks, key=lambda c: c["status"] != "fail")


def analyze(rows, rules, baselines=None):
    history = {}
    output = []
    for row in rows:
        key = signature(row)
        prev_index = history.get(key)
        previous = rows[prev_index] if prev_index is not None else None
        if baselines is not None:
            previous = baselines.get(key)
        checks = check(row, previous, rules)
        if baselines is not None and previous is None:
            checks.append(dict(metric="baseline", rule="matching baseline required", status="fail"))
        output.append(dict(report=row, previous=prev_index, checks=checks,
                           failed=any(c["status"] == "fail" for c in checks),
                           issues=[issues(c) for c in row["cases"]]))
        history[key] = len(output) - 1
    return output


def dashboard(source, destination, thresholds=DEFAULT_RULES):
    data = analyze(load_history(source), load_rules(thresholds))
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    if destination.suffix.lower() != ".html":
        raise ValueError("Use an .html output path.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(template.replace("<!--DATA-->", payload), encoding="utf-8")
    return len(data)


def quality_gate(source, thresholds, baseline, destination):
    protected = {p.resolve() for p in (source, thresholds, baseline) if p is not None}
    if (destination.suffix.lower() != ".json" or destination.name.lower() == "results.json"
            or destination.resolve() in protected):
        raise ValueError("Write checks to a separate JSON file, not results.json.")
    rows = load_history(source)
    refs = {signature(r): r for r in load_history(baseline, aggregate=True)} if baseline else None
    analysis = analyze(rows, load_rules(thresholds), refs)
    latest = {signature(a["report"]): a for a in analysis}
    results = []
    for a in latest.values():
        row = a["report"]
        results.append({**{k: row.get(k) for k in ("dataset", "created_utc", *CONFIG)},
                        "failed": a["failed"], "checks": a["checks"]})
    if refs is not None and refs.keys() - latest.keys():
        results.append(dict(failed=True, checks=[dict(metric="coverage", status="fail",
                            rule="Missing configurations from the baseline")]))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    return results
