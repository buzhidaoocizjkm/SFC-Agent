import io
import json
import unittest
import zipfile
from pathlib import Path

from api.main import create_app
from fastapi.testclient import TestClient
import tests.test_project as fixtures
from workers.runner import Worker
from ui.parsing import parse_subjects, parse_atlas, match_folders, matrix_values
from services.presentation import inspection_tables, narrate_context


class Upload(io.BytesIO):
    def __init__(self, name, value):
        super().__init__(value)
        self.name = name


class ParserTests(unittest.TestCase):
    def test_subjects_and_realistic_schaefer_format(self):
        self.assertEqual(
            parse_subjects(b"\xef\xbb\xbfsub-a001\r\nsub-a005\r\n"),
            ["sub-a001", "sub-a005"],
        )
        raw = b"1\t7Networks_LH_Vis_1\t120\t17\t128\t0\n2\t7Networks_LH_Cont_1\t1\t2\t3\t0\n3\t7Networks_RH_Default_1\t1\t2\t3\t0\n"
        rows = parse_atlas(raw)
        self.assertEqual([r["network_id"] for r in rows], ["Vis", "Cont", "Default"])
        self.assertEqual(rows[0]["roi_name"], "7Networks_LH_Vis_1")
        self.assertEqual(
            [r["network_id"] for r in parse_atlas(b"1 1 2 2")], ["1", "1", "2", "2"]
        )
        with self.assertRaises(ValueError):
            parse_subjects(b"a\na\n")
        with self.assertRaises(ValueError):
            parse_atlas(b"1\t7Networks_LH_Unknown_1\n2 a\n3 b")

    def test_folder_matching_reports_missing_and_duplicate_files(self):
        sc = [Upload("SC/sub-a001.txt", b"0 1\n1 0")]
        fc = [Upload("FC/sub-a001.txt", b"0 1\n1 0")]
        pairs, missing, extra = match_folders(["sub-a001", "sub-a002"], sc, fc)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(len(missing), 2)
        with self.assertRaises(ValueError):
            match_folders(["sub-a001"], sc + [Upload("nested/sub-a001.txt", b"0")], fc)
        values = matrix_values(Upload("a.txt", b"0 nan\ninf 0"))
        self.assertEqual(values[0][1], "NaN")
        self.assertEqual(values[1][0], "Inf")


