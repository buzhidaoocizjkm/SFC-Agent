"""Conversation lifecycle and fragment isolation; private cache invalidation."""

import copy
import unittest
from unittest.mock import patch
import httpx
import streamlit as st
from streamlit.testing.v1 import AppTest
from ui.client import ApiClient


class ClientCacheTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        p = patch.object(st, "session_state", self.state)
        p.start()
        self.addCleanup(p.stop)
        self.calls = []
        self.transports = []
        self.version = 0
        original = httpx.Client

        def handler(req):
            self.calls.append((req.method, str(req.url)))
            if req.method != "GET":
                self.version += 1
            return httpx.Response(
                200,
                json={
                    "version": self.version,
                    "path": req.url.path,
                    "actor": req.headers.get("authorization"),
                    "items": [1, 2],
                },
            )

        def create(**kwargs):
            client = original(transport=httpx.MockTransport(handler), **kwargs)
            self.transports.append(client)
            return client

        p = patch("ui.client.httpx.Client", side_effect=create)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: [c.close() for c in self.transports])

    def test_connection_is_reused_and_cached_json_is_not_mutated_by_callers(self):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        first = a.get("/immutable", cache_seconds=120)
        first["items"].append(3)
        second = ApiClient(a.base, a.token, "p").get("/immutable", cache_seconds=120)
        self.assertEqual(second["items"], [1, 2])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.transports), 1)

    def test_workspace_and_history_remain_live_without_opt_in_cache(self):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        for _ in range(2):
            a.get("/workspace")
            a.get("/threads/t/history")
        self.assertEqual(len(self.calls), 4)

    def test_write_invalidates_read_cache_before_next_read(self):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        old = a.get("/immutable", cache_seconds=120)
        a.request("PATCH", "/workspace", {})
        new = a.get("/immutable", cache_seconds=120)
        self.assertNotEqual(old["version"], new["version"])
        self.assertEqual(len(self.calls), 3)

    def test_changed_result_reference_never_reuses_a_previous_result(self):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        a.get("/runs/r/overview", cache_seconds=120, cache_token="old-result")
        self.version = 1
        new = a.get("/runs/r/overview", cache_seconds=120, cache_token="new-result")
        self.assertEqual(new["version"], 1)
        self.assertEqual(len(self.calls), 2)

    def test_project_and_authentication_changes_do_not_share_private_cached_content(
        self,
    ):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        a.get("/immutable", cache_seconds=120)
        ApiClient(a.base, a.token, "q").get("/immutable", cache_seconds=120)
        self.state["chat_pending_p"] = {"message": "private old draft"}
        self.state["chat_selected_report_pt"] = "old-private-report"
        b = ApiClient(a.base, "test-b", "p").get("/immutable", cache_seconds=120)
        self.assertEqual(b["actor"], "Bearer test-b")
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(self.transports[0].is_closed)
        self.assertNotIn("chat_pending_p", self.state)
        self.assertNotIn("chat_selected_report_pt", self.state)

    def test_expired_cache_is_fetched_again(self):
        a = ApiClient("https://unit.invalid", "test-a", "p")
        clock = [100.0]
        with patch("ui.client.time.monotonic", side_effect=lambda: clock[0]):
            a.get("/immutable", cache_seconds=5)
            clock[0] += 6
            a.get("/immutable", cache_seconds=5)
        self.assertEqual(len(self.calls), 2)


def fixture_client():
    from schemas.model_parameters import ModelParameters
    from agent.task_workflow import DEFAULT_PARAMETERS

    if "_ui_ws" not in st.session_state:
        st.session_state["_ui_ws"] = dict(
            revision=1,
            dataset_id="d",
            thread_id="t",
            run_id=None,
            metadata_id=None,
            models=["statistical"],
            parameters=dict(DEFAULT_PARAMETERS),
            model_parameters=ModelParameters().model_dump(),
            display_id="测试数据_20261210-150000_abcd",
            dataset_summary=dict(
                name="测试数据", records=2, nodes=4, has_coordinates=False
            ),
            metadata_summary=None,
        )
        st.session_state["_ui_messages"] = [
            dict(role="user", content="我的问题"),
            dict(
                role="assistant",
                content="这是基于已有结果的回答。",
                meta=dict(mode="configured_model"),
            ),
        ]
        st.session_state["_ui_calls"] = []
        st.session_state["_ui_request"] = None

    class Client:
        def get(self, path, **kwargs):
            st.session_state["_ui_calls"].append(["GET", path])
            if path == "/workspace":
                return copy.deepcopy(st.session_state["_ui_ws"])
            if path == "/threads/t/history":
                return dict(
                    messages=copy.deepcopy(st.session_state["_ui_messages"]), task=None
                )
            if path == "/threads/t/task":
                return {"task": None}
            if path == "/runs":
                return []
            if path == "/activity":
                return dict(current="等待你的消息", recent_requests=[])
            if path.startswith("/assistant/requests/"):
                return copy.deepcopy(st.session_state["_ui_request"])
            return None

        def post(self, path, data=None, **kwargs):
            st.session_state["_ui_calls"].append(["POST", path])
            if path == "/assistant/messages":
                st.session_state["_ui_request"] = {
                    "id": "request-1",
                    "thread_id": "t",
                    "status": "running",
                }
                return copy.deepcopy(st.session_state["_ui_request"])
            if path.endswith("/retry"):
                st.session_state["_ui_request"]["status"] = "running"
                return copy.deepcopy(st.session_state["_ui_request"])

        def request(self, method, path, data=None, **kwargs):
            st.session_state["_ui_calls"].append([method, path])
            ws = st.session_state["_ui_ws"]
            assert data["expected_revision"] == ws["revision"]
            ws.update({k: v for k, v in data.items() if k != "expected_revision"})
            ws["revision"] += 1
            return copy.deepcopy(ws)

    return Client()


