import copy
import csv
import io
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
import httpx
from langchain_openai import (
    ChatOpenAI,
)  # Load SDK classes before transport substitution.
import numpy as np
import tests.test_project as fixtures
from workers.runner import Worker
from computation.statistical import preprocess, calculate
from evals.compare_original import original_functions
from ui.parsing import match_folders
from services.presentation import timeline_rows


class Upload(io.BytesIO):
    def __init__(self, name):
        super().__init__(b"0 1\n1 0")
        self.name = name


class NumericalTests(unittest.TestCase):
    def test_original_script_symmetrization_matches_nodes_and_aggregation(self):
        d = fixtures.dataset_fixture()
        sc = np.asarray(d["records"][0]["sc"], dtype=float)
        sc[0, 1] = 9
        fc = np.asarray(d["records"][0]["fc"], dtype=float)
        original = sc.copy()
        f, _ = original_functions()
        s, c = f["preprocess_sc_fc"](sc, fc)
        expected = f["compute_coupling_for_subject"](s, c)
        params = fixtures.parameters()
        result = calculate(sc, fc, params, d["atlas"])
        np.testing.assert_allclose(
            [n["value"] for n in result["nodes"]], expected, atol=1e-12
        )
        self.assertAlmostEqual(result["global"]["value"], float(np.nanmean(expected)))
        np.testing.assert_array_equal(sc, original)
        sym, _ = preprocess(sc, fc, params)
        np.testing.assert_array_equal(sym, sym.T)

    def test_subject_file_names_are_not_renamed_or_appended_twice(self):
        pairs, missing, _ = match_folders(
            ["sub-a005.txt"], [Upload("SC/sub-a005.txt")], [Upload("FC/sub-a005.txt")]
        )
        self.assertFalse(missing)
        self.assertEqual(pairs[0][0], "sub-a005.txt")
        pairs, missing, _ = match_folders(
            ["sub-a005", "sub-a005.txt"],
            [Upload("sub-a005.txt")],
            [Upload("sub-a005.txt")],
        )
        self.assertTrue(missing)

    def test_timeline_explains_missing_durations_and_derives_span_time(self):
        rows = timeline_rows(
            [
                {
                    "span_id": "a",
                    "stage": "worker",
                    "event": "started",
                    "created": 10.0,
                    "data": {},
                },
                {
                    "span_id": "a",
                    "stage": "worker",
                    "event": "finished",
                    "created": 10.5,
                    "data": {},
                },
                {
                    "span_id": "b",
                    "stage": "x",
                    "event": "changed",
                    "created": 11.0,
                    "data": {},
                },
            ]
        )
        self.assertEqual(rows[1]["耗时毫秒"], "500.0")
        self.assertTrue(all(v is not None for row in rows for v in row.values()))


