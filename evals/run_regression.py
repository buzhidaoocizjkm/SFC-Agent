"""Executable integration suite + labeled OFFLINE routing/evidence evaluation.

Does not claim external LLM accuracy, live availability or production SLOs.
"""

import argparse
import contextlib
import io
import json
from pathlib import Path
import platform
import os
import tempfile
import time
import unittest

import numpy as np
from fastapi.testclient import TestClient
from api.main import create_app

CASES = [
    {
        "query": "统计SFC Spearman",
        "intent": "method",
        "contains": "Spearman",
        "title": "统计SFC与项目默认",
    },
    {
        "query": "图谐波 √R² 输出",
        "intent": "method",
        "contains": "√R²",
        "title": "图谐波实际输出",
    },
    {
        "query": "通信 PCA 34",
        "intent": "method",
        "contains": "34",
        "title": "通信模型实现",
    },
    {
        "query": "NaN Inf 排查",
        "intent": "method",
        "contains": "回查",
        "title": "矩阵NaN和Inf排查",
    },
    {"query": "zxqvnotindocs", "intent": "method", "contains": "未找到"},
    {"query": "开始计算全部模型", "intent": "configure", "contains": "确认"},
    {"query": "查询结果", "intent": "results", "contains": "run_id"},
    {"query": "解释失败原因", "intent": "diagnostics", "contains": "run_id"},
]


def evaluate(online=False):
    if online and (
        os.getenv("SFC_MODEL_MODE") != "openai_compatible"
        or any(
            not os.getenv(k)
            for k in ["SFC_LLM_MODEL", "SFC_LLM_BASE_URL", "SFC_LLM_API_KEY"]
        )
    ):
        raise ValueError(
            "Online smoke requires explicit model configuration; do not enable without API budget approval."
        )
    suite = unittest.defaultTestLoader.discover(
        str(Path(__file__).resolve().parents[1] / "tests"), pattern="test_*.py"
    )
    stream = io.StringIO()
    start = time.perf_counter()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    cases = []
    lat = []
    with tempfile.TemporaryDirectory() as root:
        app = create_app(root)
        db = app.state.db
        user = db.issue_user("evaluation")
        h = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as client:
            pid = client.post(
                "/projects", headers=h, json={"name": "offline_eval"}
            ).json()["id"]
            if online:
                client.patch(
                    "/projects/" + pid + "/settings",
                    headers=h,
                    json={"allow_external_llm": True},
                )
            source_ids = {s["title"]: s["id"] for s in db.list("source", pid)}
            for i, case in enumerate(CASES):
                t = time.perf_counter()
                response = client.post(
                    "/projects/" + pid + "/chat",
                    headers=h,
                    json={"message": case["query"]},
                )
                ms = (time.perf_counter() - t) * 1000
                lat.append(ms)
                answer = response.json()
                correct = (
                    response.status_code == 200
                    and answer.get("intent") == case["intent"]
                    and case["contains"] in answer.get("answer", "")
                )
                hit = None
                if case.get("title"):
                    events = db.events(pid, answer["trace_id"])
                    selected = [
                        d
                        for e in events
                        if e["stage"] == "rag.retrieve"
                        for d in e["data"]["selected_ids"]
                    ]
                    hit = any(
                        d.startswith(source_ids[case["title"]] + ":") for d in selected
                    )
                    correct &= hit
                cases.append(
                    {
                        "id": i + 1,
                        "query": case["query"],
                        "passed": bool(correct),
                        "actual_intent": answer.get("intent"),
                        "evidence_hit_at_5": hit,
                        "latency_ms": ms,
                        "trace_id": answer.get("trace_id"),
                    }
                )
    return {
        "scope": (
            "optional_configured_model_smoke_not_expert_semantic_eval"
            if online
            else "local_synthetic_ASGI_tests_and_offline_rule_router_extractive_rag"
        ),
        "python": platform.python_version(),
        "unit_integration_tests": result.testsRun,
        "unit_failures": len(result.failures),
        "unit_errors": len(result.errors),
        "unit_passed": result.wasSuccessful(),
        "unit_skipped": len(result.skipped),
        "skipped_tests": [
            {"test": str(test), "reason": reason} for test, reason in result.skipped
        ],
        "prompt_hashes": {
            f.name: __import__("hashlib").sha256(f.read_bytes()).hexdigest()
            for f in (Path(__file__).resolve().parents[1] / "prompts").glob("*.txt")
        },
        "offline_cases": cases,
        "offline_case_pass_rate": sum(c["passed"] for c in cases) / len(cases),
        "evidence_hit_at_5": sum(
            c["evidence_hit_at_5"] for c in cases if c["evidence_hit_at_5"] is not None
        )
        / sum(c["evidence_hit_at_5"] is not None for c in cases),
        "local_case_latency_p95_ms": float(np.percentile(lat, 95)),
        "latency_sample_count": len(lat),
        "elapsed_seconds": time.perf_counter() - start,
        "external_llm_evaluated": online,
        "external_api_cost": None,
        "production_task_success_rate": None,
        "production_p95": None,
        "production_tool_semantic_accuracy": None,
        "limitations": [
            "small_curated_set",
            "no_real_participant_data",
            "no_external_LLM_or_embedding_API",
            "no_MATLAB",
            "not_distributed_or_load_tested",
        ],
        "unittest_output": stream.getvalue(),
    }


def save_report(report, output):
    """Write portable UTF-8 JSON, independent of the host locale."""
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="evals/latest_report.json")
    p.add_argument(
        "--online",
        action="store_true",
        help="Explicitly allows configured external-model calls; charges may apply.",
    )
    args = p.parse_args()
    report = evaluate(args.online)
    save_report(report, args.output)
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in ["unittest_output", "offline_cases"]
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    raise SystemExit(
        0 if report["unit_passed"] and report["offline_case_pass_rate"] == 1 else 1
    )
