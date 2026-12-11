"""Offline cohort→Worker→conversation→actual statistics, never user's .data."""

import argparse
import json
from pathlib import Path
import tempfile

import numpy as np
from fastapi.testclient import TestClient
from api.main import create_app
from agent.task_workflow import DEFAULT_PARAMETERS
from ui.parsing import parse_atlas, parse_subjects
from workers.runner import Worker


def run(output):
    folder = Path(__file__).resolve().parents[1] / "examples" / "statistics_cohort"
    atlas = parse_atlas((folder / "atlas.csv").read_bytes())
    order = [r["roi_id"] for r in atlas]
    dataset = dict(
        name="synthetic_statistics_cohort",
        fc_representation="pearson_r",
        sc_structure="undirected",
        sc_preprocessing="mean_symmetrize",
        atlas=atlas,
        records=[
            dict(
                subject_id=sid,
                sc=np.loadtxt(folder / "SC" / (sid + ".txt")).tolist(),
                fc=np.loadtxt(folder / "FC" / (sid + ".txt")).tolist(),
                sc_roi_ids=order,
                fc_roi_ids=order,
            )
            for sid in parse_subjects((folder / "subject_ids.txt").read_bytes())
        ],
    )
    with tempfile.TemporaryDirectory() as root:
        app = create_app(root)
        user = app.state.db.issue_user("synthetic_statistics")
        h = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as c:

            def post(path, data=None, headers=None):
                response = c.post(path, json=data, headers=headers or h)
                response.raise_for_status()
                return response.json()

            pid = post("/projects", {"name": "synthetic_stats"})["id"]
            base = "/projects/" + pid
            d = post(base + "/datasets", dataset)
            post(base + "/datasets/" + d["id"] + "/inspect")
            Worker(app.state.db).run_one()
            plan = post(
                base + "/plans",
                dict(
                    dataset_id=d["id"],
                    expected_dataset_hash=d["dataset_hash"],
                    models=["statistical"],
                    parameters=DEFAULT_PARAMETERS,
                ),
            )
            post(
                base + "/plans/" + plan["id"] + "/confirm",
                {"expected_plan_hash": plan["plan_hash"]},
            )
            job = post(
                base + "/runs",
                {"plan_id": plan["id"], "expected_plan_hash": plan["plan_hash"]},
                dict(h, **{"Idempotency-Key": "statistics-demo"}),
            )
            Worker(app.state.db).run_one()
            m = post(
                base + "/metadata",
                dict(
                    dataset_id=d["id"],
                    filename="participants.csv",
                    csv_text=(folder / "participants.csv").read_text(encoding="utf-8"),
                ),
            )
            response = c.patch(
                base + "/workspace",
                headers=h,
                json=dict(dataset_id=d["id"], run_id=job["id"], metadata_id=m["id"]),
            )
            response.raise_for_status()
            reports = []
            out = Path(output)
            out.mkdir(parents=True, exist_ok=True)
            for index, question in enumerate(
                [
                    "统计模型全脑做描述性统计",
                    "统计模型两个网络做两组独立样本t检验，BH校正",
                    "统计模型全脑与BIS做Spearman相关分析，置换999次",
                ]
            ):
                answer = post(
                    base + "/chat", dict(message=question, use_workspace=True)
                )
                report_id = answer.get("statistics_report_id")
                assert report_id, answer
                report = c.get(base + "/statistics/" + report_id, headers=h).json()
                for name in report["files"]:
                    response = c.get(
                        base + "/statistics/" + report_id + "/files/" + name, headers=h
                    )
                    response.raise_for_status()
                    (out / f"{index+1}_{name}").write_bytes(response.content)
                reports.append(
                    dict(
                        question=question, answer=answer["answer"], rows=report["rows"]
                    )
                )
            summary = dict(
                scope="synthetic_12_subject_20_node_not_research_evidence",
                reports=reports,
                external_llm_calls=0,
            )
            (out / "demo_report.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="demo_output/statistics")
    run(parser.parse_args().output)
