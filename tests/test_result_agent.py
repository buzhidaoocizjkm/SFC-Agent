"""Answer-path regression. Screenshot values are rounded read-only fixtures.

The real SDK uses scripted HTTP responses here; no cloud-model quality is claimed.
"""

import copy
import json
import time
import unittest
from unittest.mock import patch

import httpx
from langchain_openai import ChatOpenAI

from tests import test_project as fixtures
from storage.database import uid
from services.result_analysis import describe_results, narrate_analysis
from services.security import Context
from model.diagnostics import final_text
from langchain_core.messages import AIMessage


class ResultAgentTests(unittest.TestCase):
    setUp = fixtures.ProjectTests.setUp
    post = fixtures.ProjectTests.post
    get = fixtures.ProjectTests.get
    plan = fixtures.ProjectTests.plan
    inspected = fixtures.ProjectTests.inspected
    dataset = fixtures.ProjectTests.dataset
    submit = fixtures.ProjectTests.submit

    def screenshot_run(self):
        """Reader fixture, not matrix computation or the user's missing second FC."""
        pid = self.pid
        dataset = self.db.put(
            "dataset",
            pid,
            {
                "name": "screenshot_rounded_fixture_only",
                "atlas": [{}] * 400,
                "records": [{}, {}],
                "fc_representation": "fisher_z",
            },
        )
        plan = self.db.put(
            "plan",
            pid,
            {
                "dataset_id": dataset["id"],
                "parameters": fixtures.parameters(),
                "adapter_version": "statistical-0.2.0",
            },
        )
        globals_ = [0.101033, 0.055967]
        nets = [
            dict(
                Cont=0.070383,
                Default=0.061100,
                DorsAttn=0.081804,
                Limbic=0.078184,
                SalVentAttn=0.097269,
                SomMot=0.094214,
                Vis=0.222480,
            ),
            dict(
                Cont=0.067001,
                Default=0.057799,
                DorsAttn=0.038400,
                Limbic=0.001211,
                SalVentAttn=0.052459,
                SomMot=0.113549,
                Vis=0.007479,
            ),
        ]

        def metric(v):
            return {
                "value": v,
                "accepted": True,
                "n_total_nodes": 400,
                "n_valid_nodes": 400,
                "coverage": 1.0,
                "missing_reason": None,
            }

        records = [
            {
                "subject_id": sid,
                "session_id": "",
                "run_label": "",
                "metric": "spearman",
                "global": metric(g),
                "networks": {n: metric(v) for n, v in ns.items()},
                "nodes": [],
            }
            for sid, g, ns in zip(["sub-a005", "sub-e006"], globals_, nets)
        ]
        rid = uid()
        result = self.db.put(
            "result",
            pid,
            {"run_id": rid, "status": "completed", "results": records, "files": {}},
        )
        with self.db.connect() as c:
            c.execute(
                "INSERT INTO jobs(id,project_id,actor_id,plan_id,task_key,idempotency_key,payload_hash,status,created,started,ended,result_ref,trace_id) VALUES(?,?,?,?,?,?,?,'completed',?,?,?,?,?)",
                (
                    rid,
                    pid,
                    self.owner["user_id"],
                    plan["id"],
                    uid(),
                    uid(),
                    uid(),
                    time.time() - 2,
                    time.time() - 1,
                    time.time(),
                    result["id"],
                    uid(),
                ),
            )
        return rid, result

    def activate(self):
        self.client.patch(
            self.base + "/settings",
            headers=self.headers,
            json={"allow_external_llm": True},
        )

    def sdk(self, handler):
        return ChatOpenAI(
            api_key="test-only-secret",
            base_url="https://unit.invalid/v1",
            model="protocol-test-only",
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )

    def response(self, content=None, tools=None):
        return httpx.Response(
            200,
            json={
                "id": "local-test",
                "object": "chat.completion",
                "created": 1,
                "model": "protocol-test-only",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls" if tools else "stop",
                        "message": {
                            "role": "assistant",
                            "content": content,
                            "tool_calls": tools or [],
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 40,
                    "total_tokens": 140,
                },
            },
        )

    def test_screenshot_result_gets_analysis_not_planning_note(self):
        rid, _ = self.screenshot_run()
        self.activate()
        bodies = []

        def handler(request):
            body = json.loads(request.content)
            bodies.append(body)
            if body.get("tools"):
                return self.response(
                    json.dumps(
                        {
                            "summary": "已复核，按原值描述，不能推断显著性。",
                            "observations": [],
                            "questions": [],
                            "recommendation": "informational",
                        },
                        ensure_ascii=False,
                    )
                )
            self.assertNotIn("tools", body)
            self.assertIn("sub-e006", str(body["messages"]))
            return self.response(
                "sub-a005全脑SFC为0.101033，sub-e006为0.055967，前者较高。视觉网络的个体差异明显；仅有两条记录，不能据此判断人群差异。"
            )

        with patch(
            "agent.react_agent.ChatModelFactory.generator",
            side_effect=lambda *args, **kw: self.sdk(handler),
        ):
            r = self.post(
                "/chat",
                {"message": "对于我们现在的结果进行一个简要的分析", "run_id": rid},
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mode"], "configured_model")
        self.assertEqual(len(bodies), 2)
        self.assertNotIn("当前方案没有", r.json()["answer"])
        self.assertIn("0.055967", r.json()["answer"])
        self.assertEqual(len(self.db.list("agent_approval", self.pid)), 0)

    def test_offline_analysis_has_difference_ranking_and_scope(self):
        rid, _ = self.screenshot_run()
        r = self.post("/chat", {"message": "简要分析这次结果", "run_id": rid}).json()
        self.assertIn("0.045066", r["answer"])
        self.assertIn("Vis", r["answer"])
        self.assertIn("不能", r["answer"])
        self.assertEqual(r["mode"], "offline_extractive")

    def test_empty_reasoning_response_is_marked_failed_with_local_analysis(self):
        rid, _ = self.screenshot_run()
        self.activate()
        with patch(
            "agent.react_agent.ChatModelFactory.generator",
            side_effect=lambda *args, **kw: self.sdk(lambda r: self.response("")),
        ):
            r = self.post(
                "/chat", {"message": "告诉我数据的结果", "run_id": rid}
            ).json()
        self.assertEqual(r["mode"], "degraded_extractive")
        self.assertEqual(r["answer_meta"]["failure"]["code"], "MODEL_EMPTY_ANSWER")
        self.assertIn("0.045066", r["answer"])
        self.assertIn("本地描述性分析", r["answer"])

    def test_internal_plan_and_unsupported_pvalue_are_rejected(self):
        rid, _ = self.screenshot_run()
        self.activate()
        for content in [
            "用户要求分析2人的结果，需要读取数据。",
            "全脑SFC为0.101033，p=0.001，可以确诊。",
        ]:
            with patch(
                "agent.react_agent.ChatModelFactory.generator",
                side_effect=lambda *args, **kw: self.sdk(
                    lambda r: self.response(content)
                ),
            ):
                reply = self.post(
                    "/chat", {"message": "分析结果", "run_id": rid}
                ).json()
            self.assertEqual(reply["mode"], "degraded_extractive")
            self.assertEqual(
                reply["answer_meta"]["failure"]["code"], "MODEL_INCOMPLETE_ANSWER"
            )
            self.assertNotIn("p=0.001", reply["answer"])

    def test_provider_failure_is_actionable_and_does_not_log_key(self):
        rid, _ = self.screenshot_run()
        self.activate()

        def handler(request):
            return httpx.Response(
                401,
                json={
                    "error": {
                        "message": "test-only-secret echoed by provider",
                        "type": "authentication_error",
                    }
                },
            )

        with patch(
            "agent.react_agent.ChatModelFactory.generator",
            side_effect=lambda *args, **kw: self.sdk(handler),
        ):
            r = self.post("/chat", {"message": "分析结果", "run_id": rid}).json()
        self.assertEqual(r["answer_meta"]["failure"]["code"], "MODEL_AUTH_FAILED")
        events = self.db.events(self.pid, r["trace_id"])
        self.assertNotIn("test-only-secret", json.dumps(events, ensure_ascii=False))
        self.assertIn("0.055967", r["answer"])

    def test_summary_uses_all_records_not_first_five(self):
        rid, result = self.screenshot_run()
        rows = result["results"]
        result["results"] = [
            dict(copy.deepcopy(rows[0]), subject_id="fixture_" + str(i))
            for i in range(14)
        ]
        result["results"][-1]["global"]["value"] = -0.9
        self.db.put("result", self.pid, result, result["id"])
        value = describe_results(Context(self.db, self.owner["user_id"], self.pid), rid)
        self.assertEqual(value["record_count"], 14)
        self.assertEqual(value["global_min"], -0.9)
        self.assertEqual(value["subjects_shown"], 14)

    def test_invalid_coverage_values_do_not_enter_descriptive_mean(self):
        rid, result = self.screenshot_run()
        result["results"][1]["global"].update(accepted=False, value=0.9)
        self.db.put("result", self.pid, result, result["id"])
        value = describe_results(Context(self.db, self.owner["user_id"], self.pid), rid)
        self.assertEqual(value["valid_global_count"], 1)
        self.assertAlmostEqual(value["global_mean"], 0.101033)
        self.assertIsNone(value["pair_comparison"])

    def test_model_profile_is_explicit_and_old_config_remains_valid(self):
        body = {
            "mode": "openai_compatible",
            "base_url": "https://unit.invalid/v1",
            "model": "qwen-plus",
            "api_key": "local-secret",
            "enable": True,
        }
        for profile in ["standard", "dashscope_non_thinking"]:
            r = self.client.put(
                self.base + "/model/settings",
                headers=self.headers,
                json=dict(body, compatibility_profile=profile, max_output_tokens=2048),
            )
            self.assertEqual(r.status_code, 200, r.text)
            from model.factory import ChatModelFactory

            model = ChatModelFactory().generator(
                Context(self.db, self.owner["user_id"], self.pid)
            )
            self.assertEqual(
                model.extra_body,
                {"enable_thinking": False} if profile != "standard" else None,
            )
            model.http_client.close()

    def test_tool_probe_checks_full_three_step_protocol(self):
        self.client.put(
            self.base + "/model/settings",
            headers=self.headers,
            json={
                "mode": "openai_compatible",
                "base_url": "https://unit.invalid/v1",
                "model": "protocol-test",
                "api_key": "local-secret",
                "enable": True,
            },
        )
        calls = []

        def handler(request):
            b = json.loads(request.content)
            calls.append(b)
            if not b.get("tools"):
                return self.response("连接成功")
            if any(m["role"] == "tool" for m in b["messages"]):
                return self.response("sfc-probe")
            return self.response(
                tools=[
                    {
                        "id": "probe",
                        "type": "function",
                        "function": {
                            "name": "probe_echo",
                            "arguments": '{"value":"sfc-probe"}',
                        },
                    }
                ]
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda timeout: httpx.Client(
                transport=httpx.MockTransport(handler)
            ),
        ):
            r = self.post("/model/test")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["tool_calling_ok"])
        self.assertEqual(len(calls), 3)
        self.assertTrue(self.get("/model/status").json()["last_test_current"])

    def test_profile_exposes_four_roles_and_prompt_files(self):
        p = self.get("/agent/profile").json()
        self.assertEqual(p["agent_count"], 4)
        self.assertIn("analyze_results", p["tools"])
        self.assertIn("结果解读", p["prompts"]["result_interpreter"]["text"])
        self.assertIn("不是最终用户回答", p["prompts"]["planner"]["text"])

    def test_comparison_can_target_subjects_after_first_twelve(self):
        rid, result = self.screenshot_run()
        base = result["results"][0]
        result["results"] = [
            dict(copy.deepcopy(base), subject_id="fixture_" + str(i)) for i in range(14)
        ]
        result["results"][-1]["global"]["value"] = -0.9
        self.db.put("result", self.pid, result, result["id"])
        r = self.post(
            "/chat", {"message": "比较fixture_0和fixture_13的结果", "run_id": rid}
        ).json()
        self.assertIn("fixture_13", r["answer"])
        self.assertIn("-0.900000", r["answer"])
        self.assertNotIn("fixture_1**", r["answer"])

    def test_new_key_invalidates_previous_connection_test(self):
        body = {
            "mode": "openai_compatible",
            "base_url": "https://unit.invalid/v1",
            "model": "protocol-test",
            "api_key": "local-secret",
            "enable": True,
        }
        self.client.put(self.base + "/model/settings", headers=self.headers, json=body)
        with patch(
            "model.factory.create_http_client",
            side_effect=lambda timeout: httpx.Client(
                transport=httpx.MockTransport(lambda r: self.response("连接成功"))
            ),
        ):
            self.post("/model/test")
        self.assertTrue(self.get("/model/status").json()["last_test_current"])
        self.client.put(
            self.base + "/model/settings",
            headers=self.headers,
            json=dict(body, api_key="replacement-test-key"),
        )
        self.assertFalse(self.get("/model/status").json()["last_test_current"])

    def test_reasoning_blocks_never_become_final_answer(self):
        self.assertEqual(
            final_text(
                AIMessage(content="<think>private test reasoning</think>全脑值0.1")
            ),
            "全脑值0.1",
        )
        from model.diagnostics import EmptyModelAnswer

        with self.assertRaises(EmptyModelAnswer):
            final_text(
                AIMessage(
                    content="",
                    additional_kwargs={"reasoning_content": "private test reasoning"},
                )
            )

    def test_common_read_queries_never_go_through_write_planner(self):
        rid, _ = self.screenshot_run()
        self.activate()
        for text in [
            "哪个网络差异最大？",
            "这些值说明什么？",
            "Limbic为什么低？",
            "查看节点结果",
        ]:
            calls = []

            def handler(request):
                body = json.loads(request.content)
                calls.append(body)
                if body.get("tools"):
                    return self.response(
                        json.dumps(
                            {
                                "summary": "已复核。",
                                "observations": [],
                                "questions": [],
                                "recommendation": "informational",
                            }
                        )
                    )
                return self.response(
                    "本次sub-a005全脑SFC为0.101033；具体网络的差异只能作描述性解释。"
                )

            with patch(
                "agent.react_agent.ChatModelFactory.generator",
                side_effect=lambda *args, **kw: self.sdk(handler),
            ):
                answer = self.post("/chat", {"message": text, "run_id": rid}).json()
            self.assertEqual(answer["mode"], "configured_model")
            self.assertIn(len(calls), [1, 2])

    def test_grounded_network_difference_alone_is_a_valid_answer(self):
        rid, _ = self.screenshot_run()
        value = describe_results(Context(self.db, self.owner["user_id"], self.pid), rid)
        from agent.react_agent import validate_interpretation

        validate_interpretation("视觉网络两条记录的差为0.215001。", value)

    def test_mechanism_question_can_retrieve_methods_without_changing_result(self):
        rid, _ = self.screenshot_run()
        reply = self.post(
            "/chat", {"message": "Limbic为什么低，计算原理是什么？", "run_id": rid}
        ).json()
        events = self.db.events(self.pid, reply["trace_id"])
        self.assertTrue(
            any(
                e["stage"] == "tool.retrieve_evidence" and e["event"] == "finished"
                for e in events
            )
        )
        self.assertIn("0.001211", reply["answer"])
