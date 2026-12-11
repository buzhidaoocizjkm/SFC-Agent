"""Executed statistics, current context, language intent and authorization contracts."""

import copy, csv, io, json, unittest
import numpy as np
from scipy import stats
from tests import test_project as f
from workers.runner import Worker
from services.security import Context
from services.statistics import permutation_correlation


def cohort():
    d = f.dataset_fixture()
    d["name"] = "synthetic_stats_cohort"
    d["records"] = []
    d["sc_preprocessing"] = "mean_symmetrize"
    rng = np.random.default_rng(312)
    for i in range(12):
        sc = rng.uniform(0.05, 0.9, (4, 4))
        sc = (sc + sc.T) / 2
        np.fill_diagonal(sc, 0)
        fc = sc.copy() if i < 6 else rng.uniform(0.05, 0.9, (4, 4))
        fc = (fc + fc.T) / 2
        np.fill_diagonal(fc, 0)
        d["records"].append(
            dict(
                subject_id=f"synthetic_{i:02}",
                sc=sc.tolist(),
                fc=fc.tolist(),
                sc_roi_ids=["r1", "r2", "r3", "r4"],
                fc_roi_ids=["r1", "r2", "r3", "r4"],
            )
        )
    return d


class StatisticsWorkspaceTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get
    dataset = f.ProjectTests.dataset
    inspected = f.ProjectTests.inspected
    submit = f.ProjectTests.submit

    def run_cohort(self):
        d, q = self.inspected(cohort())
        self.assertTrue(q["passed"])
        p = self.post(
            "/plans",
            dict(
                dataset_id=d["id"],
                expected_dataset_hash=d["dataset_hash"],
                models=["statistical"],
                parameters=f.parameters(),
            ),
        ).json()
        self.post(
            "/plans/" + p["id"] + "/confirm", {"expected_plan_hash": p["plan_hash"]}
        )
        run = self.submit(p, key=p["id"]).json()
        Worker(self.db).run_one()
        return d, run, self.get("/runs/" + run["id"] + "/results").json()

    def metadata(self, d, rows=None):
        rows = rows or [
            dict(
                subject_id=f"synthetic_{i:02}",
                group="A" if i < 6 else "B",
                age=str(20 + i),
                BIS=str(40 + i * i),
            )
            for i in range(12)
        ]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        response = self.post(
            "/metadata",
            dict(
                dataset_id=d["id"], filename="participants.csv", csv_text=buf.getvalue()
            ),
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def stats(self, run, request, mid=None):
        return self.post(
            "/statistics", dict(run_id=run["id"], metadata_id=mid, request=request)
        )

    def workspace(self, **patch):
        current = self.get("/workspace").json()
        response = self.client.patch(
            self.base + "/workspace",
            headers=self.headers,
            json=dict(expected_revision=current["revision"], **patch),
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_descriptive_actual_values_and_csv(self):
        _, run, result = self.run_cohort()
        response = self.stats(run, {"operation": "descriptive"})
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        r = report["rows"][0]
        values = [r["global"]["value"] for r in result["results"]]
        self.assertEqual(r["n"], 12)
        self.assertAlmostEqual(r["mean"], np.mean(values))
        self.assertAlmostEqual(r["sd"], np.std(values, ddof=1))
        data = self.get("/statistics/" + report["id"] + "/files/statistics.csv")
        self.assertEqual(data.status_code, 200)
        self.assertIn("model_id", data.text)
        self.assertEqual(len(self.get("/runs").json()), 2)

    def test_independent_student_and_welch_match_scipy(self):
        d, run, result = self.run_cohort()
        m = self.metadata(d)
        values = [r["global"]["value"] for r in result["results"]]
        for equal in [True, False]:
            response = self.stats(
                run, dict(operation="independent_t", equal_var=equal), m["id"]
            )
            self.assertEqual(response.status_code, 200, response.text)
            r = response.json()["rows"][0]
            expected = stats.ttest_ind(values[:6], values[6:], equal_var=equal)
            self.assertAlmostEqual(r["statistic"], expected.statistic)
            self.assertAlmostEqual(r["p_value"], expected.pvalue)
            self.assertEqual(r["n_1"], 6)
            self.assertEqual(r["n_2"], 6)

    def test_network_fdr_explicit_family(self):
        d, run, result = self.run_cohort()
        m = self.metadata(d)
        response = self.stats(
            run, dict(operation="independent_t", level="network"), m["id"]
        )
        self.assertEqual(response.status_code, 200, response.text)
        rows = response.json()["rows"]
        self.assertEqual(len(rows), 2)
        np.testing.assert_allclose(
            [r["q_value"] for r in rows],
            stats.false_discovery_control([r["p_value"] for r in rows]),
        )

    def test_spearman_matches_scipy_and_seeded_permutation(self):
        d, run, result = self.run_cohort()
        m = self.metadata(d)
        response = self.stats(
            run, dict(operation="spearman", score_column="BIS"), m["id"]
        )
        r = response.json()["rows"][0]
        expected = stats.spearmanr(
            [r["global"]["value"] for r in result["results"]],
            [40 + i * i for i in range(12)],
        )
        self.assertAlmostEqual(r["statistic"], expected.statistic)
        self.assertAlmostEqual(r["p_value"], expected.pvalue)
        params = dict(
            operation="spearman",
            score_column="BIS",
            p_method="permutation",
            permutations=199,
            seed=5,
        )
        a = self.stats(run, params, m["id"]).json()["rows"][0]
        b = self.stats(run, params, m["id"]).json()["rows"][0]
        self.assertEqual(a["p_value"], b["p_value"])
        self.assertGreater(a["p_value"], 0)
        self.assertEqual(a["permutations"], 199)

    def test_exact_permutation_ties_known_result(self):
        r, p, n, method = permutation_correlation(
            np.array([1.0, 2.0, 3.0]), np.array([1.0, 2.0, 3.0]), "spearman", 99, 0
        )
        self.assertAlmostEqual(r, 1.0)
        self.assertAlmostEqual(p, 1 / 3)
        self.assertEqual(n, 6)
        self.assertEqual(method, "exact_permutation")

    def test_missing_and_non_numeric_scores_excluded_not_zero(self):
        d, run, result = self.run_cohort()
        rows = [
            dict(subject_id=f"synthetic_{i:02}", BIS=str(i) if i > 1 else "NaN")
            for i in range(12)
        ]
        m = self.metadata(d, rows)
        response = self.stats(
            run, dict(operation="pearson", score_column="BIS"), m["id"]
        )
        report = response.json()
        self.assertEqual(report["rows"][0]["n"], 10)
        self.assertEqual(report["exclusion_count"], 2)
        report_obj = self.db.get("statistical_report", report["id"], self.pid)
        self.assertTrue(
            all(
                r["reason"] == "SCORE_MISSING_OR_NONNUMERIC"
                for r in report_obj["exclusions"]
            )
        )

    def test_repeated_subjects_are_not_independent(self):
        d, run, result = self.run_cohort()
        second = copy.deepcopy(result["results"][0])
        second["session_id"] = "post"
        result["results"].append(second)
        self.db.put("result", self.pid, result, result["id"])
        response = self.stats(run, {"operation": "descriptive"})
        self.assertEqual(response.json()["code"], "STATS_REPEATED_SUBJECT")

    def test_metadata_rejects_duplicates_unknown_subjects_and_extra_fields(self):
        d, run, _ = self.run_cohort()
        for text in [
            "subject_id,group\nsynthetic_00,A\nsynthetic_00,B\n",
            "subject_id,group\nunknown,A\n",
        ]:
            self.assertEqual(
                self.post(
                    "/metadata", dict(dataset_id=d["id"], csv_text=text)
                ).status_code,
                422,
            )
        self.assertEqual(
            self.stats(run, {"operation": "descriptive", "approved": True}).status_code,
            422,
        )
        response = self.stats(run, {"operation": "spearman", "score_column": "BIS"})
        self.assertEqual(response.json()["code"], "STATS_METADATA_REQUIRED")
        self.assertEqual(
            self.stats(
                run, {"operation": "independent_t", "covariates": ["age"]}
            ).json()["code"],
            "STATS_COVARIATES_UNSUPPORTED",
        )

    def test_multiple_models_never_mixed_and_bio_not_fake_sfc(self):
        d, run, result = self.run_cohort()
        extra = copy.deepcopy(result["results"])
        for r in extra:
            r.update(model_id="multilayer", metric="two_layer_topological_overlap")
        result["results"] += extra
        self.db.put("result", self.pid, result, result["id"])
        self.assertEqual(
            self.stats(run, {"operation": "descriptive"}).json()["code"],
            "STATS_MODEL_REQUIRED",
        )
        response = self.stats(
            run, {"operation": "descriptive", "models": ["statistical", "multilayer"]}
        )
        self.assertEqual(len(response.json()["rows"]), 2)
        self.assertEqual(
            self.stats(
                run, {"operation": "descriptive", "models": ["biophysical"]}
            ).json()["code"],
            "STATS_MODEL_UNAVAILABLE",
        )

    def test_workspace_private_revision_and_dataset_switch(self):
        d, run, _ = self.run_cohort()
        self.workspace(
            dataset_id=d["id"], run_id=run["id"], models=["statistical", "multilayer"]
        )
        ws = self.get("/workspace").json()
        self.assertEqual(ws["run_id"], run["id"])
        other_headers = {"Authorization": "Bearer " + self.viewer["token"]}
        other = self.get("/workspace", other_headers).json()
        self.assertNotEqual(ws.get("actor_id"), other.get("actor_id"))
        stale = self.client.patch(
            self.base + "/workspace",
            headers=self.headers,
            json=dict(expected_revision=0, run_id=None),
        )
        self.assertEqual(stale.status_code, 409)
        new = self.dataset()
        changed = self.workspace(dataset_id=new["id"])
        self.assertIsNone(changed["run_id"])
        self.assertIsNone(changed["thread_id"])

    def test_chat_automatic_run_statistics_memory_and_export(self):
        d, run, result = self.run_cohort()
        m = self.metadata(d)
        self.workspace(dataset_id=d["id"], run_id=run["id"], metadata_id=m["id"])
        a = self.post(
            "/chat", dict(message="统计模型全脑做两组独立样本t检验", use_workspace=True)
        )
        self.assertEqual(a.status_code, 200, a.text)
        a = a.json()
        self.assertTrue(a["statistics_report_id"], a)
        self.assertIn("t检验", a["answer"])
        self.assertIn("BH", a["answer"])
        self.assertEqual(a["run_id"], run["id"])
        count = sum(
            e["stage"] == "statistics.compute" for e in self.db.events(self.pid)
        )
        b = self.post(
            "/chat", dict(message="解释刚才的统计结果", use_workspace=True)
        ).json()
        self.assertEqual(b["thread_id"], a["thread_id"])
        self.assertEqual(b["statistics_report_id"], a["statistics_report_id"])
        self.assertEqual(
            sum(e["stage"] == "statistics.compute" for e in self.db.events(self.pid)),
            count,
        )
        c = self.post(
            "/chat",
            dict(message="统计模型全脑与BIS做Spearman相关分析", use_workspace=True),
        ).json()
        self.assertIn("Spearman", c["answer"])
        self.assertTrue(c["statistics_report_id"])
        z = self.post("/chat", dict(message="导出本次结果", use_workspace=True)).json()
        history = self.get("/threads/" + a["thread_id"] + "/history").json()
        self.assertTrue(history["messages"][-1]["meta"]["export_id"])
        self.assertEqual(len(self.get("/runs").json()), 2)

    def test_node_query_reads_actual_roi(self):
        d, run, result = self.run_cohort()
        self.workspace(dataset_id=d["id"], run_id=run["id"])
        response = self.post(
            "/chat", dict(message="查看ROI r1的节点结果", use_workspace=True)
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("ROI r1", response.json()["answer"])
        expected = f"{result['results'][0]['nodes'][0]['value']:.6f}"
        self.assertIn(expected, response.json()["answer"])

    def test_readonly_chat_keeps_new_controls_and_metadata_can_be_cleared(self):
        d, run, _ = self.run_cohort()
        m = self.metadata(d)
        self.workspace(
            dataset_id=d["id"], run_id=None, thread_id=None, metadata_id=m["id"]
        )
        self.post("/chat", dict(message="按上方设置生成方案", use_workspace=True))
        ws = self.get("/workspace").json()
        parameters = dict(ws["parameters"], sc_threshold=0.02)
        self.workspace(parameters=parameters, metadata_id=None)
        self.post("/chat", dict(message="查询SFC计算原理", use_workspace=True))
        ws = self.get("/workspace").json()
        self.assertEqual(ws["parameters"]["sc_threshold"], 0.02)
        self.assertIsNone(ws["metadata_id"])

    def test_paired_t_aligns_subject_ids_not_row_order(self):
        _, run1, r1 = self.run_cohort()
        _, run2, r2 = self.run_cohort()
        for i, row in enumerate(r2["results"]):
            row["global"]["value"] += (i + 1) * 0.01
        r2["results"].reverse()
        self.db.put("result", self.pid, r2, r2["id"])
        response = self.stats(
            run1, dict(operation="paired_t", comparison_run_id=run2["id"])
        )
        self.assertEqual(response.status_code, 200, response.text)
        row = response.json()["rows"][0]
        a = [r["global"]["value"] for r in r1["results"]]
        b = [r["global"]["value"] for r in reversed(r2["results"])]
        expected = stats.ttest_rel(a, b)
        self.assertEqual(row["n"], 12)
        self.assertAlmostEqual(row["statistic"], expected.statistic)
        self.assertAlmostEqual(row["p_value"], expected.pvalue)

    def test_followup_score_column_and_uncorrected_p_not_q(self):
        d, run, _ = self.run_cohort()
        m = self.metadata(d)
        self.workspace(dataset_id=d["id"], run_id=run["id"], metadata_id=m["id"])
        a = self.post(
            "/chat", dict(message="统计模型全脑做相关分析", use_workspace=True)
        ).json()
        self.assertFalse(a["statistics_report_id"])
        b = self.post(
            "/chat", dict(message="用BIS列，不校正", use_workspace=True)
        ).json()
        self.assertTrue(b["statistics_report_id"], b)
        report = self.get("/statistics/" + b["statistics_report_id"]).json()
        self.assertIsNone(report["rows"][0]["q_value"])
        self.assertEqual(report["protocol"]["request"]["score_column"], "BIS")

    def test_document_wiki_spans_pages_and_stays_draft(self):
        from rag.vector_store import VectorStoreService
        from services.pdf_ingestion import document_wiki

        ctx = Context(self.db, self.owner["user_id"], self.pid)
        knowledge = VectorStoreService(self.db)
        sources = [
            knowledge.add_source(
                ctx, f"paper p{i}", f"page {i} source text", f"page:{i}"
            )
            for i in range(1, 24)
        ]
        document = self.db.put(
            "knowledge_document",
            self.pid,
            dict(title="synthetic", source_ids=[s["id"] for s in sources]),
        )
        result = document_wiki(ctx, knowledge, document["id"])
        self.assertEqual(len(result["draft_ids"]), 2)
        self.assertFalse(result["published"])
        drafts = [ctx.object("wiki", wid) for wid in result["draft_ids"]]
        self.assertEqual(sum(len(d["claims"]) for d in drafts), 23)
        for draft in drafts:
            self.assertEqual(draft["status"], "draft")
            for claim in draft["claims"]:
                self.assertIn(
                    claim["supporting_text"],
                    ctx.object("source", claim["source_id"])["text"],
                )

    def test_natural_model_and_parameter_changes_and_no_text_approval(self):
        d, _, _ = self.run_cohort()
        self.workspace(dataset_id=d["id"], run_id=None, thread_id=None)
        a = self.post(
            "/chat", dict(message="按上方设置生成方案", use_workspace=True)
        ).json()
        self.assertEqual(a["task"]["stage"], "awaiting_approval", a)
        b = self.post(
            "/chat", dict(message="把统计模型SC阈值改为0.01", use_workspace=True)
        ).json()
        self.assertEqual(b["task"]["parameters"]["sc_threshold"], 0.01, b)
        ws = self.get("/workspace").json()
        self.assertEqual(ws["parameters"]["sc_threshold"], 0.01)
        c = self.post("/chat", dict(message="确认执行", use_workspace=True)).json()
        self.assertIsNone(c["run_id"])
        self.assertEqual(
            len([r for r in self.get("/runs").json() if r["kind"] == "analysis"]), 1
        )
        from agent.task_workflow import offline_decision

        original = {"models": ["statistical", "communication"]}
        decision = offline_decision("把通信模型SC阈值改为0.1", original)
        self.assertEqual(decision.requested_models, [])
        self.assertEqual(decision.model_parameters.communication.sc_threshold, 0.1)
