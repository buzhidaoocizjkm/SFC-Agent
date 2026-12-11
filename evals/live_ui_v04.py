"""Full v0.4 UI conversation over real local HTTP with separate Worker processes.

Model fixture is a LOCAL PROTOCOL SIMULATOR, not Qwen. No cloud calls or charges.
"""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx

from evals.mock_provider import simulator
from storage.database import Database
from tests.test_project import dataset_fixture


def main():
    project = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = "http://127.0.0.1:" + str(port)
        env = dict(os.environ, SFC_DATA_DIR=temp, STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")
        with (Path(temp) / "api.log").open("w", encoding="utf-8") as log:
            server = subprocess.Popen([
                sys.executable, "-m", "uvicorn", "api.main:create_app", "--factory", "--host", "127.0.0.1", "--port", str(port),
            ], cwd=project, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    try:
                        if httpx.get(url + "/health", trust_env=False, timeout=1).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("API failed to start")
                user = Database(temp).issue_user("v04_live_test")
                with httpx.Client(base_url=url, headers={"Authorization": "Bearer " + user["token"]}, trust_env=False, timeout=40) as client:
                    def post(path, data=None):
                        r = client.post(path, json=data)
                        r.raise_for_status()
                        return r.json()

                    def worker():
                        subprocess.run([sys.executable, "-m", "workers.runner", "--once", "--data-dir", temp], cwd=project, check=True, capture_output=True)

                    pid = post("/projects", {"name": "对话全流程验收"})["id"]
                    base = "/projects/" + pid
                    post(base + "/datasets", dataset_fixture())
                    os.environ["SFC_API_URL"] = url
                    from streamlit.testing.v1 import AppTest
                    app = AppTest.from_file(str(project / "app.py")).run(timeout=30)
                    app.sidebar.text_input[1].set_value(user["token"]).run(timeout=30)

                    def clean():
                        assert not app.exception, [x.message for x in app.exception]
                        assert len(app.get("json")) == 0

                    def click(label):
                        next(b for b in app.button if b.label == label).click().run(timeout=40)
                        clean()

                    def field(label):
                        return next(f for f in app.text_input if f.label == label)

                    clean()
                    with simulator() as (provider, provider_url):
                        field("Base URL").set_value(provider_url)
                        field("模型名称").set_value("local-protocol-simulator")
                        field("API Key（已保存时留空沿用）").set_value("synthetic-private-key")
                        click("保存模型连接")
                        app.chat_input[0].set_value("帮我按默认规则做统计耦合分析").run(timeout=40)
                        clean()
                        tid = client.get(base + "/threads").json()[0]["id"]
                        task = client.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert task["stage"] == "inspecting", task
                        assert len(provider.calls) == 1
                        worker()
                        click("刷新并继续当前任务")
                        task = client.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert task["stage"] == "awaiting_approval"
                        assert len(provider.calls) == 1, "Deterministic continuation must not call the model"
                        app.chat_input[0].set_value("把SC阈值改为0.5").run(timeout=40)
                        clean()
                        revised = client.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert revised["plan_hash"] != task["plan_hash"]
                        assert len(provider.calls) == 2
                        click("确认此方案并提交")
                        submitted = client.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert submitted["stage"] == "queued"
                        rid = submitted["run_id"]
                        assert len(provider.calls) == 2
                        worker()
                        click("刷新并继续当前任务")
                        done = client.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert done["stage"] == "completed"
                        assert len(app.get("download_button")) >= 3
                        assert len(provider.calls) == 2
                        app.chat_input[0].set_value("这次结果是多少？").run(timeout=40)
                        clean()
                        assert len(provider.calls) == 5, len(provider.calls)
                        history = client.get(base + "/threads/" + tid + "/history").json()
                        assert history["run_id"] == rid
                        assert "-0.25" in history["messages"][-1]["content"]
                        before = len(history["messages"])
                        app.run(timeout=40)
                        clean()
                        assert len(app.get("chat_message")) == before
                        assert client.get(base + "/runs/" + rid + "/files/subject_sfc.csv").status_code == 200
                        report = {
                            "scope": "real_local_HTTP_Streamlit_AppTest_separate_Workers_local_model_protocol_simulator",
                            "api_version": "0.4.0", "tabs": len(app.tabs), "ui_exceptions": 0,
                            "json_widgets": 0, "conversation_inspect_preview_plan_confirm_submit_status_results": True,
                            "parameter_change_creates_new_confirmation": True,
                            "confirmation_and_refresh_model_calls": 0, "local_simulator_model_calls": len(provider.calls),
                            "SDK_planner_tool_call_and_result_tool_cycle": True,
                            "automatic_run_binding": True, "history_restored_after_rerun": True,
                            "global_reference": -0.25, "result_download_buttons": 3,
                            "external_llm_calls": 0, "provider_scope": "local_simulator_NOT_real_Qwen",
                            "not_verified": ["native_Windows", "browser_OS_folder_picker", "full_228_subject_cohort", "real_cloud_model", "production_load"],
                        }
                    (project / "evals" / "v0_4_live_smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                    print(json.dumps(report, ensure_ascii=False, indent=2))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)


if __name__ == "__main__":
    main()
