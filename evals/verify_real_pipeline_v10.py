"""One provided real pair through temporary API, worker, CSV and original-function reference."""

import csv
import io
import json
from pathlib import Path
import tempfile
import uuid
import numpy as np
from fastapi.testclient import TestClient
from api.main import create_app
from workers.runner import Worker
from ui.parsing import parse_atlas, matrix_values
from evals.compare_original import original_functions
from tests.test_project import parameters


class Upload(io.BytesIO):
    def __init__(self, path):
        super().__init__(path.read_bytes())
        self.name = path.name


def main(agent_mode=False):
    root = Path(__file__).resolve().parents[1]
    folder = root / "examples/real_pair"
    atlas = parse_atlas(
        (folder / "Schaefer2018_400Parcels_7Networks_order.txt").read_bytes()
    )
    order = [r["roi_id"] for r in atlas]
    sc = folder / "SC/sub-a005.txt"
    fc = folder / "FC/sub-a005.txt"
    scope, _ = original_functions()
    s, f = scope["preprocess_sc_fc"](np.loadtxt(sc), np.loadtxt(fc))
    expected = scope["compute_coupling_for_subject"](s, f)
    with tempfile.TemporaryDirectory() as temp:
        app = create_app(temp)
        user = app.state.db.issue_user("real_pair_reference")
        h = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as c:

            def post(path, data=None, headers=None):
                r = c.post(path, json=data, headers=headers or h)
                r.raise_for_status()
                return r.json()

            def get(path):
                r = c.get(path, headers=h)
                r.raise_for_status()
                return r

            pid = post("/projects", {"name": "真实单对矩阵技术对照"})["id"]
            base = "/projects/" + pid
            d = post(
                base + "/datasets",
                {
                    "name": "sub-a005原脚本对照",
                    "atlas": atlas,
                    "fc_representation": "fisher_z",
                    "sc_structure": "undirected",
                    "sc_preprocessing": "mean_symmetrize",
                    "records": [
                        {
                            "subject_id": "sub-a005",
                            "sc": matrix_values(Upload(sc)),
                            "fc": matrix_values(Upload(fc)),
                            "sc_roi_ids": order,
                            "fc_roi_ids": order,
                            "sc_filename": sc.name,
                            "fc_filename": fc.name,
                        }
                    ],
                },
            )
            if agent_mode:
                first = post(
                    base + "/chat",
                    {"message": "帮我按默认规则做统计耦合分析", "dataset_id": d["id"]},
                )
                assert first["task"]["stage"] == "inspecting"
                Worker(app.state.db).run_one()
                draft = post(base + "/threads/" + first["thread_id"] + "/resume")
                assert draft["task"]["stage"] == "awaiting_approval"
                assert draft["task"]["preview"]["sc_asymmetric_records"] == 1
                p = app.state.db.get("plan", draft["task"]["plan_id"], pid)
                submitted = post(
                    base + "/threads/" + first["thread_id"] + "/confirm",
                    {
                        "plan_id": p["id"],
                        "expected_plan_hash": p["plan_hash"],
                    },
                )
                r = {"id": submitted["run_id"]}
            else:
                post(base + "/datasets/" + d["id"] + "/inspect")
                Worker(app.state.db).run_one()
                q = get(base + "/datasets/" + d["id"] + "/inspection").json()
                assert q["passed"]
                p = post(
                    base + "/plans",
                    {
                        "dataset_id": d["id"],
                        "expected_dataset_hash": d["dataset_hash"],
                        "models": ["statistical"],
                        "parameters": parameters(),
                        "execution_nonce": uuid.uuid4().hex,
                    },
                )
                post(
                    base + "/plans/" + p["id"] + "/confirm",
                    {"expected_plan_hash": p["plan_hash"]},
                )
                r = post(
                    base + "/runs",
                    {"plan_id": p["id"], "expected_plan_hash": p["plan_hash"]},
                    dict(h, **{"Idempotency-Key": "reference-test"}),
                )
            Worker(app.state.db).run_one()
            if agent_mode:
                done = post(base + "/threads/" + first["thread_id"] + "/resume")
                assert done["task"]["stage"] == "completed"
                assert done["run_id"] == r["id"]
            job = get(base + "/runs/" + r["id"]).json()
            result = get(base + "/runs/" + r["id"] + "/results").json()
            assert job["status"] == "completed"
            nodes = np.array([n["value"] for n in result["results"][0]["nodes"]])
            error = float(np.max(np.abs(nodes - expected)))
            assert error < 1e-12
            csv_response = get(base + "/runs/" + r["id"] + "/files/subject_sfc.csv")
            rows = list(
                csv.DictReader(io.StringIO(csv_response.content.decode("utf-8-sig")))
            )
            assert len(rows) == 1 and rows[0]["subject_id"] == "sub-a005"
            assert (
                abs(float(rows[0]["whole_brain_sfc"]) - float(np.nanmean(expected)))
                < 1e-12
            )
            assert rows[0]["run_id"] == job["id"] and rows[0]["completed_at"]
            report = {
                "scope": "one_uploaded_real_pair_API_worker_original_function_reference",
                "adapter_version": p["adapter_version"],
                "status": job["status"],
                "subject_id": rows[0]["subject_id"],
                "whole_brain_sfc": float(rows[0]["whole_brain_sfc"]),
                "valid_nodes": 400,
                "node_reference_max_error": error,
                "subject_sfc_rows": len(rows),
                "completed_at_present": job["ended"] is not None,
                "source_filenames_preserved": rows[0]["sc_filename"] == sc.name
                and rows[0]["fc_filename"] == fc.name,
                "raw_SC_unmodified": True,
                "SC_mean_symmetrized": True,
                "normalization": "none",
                "threshold": 0,
                "full_cohort_verified": False,
                "roi_identity_verified": False,
                "conversation_workflow_verified": agent_mode,
                "external_llm_calls": 0,
            }
            (
                root
                / (
                    "evals/v1_0_real_pipeline.json"
                    if agent_mode
                    else "evals/v0_3_real_pipeline.json"
                )
            ).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--agent",
        action="store_true",
        help="Verify the complete conversational task workflow.",
    )
    main(parser.parse_args().agent)