class WorkflowTests(unittest.TestCase):
    setUp = fixtures.ProjectTests.setUp
    post = fixtures.ProjectTests.post
    get = fixtures.ProjectTests.get
    dataset = fixtures.ProjectTests.dataset
    inspected = fixtures.ProjectTests.inspected
    plan = fixtures.ProjectTests.plan
    submit = fixtures.ProjectTests.submit

    def metadata(self, subjects=None):
        d = fixtures.dataset_fixture()
        return {
            "name": "folder_upload",
            "fc_representation": d["fc_representation"],
            "atlas": d["atlas"],
            "subject_ids": subjects or ["synthetic_01"],
            "roi_order_confirmed": True,
            "sc_structure": "undirected",
        }

    def test_cohort_metadata_accepts_228_and_does_not_publish_missing_records(self):
        subjects = ["sub-" + str(i) for i in range(228)]
        r = self.post("/imports", self.metadata(subjects))
        self.assertEqual(r.status_code, 200, r.text)
        iid = r.json()["id"]
        finish = self.post("/imports/" + iid + "/finalize")
        self.assertEqual(finish.status_code, 409)
        self.assertEqual(len(finish.json()["details"]["missing"]), 228)
        self.assertEqual(self.get("/datasets").json(), [])

    def test_folder_import_idempotency_conflict_owner_and_finalize(self):
        iid = self.post("/imports", self.metadata()).json()["id"]
        row = fixtures.dataset_fixture()["records"][0]
        a = self.post("/imports/" + iid + "/pair", row)
        self.assertEqual(a.status_code, 200, a.text)
        self.assertTrue(
            self.post("/imports/" + iid + "/pair", row).json()["deduplicated"]
        )
        changed = json.loads(json.dumps(row))
        changed["sc"][0][1] = 10
        self.assertEqual(
            self.post("/imports/" + iid + "/pair", changed).status_code, 409
        )
        self.post(
            "/memberships", {"user_id": self.viewer["user_id"], "role": "analyst"}
        )
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(
            self.post("/imports/" + iid + "/pair", row, h).status_code, 403
        )
        d = self.post("/imports/" + iid + "/finalize").json()
        self.assertEqual(d["record_count"], 1)
        self.assertTrue(
            self.post("/imports/" + iid + "/pair", row).json()["deduplicated"]
        )
        self.assertEqual(
            self.post("/imports/" + iid + "/finalize").json()["id"], d["id"]
        )
        self.assertEqual(len(self.get("/datasets").json()), 1)
        self.post("/datasets/" + d["id"] + "/inspect")
        Worker(self.db).run_one()
        q = self.get("/datasets/" + d["id"] + "/inspection").json()
        self.assertTrue(q["passed"])
        rows, issues = inspection_tables(q)
        self.assertEqual(rows[0]["SC维度"], "4 × 4")

    def test_asymmetric_sc_requires_explicit_method_declaration(self):
        data = fixtures.dataset_fixture()
        data["records"][0]["sc"][0][1] = 9
        d, q = self.inspected(data)
        self.assertFalse(q["passed"])
        data["sc_structure"] = "directed"
        d, q = self.inspected(data)
        self.assertTrue(q["passed"])
        old_declaration = self.post(
            "/plans",
            {
                "dataset_id": d["id"],
                "expected_dataset_hash": d["dataset_hash"],
                "models": ["statistical"],
                "parameters": fixtures.parameters(),
            },
        )
        self.assertEqual(old_declaration.status_code, 409)
        data["sc_structure"] = "undirected"
        data["sc_preprocessing"] = "mean_symmetrize"
        d, q = self.inspected(data)
        self.assertTrue(q["passed"])
        p = self.post(
            "/plans",
            {
                "dataset_id": d["id"],
                "expected_dataset_hash": d["dataset_hash"],
                "models": ["statistical"],
                "parameters": fixtures.parameters(),
            },
        )
        self.assertEqual(p.status_code, 200, p.text)
        self.post(
            "/plans/" + p.json()["id"] + "/confirm",
            {"expected_plan_hash": p.json()["plan_hash"]},
        )
        run = self.submit(p.json()).json()
        Worker(self.db).run_one()
        self.assertEqual(self.get("/runs/" + run["id"]).json()["status"], "completed")

    def completed_run(self):
        _, p = self.plan()
        r = self.submit(p).json()
        Worker(self.db).run_one()
        return r, p

    def test_chat_persists_transcript_task_context_and_clear_selection(self):
        r, p = self.completed_run()
        a = self.post("/chat", {"message": "这次结果和参数是什么？", "run_id": r["id"]})
        self.assertEqual(a.status_code, 200, a.text)
        a = a.json()
        self.assertIn("-0.250000", a["answer"])
        self.assertIn("SC绝对阈值", a["answer"])
        history = self.get("/threads/" + a["thread_id"] + "/history").json()
        self.assertEqual(len(history["messages"]), 2)
        self.assertEqual(history["run_id"], r["id"])
        with TestClient(create_app(self.tmp.name)) as client:
            b = client.post(
                self.base + "/chat",
                headers=self.headers,
                json={"message": "刚才我问了什么？", "thread_id": a["thread_id"]},
            ).json()
        self.assertIn("这次结果和参数是什么", b["answer"])
        self.assertEqual(b["run_id"], r["id"])
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(
            self.get("/threads/" + a["thread_id"] + "/history", h).status_code, 403
        )
        c = self.post(
            "/chat", {"message": "查询结果", "thread_id": a["thread_id"], "run_id": ""}
        ).json()
        self.assertIsNone(c["run_id"])
        self.assertIn("run_id", c["answer"])

    def test_overview_limits_node_payload_and_preserves_exact_values(self):
        r, p = self.completed_run()
        v = self.get("/runs/" + r["id"] + "/overview").json()
        self.assertEqual(v["global_rows"][0]["SFC"], -0.25)
        self.assertEqual(v["node_rows"], [])
        v = self.get("/runs/" + r["id"] + "/overview?subject_id=synthetic_01").json()
        self.assertEqual([n["SFC"] for n in v["node_rows"]], [-0.5, 0.5, -0.5, -0.5])
        c = self.get("/runs/" + r["id"] + "/context").json()
        self.assertEqual(c["result_summary"]["record_count"], 1)
        self.assertIn("-0.250000", narrate_context(c))

    def test_chat_can_query_a_subject_beyond_the_first_five(self):
        import copy

        data = fixtures.dataset_fixture()
        data["records"] = [
            dict(copy.deepcopy(data["records"][0]), subject_id="synthetic_" + str(i))
            for i in range(6)
        ]
        d, q = self.inspected(data)
        p = self.post(
            "/plans",
            {
                "dataset_id": d["id"],
                "expected_dataset_hash": d["dataset_hash"],
                "models": ["statistical"],
                "parameters": fixtures.parameters(),
            },
        ).json()
        self.post(
            "/plans/" + p["id"] + "/confirm", {"expected_plan_hash": p["plan_hash"]}
        )
        r = self.submit(p).json()
        Worker(self.db).run_one()
        answer = self.post(
            "/chat", {"message": "synthetic_5的结果是多少？", "run_id": r["id"]}
        ).json()
        self.assertIn("synthetic_5", answer["answer"])
        self.assertIn("-0.250000", answer["answer"])
        self.assertNotIn("synthetic_0：", answer["answer"])
        follow = self.post(
            "/chat", {"message": "那它的网络值呢？", "thread_id": answer["thread_id"]}
        ).json()
        self.assertIn("synthetic_5", follow["answer"])
        self.assertIn("A=0.000000", follow["answer"])
        tool = self.post(
            "/tools",
            {
                "tool": "get_results",
                "arguments": {"run_id": r["id"], "subject_id": "synthetic_5"},
            },
        ).json()
        self.assertEqual(len(tool["results"]), 1)
        self.assertEqual(tool["total_record_count"], 6)

    def test_technical_reports_are_separate_authorized_files(self):
        r, p = self.completed_run()
        report = self.post("/exports", {"kind": "run", "object_id": r["id"]})
        self.assertEqual(report.status_code, 200, report.text)
        report = report.json()
        self.assertTrue((self.db.root / report["path"]).is_file())
        blob = self.get("/exports/" + report["id"] + "/download")
        self.assertEqual(blob.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(blob.content)) as z:
            self.assertIn("technical.json", z.namelist())
            self.assertIn("summary.md", z.namelist())
            self.assertIn("results/global.csv", z.namelist())
            self.assertNotIn(
                self.owner["token"], z.read("technical.json").decode("utf-8")
            )
        h = {"Authorization": "Bearer " + self.other["token"]}
        self.assertEqual(
            self.get("/exports/" + report["id"] + "/download", h).status_code, 403
        )
        self.assertEqual(
            self.post(
                "/exports", {"kind": "trace", "object_id": "../../secret"}
            ).status_code,
            404,
        )
        # IDs are looked up in the database and never used as user-supplied filesystem paths.
        trace_export = self.post(
            "/exports", {"kind": "trace", "object_id": r["trace_id"]}
        ).json()
        self.post(
            "/memberships", {"user_id": self.viewer["user_id"], "role": "analyst"}
        )
        other_h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(
            self.get(
                "/exports/" + trace_export["id"] + "/download", other_h
            ).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
