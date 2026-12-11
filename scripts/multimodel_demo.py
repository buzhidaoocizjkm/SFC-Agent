"""Actual five-model synthetic acceptance, isolated from the user's .data."""

import argparse, json, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from api.main import create_app
from tests.test_multimodel import fixture, settings
from tests.test_project import parameters
from workers.runner import Worker
from computation.fastdmf_native import status


def run(output, without_biophysical=False):
    models = ["statistical", "communication", "graph_harmonic", "multilayer"]
    if not without_biophysical:
        if not status()["available"]:
            raise SystemExit(
                "请先运行 python -m scripts.build_native；或添加 --without-biophysical 验收前四模型。"
            )
        models.append("biophysical")
    with tempfile.TemporaryDirectory() as directory:
        app = create_app(directory)
        user = app.state.db.issue_user("synthetic_only")
        with TestClient(app) as c:
            h = {"Authorization": "Bearer " + user["token"]}

            def post(path, data=None, headers=None):
                r = c.post(path, json=data, headers=headers or h)
                r.raise_for_status()
                return r.json()

            pid = post("/projects", {"name": "five_model_synthetic_only"})["id"]
            base = "/projects/" + pid
            d = post(base + "/datasets", fixture()[0])
            post(base + "/datasets/" + d["id"] + "/inspect")
            Worker(app.state.db).run_one()
            p = post(
                base + "/plans",
                dict(
                    dataset_id=d["id"],
                    expected_dataset_hash=d["dataset_hash"],
                    models=models,
                    parameters=parameters(),
                    model_parameters=settings(),
                ),
            )
            post(
                base + "/plans/" + p["id"] + "/confirm",
                {"expected_plan_hash": p["plan_hash"]},
            )
            job = post(
                base + "/runs",
                {"plan_id": p["id"], "expected_plan_hash": p["plan_hash"]},
                dict(h, **{"Idempotency-Key": "synthetic-all-five"}),
            )
            Worker(app.state.db).run_one()
            r = c.get(base + "/runs/" + job["id"] + "/results", headers=h)
            r.raise_for_status()
            result = r.json()
            report = {
                "scope": "24_node_synthetic_software_acceptance_not_research_data",
                "status": result["status"],
                "node_models": [
                    {k: row[k] for k in ["model_id", "metric", "global"]}
                    for row in result["results"]
                ],
                "biophysical": [
                    {k: row[k] for k in ["best_g", "best_loss", "valid_candidates"]}
                    for row in result["biophysical"]
                ],
                "failures": result["failures"],
                "external_llm_calls": 0,
            }
            output = Path(output)
            output.mkdir(parents=True, exist_ok=True)
            for name in result["files"]:
                data = c.get(base + "/runs/" + job["id"] + "/files/" + name, headers=h)
                data.raise_for_status()
                target = output / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data.content)
            (output / "report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
            if result["status"] != "completed":
                raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="demo_output")
    p.add_argument("--without-biophysical", action="store_true")
    a = p.parse_args()
    run(a.output, a.without_biophysical)