class V03Tests(unittest.TestCase):
    setUp = fixtures.ProjectTests.setUp
    post = fixtures.ProjectTests.post
    get = fixtures.ProjectTests.get
    dataset = fixtures.ProjectTests.dataset
    inspected = fixtures.ProjectTests.inspected
    plan = fixtures.ProjectTests.plan
    submit = fixtures.ProjectTests.submit

    def test_new_batches_compute_new_jobs_same_plan_remains_idempotent(self):
        d, q = self.inspected()
        body = {
            "dataset_id": d["id"],
            "expected_dataset_hash": d["dataset_hash"],
            "models": ["statistical"],
            "parameters": fixtures.parameters(),
        }
        a = self.post("/plans", dict(body, execution_nonce="batch_A")).json()
        b = self.post("/plans", dict(body, execution_nonce="batch_B")).json()
        self.assertNotEqual(a["plan_hash"], b["plan_hash"])
        for p in (a, b):
            self.post(
                "/plans/" + p["id"] + "/confirm", {"expected_plan_hash": p["plan_hash"]}
            )
        ra = self.submit(a, "a").json()
        rb = self.submit(b, "b").json()
        self.assertNotEqual(ra["id"], rb["id"])
        self.assertEqual(self.submit(a, "a").json()["id"], ra["id"])
        self.assertTrue(self.submit(a, "a").json()["deduplicated"])
        Worker(self.db).run_one()
        Worker(self.db).run_one()
        job = self.get("/runs/" + rb["id"]).json()
        self.assertIsNotNone(job["ended"])
        output = self.get("/runs/" + rb["id"] + "/files/subject_sfc.csv")
        rows = list(csv.DictReader(io.StringIO(output.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["subject_id"], "synthetic_01")
        self.assertAlmostEqual(float(rows[0]["whole_brain_sfc"]), -0.25)
        self.assertEqual(rows[0]["run_id"], rb["id"])
        self.assertTrue(rows[0]["completed_at"])

    def test_approved_symmetrization_does_not_hide_nan(self):
        data = fixtures.dataset_fixture()
        data["sc_preprocessing"] = "mean_symmetrize"
        data["records"][0]["sc"][0][1] = 9
        d, q = self.inspected(data)
        self.assertTrue(q["passed"])
        preview = self.post(
            "/tools",
            {
                "tool": "preview_parameters",
                "arguments": {
                    "dataset_id": d["id"],
                    "parameters": fixtures.parameters(),
                },
            },
        ).json()
        self.assertGreater(preview["records"][0]["sc_asymmetry_before"], 0)
        self.assertEqual(preview["records"][0]["sc_asymmetry_after"], 0)
        data["records"][0]["sc"][0][2] = "NaN"
        d, q = self.inspected(data)
        self.assertFalse(q["passed"])

    def test_old_adapter_plan_is_not_silently_reused_as_new(self):
        d, p = self.plan()
        stored = self.db.get("plan", p["id"], self.pid)
        stored["adapter_version"] = "statistical-0.1.0"
        self.db.put("plan", self.pid, stored, p["id"])
        self.assertEqual(self.submit(p).status_code, 503)

    def connection(self):
        return {
            "mode": "openai_compatible",
            "base_url": "http://127.0.0.1:18888/v1",
            "model": "sdk_protocol_test",
            "api_key": "synthetic-test-secret",
            "timeout_seconds": 10,
            "enable": True,
        }

    def test_project_model_secrets_permissions_and_real_sdk_tool_loop(self):
        saved = self.client.put(
            self.base + "/model/settings", headers=self.headers, json=self.connection()
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertNotIn("synthetic-test-secret", saved.text)
        self.assertEqual(
            self.db.get("project", self.pid, self.pid)["name"], "synthetic_project"
        )
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(
            self.client.put(
                self.base + "/model/settings", headers=h, json=self.connection()
            ).status_code,
            403,
        )
        captured = []

        def provider(request):
            body = json.loads(request.content)
            captured.append(body)
            if not body.get("tools"):
                message = {"role": "assistant", "content": "连接成功。"}
                reason = "stop"
            elif any(m.get("role") == "tool" for m in body["messages"]):
                message = {
                    "role": "assistant",
                    "content": "已读取检索工具：Spearman，负FC置零，SC均值对称化。",
                }
                reason = "stop"
            else:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "tool-1",
                            "type": "function",
                            "function": {
                                "name": "retrieve_evidence",
                                "arguments": json.dumps({"query": "统计SFC Spearman"}),
                            },
                        }
                    ],
                }
                reason = "tool_calls"
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-local-test",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "sdk_protocol_test",
                    "choices": [
                        {"index": 0, "message": message, "finish_reason": reason}
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 5,
                        "total_tokens": 15,
                    },
                },
            )

        def client(timeout):
            return httpx.Client(
                transport=httpx.MockTransport(provider), trust_env=False
            )

        with patch("model.factory.create_http_client", side_effect=client):
            test = self.post("/model/test")
            self.assertEqual(test.status_code, 200, test.text)
            self.assertTrue(test.json()["ok"])
            reply = self.post(
                "/chat", {"message": "请先调用检索工具，再解释统计SFC Spearman。"}
            )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["mode"], "configured_model")
        self.assertIn("已读取检索工具", reply.json()["answer"])
        self.assertGreaterEqual(len(captured), 3)
        self.assertTrue(
            any(
                any(m.get("role") == "tool" for m in b.get("messages", []))
                for b in captured
            )
        )
        status = self.get("/model/status")
        self.assertTrue(status.json()["last_test"]["ok"])
        self.assertNotIn("synthetic-test-secret", status.text)
        self.assertNotIn(
            "synthetic-test-secret",
            json.dumps(self.db.events(self.pid), ensure_ascii=False),
        )
        # Text probe + rejected probe tool call + two chat tool-cycle calls.
        self.assertEqual(self.get("/metrics").json()["llm_calls"], len(captured))
        self.assertEqual(
            self.get("/metrics").json()["input_tokens_known"], 10 * len(captured)
        )

    def test_invalid_model_endpoint_is_rejected_without_sending_credentials(self):
        value = self.connection()
        value["base_url"] = "http://169.254.169.254/latest"
        self.assertEqual(
            self.client.put(
                self.base + "/model/settings", headers=self.headers, json=value
            ).status_code,
            422,
        )
        value["base_url"] = "https://user:password@example.com/v1"
        self.assertEqual(
            self.client.put(
                self.base + "/model/settings", headers=self.headers, json=value
            ).status_code,
            422,
        )


if __name__ == "__main__":
    unittest.main()
