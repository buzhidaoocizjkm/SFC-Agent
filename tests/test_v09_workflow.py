"""Full-cohort import, context switches and recoverable parameter workflows."""

import copy, io, unittest
from tests import test_project as f
from tests.test_user_workflow import Upload
from ui.parsing import discover_subjects, match_folders
from services.presentation import inspection_tables
from workers.runner import Worker


class Workflow09Tests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get
    dataset = f.ProjectTests.dataset
    inspected = f.ProjectTests.inspected
    submit = f.ProjectTests.submit

    def workspace(self, **patch):
        old = self.get("/workspace").json()
        response = self.client.patch(
            self.base + "/workspace",
            headers=self.headers,
            json=dict(expected_revision=old["revision"], **patch),
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def upload(self, count, prefix="cohort"):
        fixture = f.dataset_fixture()
        subjects = [f"{prefix}_{i:03}" for i in range(count)]
        value = {k: v for k, v in fixture.items() if k != "records"}
        value.update(
            subject_ids=subjects,
            roi_order_confirmed=True,
            sc_preprocessing="mean_symmetrize",
        )
        iid = self.post("/imports", value).json()["id"]
        for sid in reversed(subjects):
            row = copy.deepcopy(fixture["records"][0])
            row.update(
                subject_id=sid, sc_filename=sid + ".txt", fc_filename=sid + ".txt"
            )
            self.assertEqual(
                self.post("/imports/" + iid + "/pair", row).status_code, 200
            )
        response = self.post("/imports/" + iid + "/finalize")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), subjects

    def chat(self, text="按上方设置生成方案"):
        response = self.post("/chat", dict(message=text, use_workspace=True))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_exact_file_discovery_covers_all_and_flags_missing_or_multiple_formats(
        self,
    ):
        sc = [Upload(f"SC/s{i}.txt", b"0") for i in range(3)]
        fc = [Upload(f"FC/s{i}.txt", b"0") for i in range(3)]
        subjects = discover_subjects(sc, fc)
        pairs, missing, extras = match_folders(subjects, sc, fc)
        self.assertEqual(len(pairs), 3)
        self.assertFalse(missing)
        self.assertEqual(extras, {"SC": [], "FC": []})
        # A stale one-person list cannot look like a complete three-person batch.
        _, _, extra = match_folders(["s0"], sc, fc)
        self.assertEqual(len(extra["SC"]), 2)
        _, missing, _ = match_folders(discover_subjects(sc, fc[:2]), sc, fc[:2])
        self.assertEqual(missing[0]["被试"], "s2")
        _, missing, _ = match_folders(subjects, sc + [Upload("s0.npy", b"0")], fc)
        self.assertTrue(any("多个格式" in r["问题"] for r in missing))

    def test_import_inspection_plan_worker_and_csv_cover_25_subjects(self):
        d, ids = self.upload(25)
        ws = self.get("/workspace").json()
        self.assertEqual(ws["dataset_id"], d["id"])
        Worker(self.db).run_one()
        q = self.get("/datasets/" + d["id"] + "/inspection").json()
        self.assertEqual(q["checked_record_count"], 25)
        rows, _ = inspection_tables(q)
        self.assertEqual([r["被试"] for r in rows], ids)
        self.assertTrue(all(r["SC文件"] == r["被试"] + ".txt" for r in rows))
        reply = self.chat()
        self.assertEqual(reply["task"]["stage"], "awaiting_approval")
        self.assertEqual(reply["task"]["preview"]["record_count"], 25)
        task = reply["task"]
        self.post(
            "/threads/" + reply["thread_id"] + "/confirm",
            dict(plan_id=task["plan_id"], expected_plan_hash=task["plan_hash"]),
        )
        Worker(self.db).run_one()
        self.post("/threads/" + reply["thread_id"] + "/resume")
        rid = self.get("/workspace").json()["run_id"]
        overview = self.get("/runs/" + rid + "/overview").json()
        self.assertEqual([r["被试"] for r in overview["global_rows"]], ids)
        facts = self.get("/runs/" + rid + "/analysis").json()
        self.assertEqual(facts["subjects_shown"], 25)
        self.assertEqual(facts["valid_global_count"], 25)
        csv = self.get("/runs/" + rid + "/files/subject_sfc.csv").text
        self.assertTrue(all(s in csv for s in ids))
        # A fresh upload automatically detaches the old run and conversation.
        fresh, new_ids = self.upload(3, "new")
        ws = self.get("/workspace").json()
        self.assertIsNone(ws["thread_id"])
        self.assertIsNone(ws["run_id"])
        Worker(self.db).run_one()
        new = self.chat()
        self.assertNotEqual(new["thread_id"], reply["thread_id"])
        self.assertEqual(new["task"]["dataset_id"], fresh["id"])
        self.assertEqual(new["task"]["preview"]["record_count"], 3)
        self.assertIsNone(new["run_id"])
        self.assertEqual(self.get("/runs/" + rid).json()["status"], "completed")

    def test_inspection_does_not_reset_chosen_models_and_parameter_changes_sync(self):
        d, ids = self.upload(3)
        Worker(self.db).run_one()
        self.workspace(models=["statistical", "multilayer"])
        checked = self.chat("检查数据")
        self.assertEqual(checked["task"]["models"], ["statistical", "multilayer"])
        self.workspace(parameters=dict(f.parameters(), sc_threshold=0.5))
        planned = self.chat()
        self.assertEqual(planned["task"]["parameters"]["sc_threshold"], 0.5)
        self.assertEqual(planned["thread_id"], checked["thread_id"])
        self.assertEqual(planned["task"]["models"], ["statistical", "multilayer"])

    def test_missing_coordinates_then_switch_model_recovers_on_resume(self):
        d, _ = self.upload(2)
        Worker(self.db).run_one()
        self.workspace(models=["communication"])
        waiting = self.chat()
        self.assertEqual(waiting["task"]["stage"], "awaiting_parameters")
        self.workspace(models=["statistical"])
        response = self.post("/threads/" + waiting["thread_id"] + "/resume")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["task"]["stage"], "awaiting_approval")
        self.assertEqual(response.json()["task"]["models"], ["statistical"])

    def test_xyz_attach_binds_new_version_without_manual_conversation_switch(self):
        import numpy as np

        data = f.dataset_fixture()
        n = 24
        rng = np.random.default_rng(17)
        data["atlas"] = [
            dict(roi_id=str(i), network_id="A" if i < 12 else "B") for i in range(n)
        ]
        order = [a["roi_id"] for a in data["atlas"]]
        data["records"] = []
        for i in range(2):
            sc = rng.uniform(0.1, 1, (n, n))
            sc = (sc + sc.T) / 2
            np.fill_diagonal(sc, 0)
            data["records"].append(
                dict(
                    subject_id=f"xyz_{i}",
                    sc=sc.tolist(),
                    fc=(sc * 0.5).tolist(),
                    sc_roi_ids=order,
                    fc_roi_ids=order,
                )
            )
        data["sc_preprocessing"] = "mean_symmetrize"
        d, q = self.inspected(data)
        self.workspace(dataset_id=d["id"], models=["communication"])
        waiting = self.chat()
        self.assertEqual(waiting["task"]["error"]["code"], "XYZ_REQUIRED")
        coords = dict(
            space="synthetic RAS",
            provenance="synthetic regression fixture",
            units="mm",
            roi_order_confirmed=True,
            rows=[
                dict(roi_id=str(i), x=float(i % 5), y=float(i // 5), z=float(i % 3))
                for i in range(n)
            ],
        )
        response = self.post("/datasets/" + d["id"] + "/coordinates", coords)
        self.assertEqual(response.status_code, 200, response.text)
        new = response.json()
        ws = self.get("/workspace").json()
        self.assertEqual(ws["dataset_id"], new["id"])
        self.assertIsNone(ws["thread_id"])
        Worker(self.db).run_one()
        ready = self.chat()
        self.assertEqual(
            ready["task"]["stage"], "awaiting_approval", ready["task"].get("error")
        )
        self.assertEqual(ready["task"]["models"], ["communication"])
        self.assertEqual(ready["task"]["preview"]["record_count"], 2)
        self.assertIsNone(ready["task"]["error"])

    def test_incomplete_qc_cannot_approve_entire_cohort(self):
        d, _ = self.upload(3)
        Worker(self.db).run_one()
        report = self.get("/datasets/" + d["id"] + "/inspection").json()
        report["records"] = report["records"][:1]
        self.db.put("inspection", self.pid, report, report["id"])
        result = self.post(
            "/plans",
            dict(
                dataset_id=d["id"],
                expected_dataset_hash=d["dataset_hash"],
                models=["statistical"],
                parameters=f.parameters(),
            ),
        )
        self.assertEqual(result.json()["code"], "QC_RECORD_COVERAGE")

    def test_prompt_roles_are_explicit_and_template_count_is_truthful(self):
        profile = self.get("/agent/profile").json()
        self.assertEqual(profile["agent_count"], 4)
        self.assertEqual(profile["prompt_count"], len(profile["prompts"]))
        self.assertEqual(profile["prompt_count"], 7)
        self.assertEqual(profile["prompts"]["document_translation"]["role"], "Reporter")
        self.assertEqual(
            profile["prompts"]["result_interpreter"]["composition"],
            ["system", "result_interpreter"],
        )

    def test_confirmed_coordinates_survive_new_upload_with_exact_roi_identity(self):
        d, _ = self.upload(1)
        coords = dict(
            space="synthetic RAS",
            provenance="explicit synthetic coordinates",
            units="mm",
            roi_order_confirmed=True,
            rows=[dict(roi_id=f"r{i}", x=float(i), y=0.0, z=0.0) for i in range(1, 5)],
        )
        bound = self.post("/datasets/" + d["id"] + "/coordinates", coords).json()
        fresh, _ = self.upload(3, "next")
        self.assertEqual(fresh["coordinates"], coords)
        self.assertEqual(fresh["coordinate_inherited_from"], bound["id"])

    def test_changed_controls_reject_confirmation_of_previous_plan(self):
        d, _ = self.upload(2)
        Worker(self.db).run_one()
        reply = self.chat()
        self.workspace(parameters=dict(f.parameters(), sc_threshold=0.7))
        task = reply["task"]
        rejected = self.post(
            "/threads/" + reply["thread_id"] + "/confirm",
            dict(plan_id=task["plan_id"], expected_plan_hash=task["plan_hash"]),
        )
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json()["code"], "WORKSPACE_PLAN_CHANGED")

    def test_legacy_workspace_with_old_thread_repairs_automatically(self):
        d, _ = self.upload(1)
        Worker(self.db).run_one()
        old = self.chat()
        new, _ = self.upload(3, "new")
        self.workspace(thread_id=old["thread_id"])
        Worker(self.db).run_one()
        reply = self.chat()
        self.assertNotEqual(reply["thread_id"], old["thread_id"])
        self.assertEqual(reply["task"]["dataset_id"], new["id"])
        self.assertEqual(reply["task"]["preview"]["record_count"], 3)
