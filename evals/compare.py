"""Compare matching labeled cases. Small-set engineering gate, not online quality."""

import argparse, json
from pathlib import Path


def compare(old, new):
    before = {c["id"]: c for c in old["offline_cases"]}
    after = {c["id"]: c for c in new["offline_cases"]}
    matched = [
        i for i in before if i in after and before[i]["query"] == after[i]["query"]
    ]
    regressed = [i for i in matched if before[i]["passed"] and not after[i]["passed"]]
    missing = [i for i in before if i not in matched]
    result = {
        "scope": "matching_curated_offline_cases_not_production_quality",
        "baseline_tests": old["unit_integration_tests"],
        "candidate_tests": new["unit_integration_tests"],
        "matched_cases": len(matched),
        "regressed_case_ids": regressed,
        "missing_or_changed_cases": missing,
        "baseline_hit_at_5": old["evidence_hit_at_5"],
        "candidate_hit_at_5": new["evidence_hit_at_5"],
        "baseline_local_p95_ms": old["local_case_latency_p95_ms"],
        "candidate_local_p95_ms": new["local_case_latency_p95_ms"],
    }
    result["gate_passed"] = bool(
        new["unit_passed"]
        and not regressed
        and not missing
        and new["unit_integration_tests"] >= old["unit_integration_tests"]
        and new["evidence_hit_at_5"] >= old["evidence_hit_at_5"]
    )
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("baseline")
    p.add_argument("candidate")
    p.add_argument("--output", default="evals/comparison.json")
    a = p.parse_args()
    r = compare(
        json.loads(Path(a.baseline).read_text(encoding="utf-8")),
        json.loads(Path(a.candidate).read_text(encoding="utf-8")),
    )
    Path(a.output).write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(r, ensure_ascii=False, indent=2))
    if not r["gate_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
