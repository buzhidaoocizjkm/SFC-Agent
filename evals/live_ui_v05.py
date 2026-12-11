"""Four-page UI + actual local HTTP/SDK/Workers. Simulator is not a real LLM."""

import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

import httpx
from storage.database import Database
from tests.test_project import dataset_fixture, parameters
from evals.mock_provider import simulator


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = "http://127.0.0.1:" + str(port)
        env = dict(
            os.environ, SFC_DATA_DIR=temp, STREAMLIT_BROWSER_GATHER_USAGE_STATS="false"
        )
        with (Path(temp) / "api.log").open("w", encoding="utf-8") as log:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "api.main:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=root,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(100):
                    try:
                        if (
                            httpx.get(
                                url + "/health", trust_env=False, timeout=1
                            ).status_code
                            == 200
                        ):
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("API start failed")
                user = Database(temp).issue_user("v05_local_acceptance")
                with httpx.Client(
                    base_url=url,
                    headers={"Authorization": "Bearer " + user["token"]},
                    trust_env=False,
                    timeout=40,
                ) as c:

                    def post(path, data=None):
                        r = c.post(path, json=data)
                        r.raise_for_status()
                        return r.json()

                    def worker():
                        subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "workers.runner",
                                "--once",
                                "--data-dir",
                                temp,
                            ],
                            cwd=root,
                            check=True,
                            capture_output=True,
                        )

                    pid = post("/projects", {"name": "v05网页验收"})["id"]
                    base = "/projects/" + pid
                    d = post(base + "/datasets", dataset_fixture())
                    post(base + "/datasets/" + d["id"] + "/inspect")
                    worker()
                    p = post(
                        base + "/plans",
                        {
                            "dataset_id": d["id"],
                            "expected_dataset_hash": d["dataset_hash"],
                            "models": ["statistical"],
                            "parameters": parameters(),
                        },
                    )
                    post(
                        base + "/plans/" + p["id"] + "/confirm",
                        {"expected_plan_hash": p["plan_hash"]},
                    )
                    r = c.post(
                        base + "/runs",
                        headers={"Idempotency-Key": "initial-fixture"},
                        json={"plan_id": p["id"], "expected_plan_hash": p["plan_hash"]},
                    )
                    r.raise_for_status()
                    rid = r.json()["id"]
                    worker()
                    os.environ["SFC_API_URL"] = url
                    from streamlit.testing.v1 import AppTest

                    app = AppTest.from_file(str(root / "app.py")).run(timeout=40)
                    app.sidebar.text_input[1].set_value(user["token"]).run(timeout=40)

                    def clean():
                        assert not app.exception, [x.message for x in app.exception]
                        assert len(app.get("json")) == 0

                    def click(label):
                        next(x for x in app.button if x.label == label).click().run(
                            timeout=40
                        )
                        clean()

                    def page(name):
                        next(x for x in app.radio if x.label == "页面").set_value(
                            name
                        ).run(timeout=40)
                        clean()

                    clean()
                    nav = next(x for x in app.radio if x.label == "页面")
                    assert nav.value == "对话" and len(nav.options) == 4
                    app.chat_input[0].set_value(
                        "对于我们现在的结果进行一个简要的分析"
                    ).run(timeout=40)
                    clean()
                    assert "-0.250000" in " ".join(x.value for x in app.markdown)
                    with simulator() as (provider, provider_url):
                        page("设置")

                        def field(label):
                            return next(x for x in app.text_input if x.label == label)

                        field("Base URL").set_value(provider_url)
                        field("模型名称").set_value("local-protocol-simulator")
                        field("API Key（留空保留原密钥）").set_value(
                            "local-private-test-key"
                        )
                        click("保存连接")
                        click("测试回复与工具")
                        assert len(provider.calls) == 3, len(provider.calls)
                        status = c.get(base + "/model/status").json()
                        assert status["last_test"]["tool_calling_ok"]
                        page("对话")
                        app.chat_input[0].set_value("请简要分析结果").run(timeout=40)
                        clean()
                        assert len(provider.calls) == 4, len(provider.calls)
                        histid = c.get(base + "/threads").json()[0]["id"]
                        history = c.get(base + "/threads/" + histid + "/history").json()
                        assert history["mode"] == "configured_model"
                        assert "-0.25" in history["messages"][-1]["content"]
                        assert not provider.calls[-1].get(
                            "tools"
                        ), "Read interpretation should need one plain model call"
                        click("新对话")
                        app.chat_input[0].set_value("帮我生成统计分析方案").run(
                            timeout=40
                        )
                        clean()
                        tid = c.get(base + "/threads").json()[0]["id"]
                        task = c.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert task["stage"] == "awaiting_approval", task
                        assert len(provider.calls) == 5
                        app.chat_input[0].set_value("把SC阈值改为0.5").run(timeout=40)
                        clean()
                        assert len(provider.calls) == 6
                        click("确认并计算")
                        task = c.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert task["stage"] == "queued", task
                        assert len(provider.calls) == 6
                        worker()
                        click("刷新并继续")
                        task = c.get(base + "/threads/" + tid + "/task").json()["task"]
                        assert task["stage"] == "completed"
                        assert len(provider.calls) == 6
                        click("查看结果")
                        click("准备结果下载")
                        payload = app.session_state["results_zip_" + task["run_id"]]
                        with zipfile.ZipFile(io.BytesIO(payload)) as z:
                            assert set(z.namelist()) == {
                                "subject_sfc.csv",
                                "global.csv",
                                "networks.csv",
                                "nodes.csv",
                            }
                        click("让Agent分析")
                        assert len(provider.calls) == 7
                        assert (
                            next(x for x in app.radio if x.label == "页面").value
                            == "对话"
                        )
                        page("数据")
                        page("设置")
                        report = {
                            "scope": "local_HTTP_Streamlit_AppTest_separate_Workers_protocol_simulator_NOT_real_Qwen",
                            "version": "0.5.0",
                            "pages": 4,
                            "default_page": "chat",
                            "ui_exceptions": 0,
                            "json_widgets": 0,
                            "existing_result_analysis": True,
                            "result_model_calls_per_turn": 1,
                            "connection_probe_calls": 3,
                            "tool_probe_full_loop": True,
                            "plan_edit_confirm_worker_resume": True,
                            "approval_refresh_model_calls": 0,
                            "result_zip_files": 4,
                            "all_pages_rendered": True,
                            "provider_calls": len(provider.calls),
                            "external_llm_calls": 0,
                            "not_verified": [
                                "real_Qwen_credentials",
                                "native_Windows_folder_picker",
                                "full_228_subject_cohort",
                                "production_load",
                            ],
                        }
                    (root / "evals/v0_5_live_smoke.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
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
