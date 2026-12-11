"""One-command, synthetic API→QC worker→confirmation→compute→CSV demo."""

import json
import tempfile
from fastapi.testclient import TestClient
from api.main import create_app
from tests.test_project import dataset_fixture, parameters
from workers.runner import Worker


def run_demo():
    with tempfile.TemporaryDirectory() as root:
        app = create_app(root)
        user = app.state.db.issue_user("synthetic_demo")
        h = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as c:

            def post(path, data=None, headers=None):
                r = c.post(path, headers=headers or h, json=data)
                r.raise_for_status()
                return r.json()

            pid = post("/projects", {"name": "synthetic_demo"})["id"]
            base = "/projects/" + pid
            d = post(base + "/datasets", dataset_fixture())
            inspection = post(base + "/datasets/" + d["id"] + "/inspect")
            Worker(app.state.db).run_one()
            q = c.get(base + "/datasets/" + d["id"] + "/inspection", headers=h).json()
            assert q["passed"]
            plan = post(
                base + "/plans",
                {
                    "dataset_id": d["id"],
                    "expected_dataset_hash": d["dataset_hash"],
                    "models": ["statistical"],
                    "parameters": parameters(),
                },
            )
            post(
                base + "/plans/" + plan["id"] + "/confirm",
                {"expected_plan_hash": plan["plan_hash"]},
            )
            job = post(
                base + "/runs",
                {"plan_id": plan["id"], "expected_plan_hash": plan["plan_hash"]},
                dict(h, **{"Idempotency-Key": "synthetic_demo"}),
            )
            Worker(app.state.db).run_one()
            result = c.get(base + "/runs/" + job["id"] + "/results", headers=h).json()
            assert result["status"] == "completed"
            return {
                "scope": "synthetic_four_node_demo_not_participant_data",
                "status": result["status"],
                "node_values": [n["value"] for n in result["results"][0]["nodes"]],
                "global": result["results"][0]["global"],
                "networks": result["results"][0]["networks"],
                "exports": list(result["files"]),
                "matrix_and_analysis_jobs_distinct": inspection["id"] != job["id"],
                "external_llm_calls": 0,
            }


if __name__ == "__main__":
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
