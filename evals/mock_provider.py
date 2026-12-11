"""LOCAL TEST ONLY: deterministic HTTP protocol simulator, never a real language model."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
import uuid


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        self.server.calls.append(body)
        if not self.path.endswith("/chat/completions"):
            self.send_error(404)
            return
        if not body.get("tools"):
            last = body["messages"][-1]["content"]
            try:
                payload = json.loads(last[last.index("{") :])
            except (ValueError, TypeError):
                payload = {}
            if isinstance(payload.get("statistics_report"), dict):
                value = payload["statistics_report"]
                r = value["rows"][0]
                text = f"统计工具返回有效n={r['n']}；结果应按实际检验及校正范围解释，相关不能当作因果。（本机协议模拟器）"
            elif isinstance(payload.get("retrieved_facts"), dict):
                value = payload["retrieved_facts"]
                records = value.get("subjects", [])
                text = "；".join(
                    r["subject_id"] + "全脑SFC=" + str(r["global"]["value"])
                    for r in records[:3]
                )
                text += (
                    "。本次全脑均值="
                    + str(value.get("global_mean"))
                    + "。只能作描述性解释，不能推断显著性或健康优劣。（本机协议模拟器）"
                )
            else:
                text = "连接成功（本机协议模拟器，不是真实大模型）。"
            message = {"role": "assistant", "content": text}
            reason = "stop"
        elif any(
            t.get("function", {}).get("name") == "probe_echo" for t in body["tools"]
        ):
            if any(m.get("role") == "tool" for m in body["messages"]):
                message = {"role": "assistant", "content": "sfc-probe"}
                reason = "stop"
            else:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": uuid.uuid4().hex,
                            "type": "function",
                            "function": {
                                "name": "probe_echo",
                                "arguments": json.dumps({"value": "sfc-probe"}),
                            },
                        }
                    ],
                }
                reason = "tool_calls"
        elif any(
            t.get("function", {}).get("name") == "AnalysisDecision"
            for t in body["tools"]
        ):
            # Protocol fixture only: deterministic commands, not semantic inference.
            from agent.task_workflow import offline_decision

            context = json.loads(body["messages"][-1]["content"])
            decision = offline_decision(
                context["current_user_request"],
                context.get("current_task"),
                context.get("statistics_context"),
                context.get("last_statistics_request"),
            )
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": uuid.uuid4().hex,
                        "type": "function",
                        "function": {
                            "name": "AnalysisDecision",
                            "arguments": decision.model_dump_json(),
                        },
                    }
                ],
            }
            reason = "tool_calls"
        elif any(
            "独立的QC Agent" in str(m.get("content", ""))
            or "独立的Reviewer Agent" in str(m.get("content", ""))
            for m in body["messages"]
            if m.get("role") == "system"
        ):
            message = {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "summary": "已按服务端事实复核；不得推断显著性，仍需人工确认。",
                        "observations": [],
                        "questions": [],
                        "recommendation": "informational",
                    },
                    ensure_ascii=False,
                ),
            }
            reason = "stop"
        elif any(
            '"evidence"' in str(m.get("content", ""))
            and '"retrieved_facts"' in str(m.get("content", ""))
            for m in body["messages"]
            if m.get("role") == "user"
        ):
            last = body["messages"][-1]["content"]
            value = json.loads(last[last.index("{") :])
            evidence = value["retrieved_facts"].get("evidence", [])
            text = (
                evidence[0]["text"][:500] + " 来源：" + evidence[0]["locator"]
                if evidence
                else "当前证据不足，请上传论文。"
            )
            message = {"role": "assistant", "content": text}
            reason = "stop"
        elif any(m.get("role") == "tool" for m in body["messages"]):
            tool = next(
                m for m in reversed(body["messages"]) if m.get("role") == "tool"
            )
            result = json.loads(tool["content"])
            v = result["records"][0]["global"]["value"]
            message = {
                "role": "assistant",
                "content": f"协议测试已调用结果工具，全脑SFC={v}。本回复来自本机模拟器。",
            }
            reason = "stop"
        else:
            facts = body["messages"][-1]["content"]
            facts = json.loads(facts[facts.index("{") :])
            rid = facts["current_task"]["run_id"]
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": uuid.uuid4().hex,
                        "type": "function",
                        "function": {
                            "name": "get_results",
                            "arguments": json.dumps({"run_id": rid}),
                        },
                    }
                ],
            }
            reason = "tool_calls"
        response = {
            "id": "chatcmpl-local-simulator",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "local-protocol-simulator",
            "choices": [{"index": 0, "message": message, "finish_reason": reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        raw = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@contextmanager
def simulator():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.calls = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, "http://127.0.0.1:" + str(server.server_address[1]) + "/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
