"""Complete plans, autonomous continuation, real observations, unified activity and async UI requests."""

import base64, copy, json, time, unittest
from unittest.mock import patch
from tests import test_project as f
from workers.runner import Worker
from services.security import DomainError, Context
from services.assistant_requests import process
from schemas.execution import default_steps, validate_steps


class OrchestrationTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get
    dataset = f.ProjectTests.dataset
    inspected = f.ProjectTests.inspected

    def workspace(self, **patch):
        current = self.get("/workspace").json()
        r = self.client.patch(
            self.base + "/workspace",
            headers=self.headers,
            json=dict(expected_revision=current["revision"], **patch),
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def prepared(self, models=None):
        d, q = self.inspected()
        self.workspace(dataset_id=d["id"], models=models or ["statistical"])
        r = self.post(
            "/chat", dict(message="按当前设置生成完整分析方案", use_workspace=True)
        )
        self.assertEqual(r.status_code, 200, r.text)
        a = r.json()
        self.assertEqual(a["task"]["stage"], "awaiting_approval", a)
        return d, a

    def wait_request(self, item):
        process(self.db, item["id"], self.pid)
        for _ in range(100):
            r = self.get("/assistant/requests/" + item["id"]).json()
            if r["status"] not in ["queued", "running"]:
                return r
            time.sleep(0.01)
        self.fail("assistant request did not finish")

    def confirm(self, reply):
        task = reply["task"]
        r = self.post(
            "/threads/" + reply["thread_id"] + "/confirm",
            dict(plan_id=task["plan_id"], expected_plan_hash=task["plan_hash"]),
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_full_plan_is_saved_before_confirmation_and_autonomously_finishes(self):
        d, reply = self.prepared()
        e = reply["task"]["execution"]
        self.assertEqual(len(e["steps"]), 10)
        self.assertEqual([s["status"] for s in e["steps"][:5]], ["completed"] * 5)
        self.assertEqual(e["steps"][5]["status"], "waiting")
        self.assertFalse(
            [j for j in self.get("/runs").json() if j["kind"] == "analysis"]
        )
        submitted = self.confirm(reply)
        Worker(self.db).run_one()
        # No UI refresh/resume endpoint is needed to finish the remaining plan.
        done = self.get("/threads/" + reply["thread_id"] + "/task").json()["task"]
        self.assertEqual(done["stage"], "completed", done)
        self.assertTrue(
            all(s["status"] == "completed" for s in done["execution"]["steps"][:-1])
        )
        self.assertEqual(done["execution"]["steps"][-1]["status"], "skipped")
        self.assertIn("-0.250000", done["execution_report"])
        ws = self.get("/workspace").json()
        run = self.get("/runs/" + submitted["run_id"]).json()
        feed = self.get("/activity").json()
        self.assertEqual(ws["display_id"], run["display_id"])
        self.assertEqual(ws["display_id"], feed["display_id"])
        self.assertRegex(
            run["display_id"], r"synthetic_four_nodes_\d{8}-\d{6}_[a-f0-9]{4}"
        )
        self.assertEqual(feed["progress"]["completed"], 1)
        csv = self.get("/runs/" + run["id"] + "/files/subject_sfc.csv").text
        self.assertIn(run["display_id"], csv)

    def test_transient_failure_replans_preserves_completed_steps_and_retries(self):
        d, q = self.inspected()
        gateway = self.app.state.gateway
        original = gateway.call
        calls = []

        async def flaky(ctx, name, args, timeout=5):
            calls.append(name)
            if name == "preview_parameters" and calls.count(name) == 1:
                raise DomainError(
                    "READ_BUSY", "synthetic temporary preview failure", 503
                )
            return await original(ctx, name, args, timeout)

        with patch.object(gateway, "call", side_effect=flaky):
            r = self.post(
                "/chat", dict(message="生成完整分析方案", dataset_id=d["id"])
            ).json()
        self.assertEqual(r["task"]["stage"], "awaiting_approval", r)
        e = r["task"]["execution"]
        self.assertEqual(e["revision"], 2)
        self.assertEqual(e["replans"][0]["strategy"], "retry_step")
        self.assertIn("inspect", e["replans"][0]["preserved_steps"])
        self.assertEqual(calls.count("preview_parameters"), 2)
        self.assertEqual(len(self.db.list("plan", self.pid)), 1)
        events = [e for e in self.db.events(self.pid) if e["stage"] == "execution.step"]
        opened = {e["span_id"] for e in events if e["event"] == "started"}
        closed = {
            e["span_id"]
            for e in events
            if e["event"] in ["finished", "waiting", "blocked", "failed"]
        }
        self.assertFalse(
            opened - closed, "Recovered attempts must not stay active in the UI"
        )

    def test_missing_model_requirements_are_all_reported_without_dropping_models(self):
        d, q = self.inspected()
        self.workspace(dataset_id=d["id"], models=["communication", "biophysical"])
        r = self.post("/chat", dict(message="生成方案", use_workspace=True)).json()
        self.assertEqual(r["task"]["stage"], "awaiting_parameters")
        self.assertIn("communication", r["task"]["error"]["message"])
        self.assertIn("biophysical", r["task"]["error"]["message"])
        self.assertEqual(r["task"]["models"], ["communication", "biophysical"])
        self.assertEqual(r["task"]["execution"]["steps"][1]["status"], "completed")

    def test_async_messages_report_status_and_reuse_current_conversation(self):
        d, q = self.inspected()
        self.workspace(dataset_id=d["id"])
        item = self.post(
            "/assistant/messages", dict(message="生成完整分析方案", use_workspace=True)
        ).json()
        result = self.wait_request(item)
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(result["reply"]["task"]["stage"], "awaiting_approval")
        self.assertEqual(self.get("/workspace").json()["thread_id"], item["thread_id"])
        feed = self.get("/activity").json()
        self.assertTrue(feed["events"])
        self.assertEqual(feed["display_id"], item["display_id"])

    def test_typed_statistics_is_gated_until_actual_results_exist(self):
        d, q = self.inspected()
        self.workspace(dataset_id=d["id"])
        item = self.post(
            "/assistant/messages",
            dict(
                message="执行统计分析",
                use_workspace=True,
                statistics_request=dict(operation="descriptive"),
            ),
        ).json()
        result = self.wait_request(item)
        self.assertEqual(result["status"], "completed")
        self.assertIn("先完成", result["reply"]["answer"])
        self.assertFalse(self.db.list("statistical_report", self.pid))

    def test_new_analysis_has_distinct_display_code_without_changing_old_run_id(self):
        d, r = self.prepared()
        submitted = self.confirm(r)
        Worker(self.db).run_one()
        old = self.get("/runs/" + submitted["run_id"]).json()
        again = self.post(
            "/chat", dict(message="按相同参数再算一次", use_workspace=True)
        ).json()
        self.assertEqual(again["task"]["stage"], "awaiting_approval")
        self.assertNotEqual(
            self.get("/workspace").json()["display_id"], old["display_id"]
        )
        self.assertEqual(
            self.get("/runs/" + old["id"]).json()["display_id"], old["display_id"]
        )

    def test_plan_validator_rejects_skipped_confirmation_and_future_dependencies(self):
        rows = [s.model_dump() for s in default_steps()]
        bad = copy.deepcopy(rows)
        bad.pop(5)
        with self.assertRaises(ValueError):
            validate_steps(bad)
        bad = copy.deepcopy(rows)
        bad[1]["depends_on"] = ["compute"]
        with self.assertRaises(ValueError):
            validate_steps(bad)

    def test_replan_stop_remains_paused_until_an_explicit_new_plan(self):
        from schemas.execution import ReplanDecision

        d, _ = self.inspected()
        gateway = self.app.state.gateway
        original = gateway.call
        calls = []

        async def flaky(ctx, name, args, timeout=5):
            if name == "preview_parameters":
                calls.append(name)
                raise DomainError("READ_BUSY", "synthetic failure", 503)
            return await original(ctx, name, args, timeout)

        stop = ReplanDecision(
            strategy="stop",
            reason="需要人工核对输入",
            user_message="已暂停，请核对后重新制定计划。",
        )
        with patch.object(gateway, "call", side_effect=flaky), patch(
            "agent.agents.planner.PlannerAgent.replan",
            return_value=(stop, "scripted_test"),
        ):
            reply = self.post(
                "/chat", dict(message="生成完整分析方案", dataset_id=d["id"])
            ).json()
            self.assertEqual(reply["task"]["error"]["code"], "EXECUTION_STOPPED")
            status = self.post(
                "/chat", dict(message="当前状态", thread_id=reply["thread_id"])
            ).json()
            self.assertEqual(status["task"]["stage"], "blocked")
            self.assertEqual(len(calls), 1)
        restarted = self.post(
            "/chat", dict(message="生成完整分析方案", thread_id=reply["thread_id"])
        ).json()
        self.assertEqual(restarted["task"]["stage"], "awaiting_approval", restarted)

    def test_foreign_private_activity_and_requests_are_not_visible(self):
        d, r = self.prepared()
        sid = self.get("/workspace").json()["analysis_session_id"]
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(self.get("/activity?session_id=" + sid, h).status_code, 403)

    def test_import_upload_automatically_enters_agent_plan_without_manual_chat(self):
        fixture = f.dataset_fixture()
        payload = {k: v for k, v in fixture.items() if k != "records"}
        payload.update(
            subject_ids=["synthetic_01"], roi_order_confirmed=True, start_agent=True
        )
        iid = self.post("/imports", payload).json()["id"]
        self.post("/imports/" + iid + "/pair", fixture["records"][0])
        finalized = self.post("/imports/" + iid + "/finalize")
        self.assertEqual(finalized.status_code, 200, finalized.text)
        result = self.wait_request(finalized.json()["assistant_request"])
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(result["reply"]["task"]["stage"], "inspecting")
        Worker(self.db).run_one()
        task = self.get("/threads/" + result["thread_id"] + "/task").json()["task"]
        self.assertEqual(task["stage"], "awaiting_approval", task)
        self.assertEqual(len(task["execution"]["steps"]), 10)

    def test_all_five_models_follow_one_plan_and_publish_four_sfc_metrics_and_bio(self):
        from tests.test_multimodel import fixture, settings
        from computation.fastdmf_native import status

        if not status()["available"]:
            self.skipTest("native core not built")
        data = fixture()[0]
        d, q = self.inspected(data)
        models = [
            "statistical",
            "communication",
            "graph_harmonic",
            "multilayer",
            "biophysical",
        ]
        self.workspace(dataset_id=d["id"], models=models, model_parameters=settings())
        reply = self.post(
            "/chat", dict(message="生成完整分析方案", use_workspace=True)
        ).json()
        self.assertEqual(reply["task"]["stage"], "awaiting_approval", reply)
        submitted = self.confirm(reply)
        Worker(self.db).run_one()
        task = self.get("/threads/" + reply["thread_id"] + "/task").json()["task"]
        self.assertEqual(task["stage"], "completed", task)
        overview = self.get("/runs/" + submitted["run_id"] + "/overview").json()
        self.assertEqual(len(overview["global_rows"]), 4)
        self.assertEqual(len(overview["biophysical_rows"]), 1)
        self.assertEqual(self.get("/activity").json()["progress"]["total"], 5)

    def test_actual_sdk_accepts_full_plan_and_replanning_tool_schema(self):
        import httpx
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage
        from services.model_settings import save
        from schemas.contracts import ModelConnectionInput
        from agent.agents.planner import PlannerAgent

        ctx = Context(self.db, self.owner["user_id"], self.pid)
        save(
            ctx,
            ModelConnectionInput(
                mode="openai_compatible",
                base_url="https://unit.invalid/v1",
                model="scripted-only",
                api_key="test-only",
            ),
        )
        seen = []

        def handler(request):
            body = json.loads(request.content)
            names = [t["function"]["name"] for t in body["tools"]]
            seen.append(names)
            name = "ReplanDecision" if "ReplanDecision" in names else "AnalysisDecision"
            args = (
                dict(
                    strategy="retry_step",
                    reason="临时读取失败，保留已完成步骤",
                    user_message="重试当前读取步骤",
                )
                if name == "ReplanDecision"
                else dict(
                    action="prepare",
                    goal="计算全部模型",
                    execution_steps=[s.model_dump() for s in default_steps()],
                )
            )
            return httpx.Response(
                200,
                json={
                    "id": "scripted",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "scripted-only",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_test",
                                        "type": "function",
                                        "function": {
                                            "name": name,
                                            "arguments": json.dumps(args),
                                        },
                                    }
                                ],
                            },
                        }
                    ],
                },
            )

        def factory(*args, **kwargs):
            return ChatOpenAI(
                api_key="test-only",
                base_url="https://unit.invalid/v1",
                model="scripted-only",
                max_retries=0,
                http_client=httpx.Client(
                    transport=httpx.MockTransport(handler), trust_env=False
                ),
            )

        planner = PlannerAgent()
        with patch("model.factory.ChatModelFactory.generator", side_effect=factory):
            decision, mode = planner.decide(
                ctx, {"messages": [HumanMessage(content="生成完整分析方案")]}, None
            )
            self.assertEqual(mode, "configured_model")
            self.assertEqual(len(decision.execution_steps), 10)
            task = dict(
                goal=decision.goal,
                execution={
                    "steps": [
                        dict(s.model_dump(), status="completed" if i < 2 else "pending")
                        for i, s in enumerate(default_steps())
                    ]
                },
            )
            revised, mode = planner.replan(
                ctx, task, {"code": "READ_BUSY", "message": "temporary", "status": 503}
            )
        self.assertEqual(mode, "configured_model")
        self.assertEqual(revised.strategy, "retry_step")
        self.assertIn(["AnalysisDecision"], seen)
        self.assertIn(["ReplanDecision"], seen)

    def test_failed_model_job_is_replanned_and_retried_without_new_run(self):
        import workers.runner as runner

        _, reply = self.prepared()
        submitted = self.confirm(reply)
        original = runner.calculate
        with patch(
            "workers.runner.calculate", side_effect=ValueError("SYNTHETIC_TRANSIENT")
        ):
            Worker(self.db).run_one()
        waiting = self.get("/threads/" + reply["thread_id"] + "/task").json()["task"]
        self.assertEqual(waiting["stage"], "queued", waiting)
        self.assertEqual(
            waiting["execution"]["replans"][-1]["strategy"], "retry_failed_models"
        )
        Worker(self.db).run_one()
        done = self.get("/threads/" + reply["thread_id"] + "/task").json()["task"]
        self.assertEqual(done["stage"], "completed")
        self.assertEqual(done["run_id"], submitted["run_id"])
        self.assertEqual(
            len([r for r in self.get("/runs").json() if r["kind"] == "analysis"]), 1
        )

    def test_statistics_updates_the_same_plan_after_results(self):
        _, reply = self.prepared()
        self.confirm(reply)
        Worker(self.db).run_one()
        request = self.post(
            "/assistant/messages",
            dict(
                message="执行描述性统计",
                use_workspace=True,
                statistics_request=dict(operation="descriptive"),
            ),
        ).json()
        completed = self.wait_request(request)
        self.assertEqual(completed["status"], "completed", completed)
        task = self.get("/threads/" + reply["thread_id"] + "/task").json()["task"]
        step = next(s for s in task["execution"]["steps"] if s["key"] == "statistics")
        self.assertEqual(step["status"], "completed")
        self.assertEqual(
            step["observation"]["report_id"], completed["reply"]["statistics_report_id"]
        )
        self.assertEqual(task["stage"], "completed")
