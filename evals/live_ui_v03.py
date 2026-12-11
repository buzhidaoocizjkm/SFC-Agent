"""v0.3: synthetic HTTP/UI and an explicitly labeled local model protocol simulator."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import httpx
from storage.database import Database
from tests.test_project import dataset_fixture, parameters
from evals.mock_provider import simulator


def main():
    project = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as temp:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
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
                cwd=project,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(80):
                    try:
                        if (
                            httpx.get(
                                url + "/health", timeout=1, trust_env=False
                            ).status_code
                            == 200
                        ):
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("API did not start")
                user = Database(temp).issue_user("synthetic_live_v02")
                h = {"Authorization": "Bearer " + user["token"]}
                with httpx.Client(
                    base_url=url, headers=h, trust_env=False, timeout=30
                ) as client:

                    def post(path, data=None, headers=None):
                        r = client.post(path, json=data, headers=headers)
                        r.raise_for_status()
                        return r.json()

                    pid = post("/projects", {"name": "界面联通验收"})["id"]
                    base = "/projects/" + pid
                    d = post(base + "/datasets", dataset_fixture())
                    post(base + "/datasets/" + d["id"] + "/inspect")
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "workers.runner",
                            "--once",
                            "--data-dir",
                            temp,
                        ],
                        cwd=project,
                        check=True,
                        capture_output=True,
                    )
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
                    r = post(
                        base + "/runs",
                        {"plan_id": p["id"], "expected_plan_hash": p["plan_hash"]},
                        headers={"Idempotency-Key": "v02_live"},
                    )
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "workers.runner",
                            "--once",
                            "--data-dir",
                            temp,
                        ],
                        cwd=project,
                        check=True,
                        capture_output=True,
                    )
                    overview = client.get(
                        base + "/runs/" + r["id"] + "/overview"
                    ).json()
                    assert overview["global_rows"][0]["SFC"] == -0.25
                    os.environ["SFC_API_URL"] = url
                    from streamlit.testing.v1 import AppTest

                    app = AppTest.from_file(str(project / "app.py")).run(timeout=30)
                    app.sidebar.text_input[1].set_value(user["token"]).run(timeout=30)
                    assert not app.exception, [x.message for x in app.exception]
                    assert len(app.tabs) == 6
                    assert len(app.get("json")) == 0
                    app.chat_input[0].set_value("这次结果和参数是什么？").run(
                        timeout=30
                    )
                    assert not app.exception, [x.message for x in app.exception]
                    first = len(app.get("chat_message"))
                    assert first == 2, first
                    app.chat_input[0].set_value("刚才我问了什么？").run(timeout=30)
                    assert not app.exception, [x.message for x in app.exception]
                    assert len(app.get("chat_message")) == 4
                    # Full page rerun restores server-side transcript, not only one visible turn.
                    app.run(timeout=30)
                    assert len(app.get("chat_message")) == 4

                    def field(label):
                        return next(x for x in app.text_input if x.label == label)

                    with simulator() as (provider, provider_url):
                        field("Base URL").set_value(provider_url)
                        field("模型名称").set_value("local-protocol-simulator")
                        field("API Key（已保存时留空沿用）").set_value(
                            "synthetic-local-key"
                        )
                        next(
                            b for b in app.button if b.label == "保存模型连接"
                        ).click().run(timeout=30)
                        assert not app.exception, [x.message for x in app.exception]
                        next(
                            b for b in app.button if b.label == "测试实际模型连接"
                        ).click().run(timeout=30)
                        assert not app.exception, [x.message for x in app.exception]
                        app.chat_input[0].set_value(
                            "请调用结果工具，说明这次结果。"
                        ).run(timeout=30)
                        assert not app.exception, [x.message for x in app.exception]
                        assert len(app.get("chat_message")) == 6
                        assert len(provider.calls) == 3, len(provider.calls)
                        status = client.get(base + "/model/status").json()
                        assert status["last_test"]["ok"]
                        threads = client.get(base + "/threads").json()
                        history = client.get(
                            base + "/threads/" + threads[0]["id"] + "/history"
                        ).json()
                        assert history["mode"] == "configured_model"
                        assert "-0.25" in history["messages"][-1]["content"]
                    subject_csv = client.get(
                        base + "/runs/" + r["id"] + "/files/subject_sfc.csv"
                    )
                    assert (
                        subject_csv.status_code == 200
                        and "whole_brain_sfc" in subject_csv.text
                    )
                    report = {
                        "scope": "synthetic_HTTP_separate_workers_Streamlit_AppTest",
                        "tabs": 6,
                        "ui_exceptions": 0,
                        "json_widgets": 0,
                        "chat_messages_after_two_offline_turns_and_one_simulated_model_turn": 6,
                        "model_configuration_saved_from_UI": True,
                        "real_SDK_and_LangChain_tool_loop": True,
                        "provider_scope": "local_HTTP_protocol_simulator_not_real_Qwen",
                        "local_simulator_model_calls": 3,
                        "subject_sfc_csv": True,
                        "history_after_rerun": True,
                        "selected_task_context": True,
                        "global_reference": -0.25,
                        "external_llm_calls": 0,
                        "not_verified": [
                            "native_Windows",
                            "browser_OS_folder_picker",
                            "full_228_subject_upload",
                            "external_LLM",
                            "Docker",
                        ],
                    }
                    (project / "evals/v0_3_live_smoke.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    print(json.dumps(report, ensure_ascii=False, indent=2))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()
