"""Provider reasons, explicit saved config and three-stage real SDK probes."""

import json, os, unittest
from unittest.mock import patch
import httpx
from openai import BadRequestError, NotFoundError, PermissionDeniedError
from model.diagnostics import model_failure
from tests import test_project as f


def failure(status, code, message, param=None):
    response = httpx.Response(
        status,
        request=httpx.Request("POST", "https://unit.invalid/v1/chat/completions"),
    )
    kind = {400: BadRequestError, 404: NotFoundError, 403: PermissionDeniedError}[
        status
    ]
    return kind(
        message,
        response=response,
        body={"error": {"code": code, "message": message, "param": param}},
    )


class FailureTests(unittest.TestCase):
    def test_thinking_stream_reason_is_identified_without_leaking_provider_body(self):
        exc = failure(
            400,
            "InvalidParameter",
            "parameter.enable_thinking must be set to false for non-streaming calls. sk-private-test-secret",
            "enable_thinking",
        )
        r = model_failure(exc, "connection_text")
        self.assertEqual(r["code"], "MODEL_THINKING_STREAM_REQUIRED")
        self.assertEqual(r["parameter"], "enable_thinking")
        self.assertNotIn("sk-private-test-secret", json.dumps(r))

    def test_plain_400_does_not_assert_a_tool_or_thinking_failure(self):
        r = model_failure(
            failure(400, "invalid_request_error", "invalid schema"), "connection_text"
        )
        self.assertEqual(r["code"], "MODEL_REQUEST_REJECTED")
        self.assertIn("不足以断定", r["message"])

    def test_404_includes_region_and_access_without_asserting_bad_model_name(self):
        r = model_failure(
            failure(
                404, "ModelNotFound", "model does not exist or you do not have access"
            ),
            "connection_text",
        )
        self.assertEqual(r["provider_error_code"], "ModelNotFound")
        self.assertIn("权限", r["message"])
        self.assertIn("不单独证明", r["message"])

    def test_free_quota_is_not_misreported_as_a_model_permission_error(self):
        r = model_failure(
            failure(403, "AllocationQuota.FreeTierOnly", "free tier exhausted"),
            "connection_text",
        )
        self.assertEqual(r["code"], "MODEL_FREE_QUOTA_EXHAUSTED")
        self.assertNotIn("关闭", r["message"])

    def test_output_length_and_tool_policy_have_distinct_reasons(self):
        a = model_failure(
            failure(
                400, "InvalidParameter", "max_tokens is out of range", "max_tokens"
            ),
            "connection_text",
        )
        b = model_failure(
            failure(
                400, "InvalidParameter", "tool_choice is not supported", "tool_choice"
            ),
            "connection_tools",
        )
        self.assertEqual(a["code"], "MODEL_OUTPUT_LIMIT")
        self.assertEqual(b["code"], "MODEL_TOOL_CHOICE_REJECTED")

    def test_tool_contract_failure_is_not_an_endpoint_failure(self):
        r = model_failure(ValueError("tool_probe_contract_invalid"), "connection_tools")
        self.assertEqual(r["code"], "MODEL_TOOL_NOT_RETURNED")
        self.assertIsNone(r["http_status"])


class ConnectionTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get

    def save(self, **values):
        data = dict(
            mode="openai_compatible",
            base_url="https://unit.invalid/v1",
            model="qwen3.7-max",
            api_key="unit-only-private-key",
            enable=True,
        )
        data.update(values)
        return self.client.put(
            self.base + "/model/settings", headers=self.headers, json=data
        )

    def response(self, text=None, tool=False):
        msg = {"role": "assistant", "content": text}
        if tool:
            msg["tool_calls"] = [
                {
                    "id": "probe",
                    "type": "function",
                    "function": {
                        "name": "probe_echo",
                        "arguments": '{"value":"sfc-probe"}',
                    },
                }
            ]
        return httpx.Response(
            200,
            json={
                "id": "scripted",
                "object": "chat.completion",
                "created": 1,
                "model": "unit-only",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls" if tool else "stop",
                        "message": msg,
                    }
                ],
            },
        )

    def test_snapshot_and_three_stages_are_preserved_for_success(self):
        self.save(compatibility_profile="dashscope_non_thinking")
        calls = []

        def handle(request):
            b = json.loads(request.content)
            calls.append(b)
            return self.response(
                "连接成功" if not b.get("tools") else "sfc-probe",
                tool=bool(
                    b.get("tools")
                    and not any(m["role"] == "tool" for m in b["messages"])
                ),
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(
                transport=httpx.MockTransport(handle), trust_env=False
            ),
        ):
            r = self.post("/model/test").json()
        self.assertTrue(r["tool_calling_ok"], r)
        self.assertEqual([c["status"] for c in r["checks"]], ["passed"] * 3)
        self.assertEqual(r["tested_configuration"]["model"], "qwen3.7-max")
        self.assertEqual(r["tested_configuration"]["source"], "project")
        self.assertTrue(all(b["enable_thinking"] is False for b in calls))
        self.assertNotIn("unit-only-private-key", json.dumps(r))

    def test_failed_plain_text_does_not_run_tool_probes(self):
        self.save()
        calls = []

        def handle(request):
            calls.append(request)
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": "InvalidParameter",
                        "message": "parameter.enable_thinking only support stream call. unit-only-private-key",
                        "param": "enable_thinking",
                    }
                },
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(
                transport=httpx.MockTransport(handle), trust_env=False
            ),
        ):
            r = self.post("/model/test").json()
        self.assertEqual(len(calls), 1)
        self.assertEqual(r["failure"]["phase"], "connection_text")
        self.assertEqual(
            [c["status"] for c in r["checks"]], ["failed", "not_run", "not_run"]
        )
        self.assertNotIn(
            "unit-only-private-key", json.dumps(self.get("/model/status").json())
        )

    def test_tool_failure_preserves_text_capability(self):
        self.save()

        def handle(request):
            b = json.loads(request.content)
            return (
                self.response("连接成功")
                if not b.get("tools")
                else httpx.Response(
                    400,
                    json={
                        "error": {
                            "code": "InvalidParameter",
                            "message": "tool_choice rejected",
                            "param": "tool_choice",
                        }
                    },
                )
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(
                transport=httpx.MockTransport(handle), trust_env=False
            ),
        ):
            r = self.post("/model/test").json()
        self.assertTrue(r["text_ok"])
        self.assertFalse(r["tool_calling_ok"])
        self.assertEqual(r["tool_error"]["phase"], "connection_tools")
        self.assertEqual(
            [c["status"] for c in r["checks"]], ["passed", "failed", "not_run"]
        )

    def test_stream_profile_really_sends_stream_and_handles_tool_round_trip(self):
        self.save(compatibility_profile="dashscope_thinking_stream")
        calls = []

        def handle(request):
            b = json.loads(request.content)
            calls.append(b)
            tool = bool(
                b.get("tools") and not any(m["role"] == "tool" for m in b["messages"])
            )
            delta = {
                "role": "assistant",
                "content": "连接成功" if not b.get("tools") else "sfc-probe",
            }
            if tool:
                delta = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "probe",
                            "type": "function",
                            "function": {
                                "name": "probe_echo",
                                "arguments": '{"value":"sfc-probe"}',
                            },
                        }
                    ],
                }

            def chunk(d, finish=None):
                return {
                    "id": "scripted",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "unit-only",
                    "choices": [{"index": 0, "delta": d, "finish_reason": finish}],
                }

            content = (
                "data: "
                + json.dumps(chunk(delta))
                + "\n\ndata: "
                + json.dumps(chunk({}, "tool_calls" if tool else "stop"))
                + "\n\ndata: [DONE]\n\n"
            )
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, content=content
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(
                transport=httpx.MockTransport(handle), trust_env=False
            ),
        ):
            r = self.post("/model/test").json()
        self.assertTrue(r["tool_calling_ok"], r)
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(b["stream"] and b["enable_thinking"] for b in calls))
        self.assertTrue(
            all(b.get("tool_choice") == "auto" for b in calls if b.get("tools"))
        )

    def test_factory_error_becomes_a_test_failure_instead_of_server_500(self):
        self.save()
        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=ValueError("unit-only-private-key"),
        ):
            response = self.post("/model/test")
        self.assertEqual(response.status_code, 200, response.text)
        r = response.json()
        self.assertFalse(r["ok"])
        self.assertEqual(r["failure"]["phase"], "connection_configuration")
        self.assertNotIn("unit-only-private-key", json.dumps(r))

    def test_full_endpoint_is_rejected_and_model_whitespace_is_trimmed(self):
        r = self.save(base_url="https://unit.invalid/v1/chat/completions")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["code"], "MODEL_URL_IS_ENDPOINT")
        self.assertEqual(
            self.save(model=" qwen3.7-max ").json()["model"], "qwen3.7-max"
        )


class ConnectionUITests(unittest.TestCase):
    def test_save_and_test_uses_the_edited_form_and_displays_the_failed_stage(self):
        from streamlit.testing.v1 import AppTest

        source = """import streamlit as st
from ui.settings_page import model_connection
class Client:
    def put(self,path,value):
        st.session_state.calls.append(["save",value["model"]])
        st.session_state.config=dict(value,configured=True,enabled=True,source="project",last_test=None,last_test_current=False)
        return st.session_state.config
    def post(self,path):
        st.session_state.calls.append(["test",st.session_state.config["model"]])
        value=dict(ok=False,text_ok=False,tool_calling_ok=False,message="服务要求思考模式使用流式调用。",tested_at=1,failure=dict(code="MODEL_THINKING_STREAM_REQUIRED",message="服务要求思考模式使用流式调用。",phase="connection_text",http_status=400,provider_error_code="InvalidParameter",parameter="enable_thinking"),checks=[dict(phase="connection_text",status="failed"),dict(phase="connection_tools",status="not_run"),dict(phase="connection_finalize",status="not_run")])
        st.session_state.config.update(last_test=value,last_test_current=True)
        return value
if "calls" not in st.session_state:
    st.session_state.calls=[]
    st.session_state.config=dict(configured=True,enabled=True,source="project",model="old-model",base_url="https://unit.invalid/v1",compatibility_profile="standard",timeout_seconds=30,max_output_tokens=2048)
model_connection(Client(),"test-project","owner",st.session_state.config)
"""
        app = AppTest.from_string(source).run(timeout=30)
        self.assertFalse(app.exception)
        next(t for t in app.text_input if t.label == "模型名称").set_value(
            "qwen3.7-max"
        )
        next(b for b in app.button if b.label == "保存并测试").click().run(timeout=30)
        self.assertFalse(app.exception, [e.message for e in app.exception])
        self.assertEqual(
            app.session_state.calls, [["save", "qwen3.7-max"], ["test", "qwen3.7-max"]]
        )
        self.assertTrue(any("失败阶段：普通文本回复" in m.value for m in app.markdown))


if __name__ == "__main__":
    unittest.main()
