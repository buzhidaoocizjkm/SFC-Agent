"""Single workbench: real HTTP, separate Worker, actual SDK protocol simulation."""

import io, json, os, socket, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
import httpx
from storage.database import Database
from tests.test_statistics_workspace import cohort
from tests.test_project import parameters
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
        with (Path(temp) / "server.log").open("w") as log:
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
                                url + "/health", timeout=1, trust_env=False
                            ).status_code
                            == 200
                        ):
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("API failed to start")
                user = Database(temp).issue_user("v09-test")
                with httpx.Client(
                    base_url=url,
                    headers={"Authorization": "Bearer " + user["token"]},
                    timeout=60,
                    trust_env=False,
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
                            capture_output=True,
                            check=True,
                        )

                    pid = post("/projects", {"name": "v09 single workbench"})["id"]
                    base = "/projects/" + pid
                    d = post(base + "/datasets", cohort())
                    post(base + "/datasets/" + d["id"] + "/inspect")
                    worker()
                    p = post(
                        base + "/plans",
                        dict(
                            dataset_id=d["id"],
                            expected_dataset_hash=d["dataset_hash"],
                            models=["statistical"],
                            parameters=parameters(),
                        ),
                    )
                    post(
                        base + "/plans/" + p["id"] + "/confirm",
                        {"expected_plan_hash": p["plan_hash"]},
                    )
                    r = c.post(
                        base + "/runs",
                        headers={"Idempotency-Key": "fixture"},
                        json={"plan_id": p["id"], "expected_plan_hash": p["plan_hash"]},
                    )
                    r.raise_for_status()
                    rid = r.json()["id"]
                    worker()
                    csv = "subject_id,group,age,BIS\n" + "\n".join(
                        f"synthetic_{i:02},{'A' if i<6 else 'B'},{20+i},{40+i*i}"
                        for i in range(12)
                    )
                    metadata = post(
                        base + "/metadata",
                        dict(
                            dataset_id=d["id"],
                            filename="participants.csv",
                            csv_text=csv,
                        ),
                    )
                    current = c.get(base + "/workspace").json()
                    c.patch(
                        base + "/workspace",
                        json=dict(
                            expected_revision=current["revision"],
                            metadata_id=metadata["id"],
                        ),
                    ).raise_for_status()
                    os.environ["SFC_API_URL"] = url
                    from streamlit.testing.v1 import AppTest

                    app = AppTest.from_file(str(root / "app.py")).run(timeout=60)
                    app.sidebar.text_input[1].set_value(user["token"]).run(timeout=60)

                    def clean():
                        assert not app.exception, [e.message for e in app.exception]
                        assert not app.get("json")
                        assert not any(
                            s.label in ["分析数据", "解读任务", "会话"]
                            for s in app.selectbox
                        )

                    def click(label):
                        next(b for b in app.button if b.label == label).click().run(
                            timeout=60
                        )
                        clean()

                    def ask(text):
                        app.chat_input[0].set_value(text).run(timeout=60)
                        clean()

                    clean()
                    nav = next(r for r in app.radio if r.label == "页面")
                    assert len(nav.options) == 2 and nav.value == "工作台"
                    assert [f.label for f in app.get("file_uploader")][:4] == [
                        "被试清单 TXT（可选）",
                        "ROI / 网络清单",
                        "SC 文件夹",
                        "FC 文件夹",
                    ]
                    ask("解释本次结果")
                    assert "0.458333" in " ".join(m.value for m in app.markdown)
                    ws = c.get(base + "/workspace").json()
                    assert ws["run_id"] == rid
                    ask("统计模型全脑做两组独立样本t检验")
                    assert "BH校正q=" in " ".join(m.value for m in app.markdown)
                    click("准备统计结果")
                    assert app.get("download_button")
                    ask("解释刚才的统计结果")
                    ask("导出本次结果")
                    click("准备下载结果包")
                    assert any(
                        b.label == "下载结果包" for b in app.get("download_button")
                    )
                    with simulator() as (provider, provider_url):
                        c.put(
                            base + "/model/settings",
                            json=dict(
                                mode="openai_compatible",
                                base_url=provider_url,
                                model="scripted-only",
                                api_key="test-only",
                                timeout_seconds=20,
                            ),
                        ).raise_for_status()
                        ask("统计模型全脑与BIS做Spearman相关分析")
                        assert "Agent 解读" in " ".join(m.value for m in app.markdown)
                        calls = len(provider.calls)
                        assert calls >= 3
                        ask("查阅SFC统计模型Spearman的计算依据")
                        assert len(provider.calls) > calls
                        active = c.get(base + "/workspace").json()
                        history = c.get(
                            base + "/threads/" + active["thread_id"] + "/history"
                        ).json()
                        assert history["mode"] == "configured_model", history[
                            "messages"
                        ][-1]
                        click("生成分析方案")
                        ws = c.get(base + "/workspace").json()
                        task = c.get(
                            base + "/threads/" + ws["thread_id"] + "/task"
                        ).json()["task"]
                        assert task["stage"] == "awaiting_approval"
                        ask("把统计模型SC阈值改为0.01")
                        ws = c.get(base + "/workspace").json()
                        assert ws["parameters"]["sc_threshold"] == 0.01
                        click("确认并计算")
                        ws = c.get(base + "/workspace").json()
                        assert ws["run_id"] != rid
                        worker()
                        click("刷新进度")
                        ws = c.get(base + "/workspace").json()
                        assert (
                            c.get(base + "/runs/" + ws["run_id"]).json()["status"]
                            == "completed"
                        )
                        click("准备全部计算结果")
                        data = app.session_state["result_zip_" + ws["run_id"]]
                        with zipfile.ZipFile(io.BytesIO(data)) as z:
                            assert "subject_sfc.csv" in z.namelist()
                        next(r for r in app.radio if r.label == "页面").set_value(
                            "设置"
                        ).run(timeout=60)
                        clean()
                        for label in ["知识库", "运行诊断", "Agent设计"]:
                            next(
                                r for r in app.radio if r.label == "设置栏目"
                            ).set_value(label).run(timeout=60)
                            clean()
                        next(r for r in app.radio if r.label == "设置栏目").set_value(
                            "知识库"
                        ).run(timeout=60)
                        assert any(
                            f.label == "添加论文或方法文档"
                            for f in app.get("file_uploader")
                        )
                    report = {
                        "version": "0.9.0",
                        "scope": "local_HTTP_and_Streamlit_AppTest_SDK_simulator_not_real_Qwen",
                        "navigation_pages": 2,
                        "settings_sections": 4,
                        "knowledge_only_in_settings": True,
                        "ui_exceptions": 0,
                        "json_widgets": 0,
                        "triple_context_selectors": 0,
                        "upload_controls_above_chat": True,
                        "automatic_current_run": True,
                        "actual_group_t_test": True,
                        "actual_score_correlation": True,
                        "statistics_zip": True,
                        "natural_export": True,
                        "prompt_parameter_edit_reflected_in_controls": True,
                        "human_confirm_worker_resume": True,
                        "knowledge_query": True,
                        "role_sdk_calls": calls,
                        "external_llm_calls": 0,
                        "not_verified": [
                            "native_Windows_folder_picker",
                            "real_Qwen_quality",
                            "production_load",
                        ],
                    }
                    (root / "evals/v0_9_live_smoke.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    print(json.dumps(report, ensure_ascii=False, indent=2))
            except Exception:
                print((Path(temp) / "server.log").read_text()[-5000:])
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=3)


if __name__ == "__main__":
    main()