class ChatUITests(unittest.TestCase):
    def app(self):
        source = """import streamlit as st
from tests.test_chat_ui_v102 import fixture_client
from ui.workbench import render
from ui.theme import apply
apply()
st.session_state["_root_runs"]=st.session_state.get("_root_runs",0)+1
render(fixture_client(),"p",True)
"""
        app = AppTest.from_string(source).run(timeout=30)
        self.assertFalse(app.exception, [e.message for e in app.exception])
        return app

    def poll(self, app):
        # Simulate Streamlit's periodic fragment event without a browser binary.
        fid = app._fragment_storage.resolve_target("agent_dialogue_p")[0]
        app._run(fragment_id=fid, timeout=30)
        self.assertFalse(app.exception, [e.message for e in app.exception])

    def test_messages_have_explicit_roles_and_model_source_inside_a_chat_frame(self):
        app = self.app()
        values = [m.value for m in app.markdown]
        self.assertTrue(
            any("sfc-role-user" in m and "<span>你</span>" in m for m in values)
        )
        self.assertTrue(
            any("sfc-role-assistant" in m and "AI 回答" in m for m in values)
        )
        self.assertTrue(any("与 Agent 对话" in m and "<h3>" in m for m in values))
        self.assertEqual(len(app.chat_message), 2)

    def test_submitted_question_stays_visible_during_wait_and_is_not_duplicated_after_completion(
        self,
    ):
        app = self.app()
        setup_reads = app.session_state["_ui_calls"].count(["GET", "/threads/t/task"])
        app.chat_input[0].set_value("请继续解释结果").run(timeout=30)
        self.assertFalse(app.exception, [e.message for e in app.exception])
        self.assertEqual(app.session_state["_root_runs"], 1)
        self.assertEqual(
            app.session_state["_ui_calls"].count(["GET", "/threads/t/task"]),
            setup_reads,
        )
        self.assertTrue(app.chat_input[0].disabled)
        self.assertEqual(sum(m.value == "请继续解释结果" for m in app.markdown), 1)
        self.poll(app)
        self.assertEqual(
            app.session_state["_ui_calls"].count(["POST", "/assistant/messages"]), 1
        )
        app.session_state["_ui_messages"].extend(
            [
                dict(role="user", content="请继续解释结果"),
                dict(
                    role="assistant",
                    content="已经解释完成。",
                    meta=dict(mode="offline_extractive"),
                ),
            ]
        )
        app.session_state["_ui_request"]["status"] = "completed"
        self.poll(app)
        self.assertFalse(app.chat_input[0].disabled)
        self.assertEqual(sum(m.value == "请继续解释结果" for m in app.markdown), 1)
        self.assertTrue(any("已经解释完成" in m.value for m in app.markdown))
        self.assertNotIn("chat_pending_p", app.session_state)

    def test_more_history_and_polling_preserve_the_selected_window(self):
        app = self.app()
        app.session_state["_ui_messages"] = [
            dict(
                role="user" if i % 2 == 0 else "assistant", content="历史消息" + str(i)
            )
            for i in range(30)
        ]
        self.poll(app)
        self.assertEqual(len(app.chat_message), 14)
        next(b for b in app.button if b.label == "查看更早消息").click().run(timeout=30)
        self.assertEqual(len(app.chat_message), 28)
        self.poll(app)
        self.assertEqual(len(app.chat_message), 28)
        self.assertEqual(app.session_state["_root_runs"], 1)

    def test_model_selection_updates_both_regions_without_rerunning_the_page(self):
        app = self.app()
        selector = next(m for m in app.multiselect if m.label == "计算模型")
        selector.set_value(["statistical", "multilayer"]).run(timeout=30)
        self.assertFalse(app.exception, [e.message for e in app.exception])
        self.assertEqual(app.session_state["_root_runs"], 1)
        self.assertEqual(
            app.session_state["_ui_ws"]["models"], ["statistical", "multilayer"]
        )
        self.assertEqual(len(app.chat_message), 2)


if __name__ == "__main__":
    unittest.main()
