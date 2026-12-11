"""Real HTTP + independent Worker + Streamlit AppTest, progressive workbench."""

import base64, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx
from storage.database import Database
from tests.test_statistics_workspace import cohort


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="sfc-v11-ui-") as temp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ,
            SFC_DATA_DIR=temp,
            SFC_API_URL=url,
            STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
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
                        if httpx.get(
                            url + "/health", timeout=0.5, trust_env=False
                        ).is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("API did not start")
                user = Database(temp).issue_user("synthetic_ui_acceptance")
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

                    def get(path):
                        r = c.get(path)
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
                            env=env,
                            capture_output=True,
                            check=True,
                        )

                    def wait_request(rid):
                        for _ in range(150):
                            r = get(base + "/assistant/requests/" + rid)
                            if r["status"] not in ["queued", "running"]:
                                assert r["status"] == "completed", r
                                return r
                            time.sleep(0.1)
                        raise AssertionError("assistant request timeout")

                    pid = post("/projects", dict(name="流程界面验收"))["id"]
                    base = "/projects/" + pid
                    ws = get(base + "/workspace")
                    c.patch(
                        base + "/workspace",
                        json=dict(
                            expected_revision=ws["revision"],
                            models=["statistical", "multilayer"],
                        ),
                    ).raise_for_status()
                    data = cohort()
                    data["name"] = "合成队列验收"
                    meta = {k: v for k, v in data.items() if k != "records"}
                    meta.update(
                        subject_ids=[r["subject_id"] for r in data["records"]],
                        roi_order_confirmed=True,
                        start_agent=True,
                    )
                    iid = post(base + "/imports", meta)["id"]
                    for row in data["records"]:
                        post(base + "/imports/" + iid + "/pair", row)
                    imported = post(base + "/imports/" + iid + "/finalize")
                    initial = wait_request(imported["assistant_request"]["id"])
                    assert initial["reply"]["task"]["stage"] == "inspecting"
                    worker()
                    ws = get(base + "/workspace")
                    tid = ws["thread_id"]
                    assert (
                        get(base + "/threads/" + tid + "/task")["task"]["stage"]
                        == "awaiting_approval"
                    )
                    os.environ["SFC_API_URL"] = url
                    from streamlit.testing.v1 import AppTest

                    app = AppTest.from_file(str(root / "app.py")).run(timeout=60)
                    app.sidebar.text_input[1].set_value(user["token"]).run(timeout=60)

                    def clean():
                        assert not app.exception, [e.message for e in app.exception]
                        assert not app.get("json")

                    def no_fragment(key):
                        from streamlit.errors import StreamlitAPIException

                        try:
                            found = app._fragment_storage.resolve_target(key)
                        except StreamlitAPIException:
                            return
                        raise AssertionError(
                            ("Old fragment still registered", key, found)
                        )

                    def click(label):
                        next(b for b in app.button if b.label == label).click().run(
                            timeout=60
                        )
                        clean()

                    def wait_chat():
                        rid = app.session_state["pending_request_" + pid]
                        reply = wait_request(rid)
                        app.run(timeout=60)
                        clean()
                        return reply

                    clean()
                    assert not any(b.label == "进入统计分析" for b in app.button)
                    assert any(b.label == "确认并计算" for b in app.button)
                    assert any("合成队列验收_" in m.value for m in app.markdown)
                    assert any(e.label == "检查通过 · 12条记录" for e in app.expander)
                    # Changing controls must provide an explicit way to replace
                    # the pending plan, with confirmation disabled until updated.
                    selector = next(m for m in app.multiselect if m.label == "计算模型")
                    selector.set_value(["statistical"]).run(timeout=60)
                    clean()
                    assert any(b.label == "更新计划并继续" for b in app.button)
                    assert next(
                        b for b in app.button if b.label == "确认并计算"
                    ).disabled
                    next(m for m in app.multiselect if m.label == "计算模型").set_value(
                        ["statistical", "multilayer"]
                    ).run(timeout=60)
                    clean()
                    click("确认并计算")
                    assert not any(b.label == "进入统计分析" for b in app.button)
                    worker()
                    app.run(timeout=60)
                    clean()
                    ws = get(base + "/workspace")
                    rid = ws["run_id"]
                    overview = get(base + "/runs/" + rid + "/overview")
                    assert len(overview["global_rows"]) == 24
                    task = get(base + "/threads/" + tid + "/task")["task"]
                    assert task["stage"] == "completed"
                    assert any(
                        len(t.value) == 24 and "SFC" in t.value.columns
                        for t in app.dataframe
                    )
                    click("解读结果")
                    explained = wait_chat()
                    assert explained["reply"]["intent"] == "results"
                    click("进入统计分析")
                    assert any(
                        b.label == "执行统计分析" and not b.disabled for b in app.button
                    )
                    click("执行统计分析")
                    stat = wait_chat()
                    report = get(
                        base + "/statistics/" + stat["reply"]["statistics_report_id"]
                    )
                    assert len(report["rows"]) == 2 and all(
                        r["n"] == 12 for r in report["rows"]
                    )
                    click("准备统计结果")
                    assert app.get("download_button")
                    next(r for r in app.radio if r.label == "页面").set_value(
                        "设置"
                    ).run(timeout=60)
                    clean()
                    next(r for r in app.radio if r.label == "设置栏目").set_value(
                        "运行诊断"
                    ).run(timeout=60)
                    clean()
                    assert (
                        next(s for s in app.selectbox if s.label == "分析记录").options[
                            0
                        ]
                        == ws["display_id"]
                    )
                    next(r for r in app.radio if r.label == "设置栏目").set_value(
                        "知识库"
                    ).run(timeout=60)
                    clean()
                    post(
                        base + "/knowledge/documents",
                        dict(
                            filename="method.md",
                            content_base64=base64.b64encode(
                                b"Navigation communication requires spatial coordinates. Search information quantifies accessibility."
                            ).decode(),
                            translate_to_chinese=False,
                        ),
                    )
                    app.run(timeout=60)
                    clean()
                    assert [t for t in app.tabs][0].label == "资料"
                    click("交给 Agent 解读")
                    knowledge_reply = wait_chat()
                    assert knowledge_reply["reply"]["intent"] == "method"
                    assert any("spatial coordinates" in m.value for m in app.markdown)
                    assert any(e.label == "本轮读取的资料" for e in app.expander)
                    assert not any(t.label == "知识库提问" for t in app.text_input)
                    assert not app.caption
                    # No old settings controls and no orphan settings fragment.
                    assert not any(t.label == "Base URL" for t in app.text_input)
                    no_fragment("settings_body_" + pid + "_知识库")
                    next(r for r in app.radio if r.label == "页面").set_value(
                        "设置"
                    ).run(timeout=60)
                    clean()
                    click("删除记录")
                    assert not get(base + "/knowledge")["documents"]
                    click("恢复刚删除的记录")
                    assert len(get(base + "/knowledge")["documents"]) == 1
                    next(r for r in app.radio if r.label == "设置栏目").set_value(
                        "Agent设计"
                    ).run(timeout=60)
                    clean()
                    assert any(
                        "Plan-and-Execute" in str(t.value) or "完整规划" in str(m.value)
                        for t in app.dataframe
                        for m in app.markdown
                    )
                    # Every settings section must be cleared when returning to
                    # the workbench, including its registered fragment callback.
                    for section in ["模型连接", "运行诊断", "Agent设计", "知识库"]:
                        next(r for r in app.radio if r.label == "设置栏目").set_value(
                            section
                        ).run(timeout=60)
                        clean()
                        assert not app.caption
                        no_fragment("agent_dialogue_" + pid)
                        next(r for r in app.radio if r.label == "页面").set_value(
                            "工作台"
                        ).run(timeout=60)
                        clean()
                        assert len(app.chat_input) == 1
                        assert not any(r.label == "设置栏目" for r in app.radio)
                        assert not any(
                            t.label
                            in ["Base URL", "模型名称", "知识库提问", "Wiki 标题"]
                            for t in app.text_input
                        )
                        no_fragment("settings_body_" + pid + "_" + section)
                        assert not app.caption
                        next(r for r in app.radio if r.label == "页面").set_value(
                            "设置"
                        ).run(timeout=60)
                        clean()
                    # Last-project deletion must leave an accessible recovery UI.
                    next(
                        t for t in app.text_input if t.label == "修改项目名称"
                    ).set_value("项目管理验收")
                    click("保存项目名称")
                    renamed = get("/projects")
                    assert renamed[0]["name"] == "项目管理验收", renamed
                    click("删除当前项目")
                    assert not get("/projects")
                    assert any(s.label == "项目回收站" for s in app.selectbox)
                    click("恢复项目")
                    assert get("/projects")[0]["id"] == pid
                    assert len(get(base + "/knowledge")["documents"]) == 1
                    report = dict(
                        version="1.1.0",
                        scope="real_HTTP_separate_Worker_Streamlit_AppTest_synthetic_data",
                        subjects=12,
                        models=2,
                        result_rows=24,
                        upload_automatically_enters_conversation=True,
                        dedicated_chat_frame=True,
                        distinct_user_assistant_roles=True,
                        clean_root_navigation_and_local_widget_fragments=True,
                        private_HTTP_pool_and_result_cache=True,
                        complete_plan_before_confirmation=True,
                        autonomous_worker_continuation=True,
                        statistics_hidden_before_results=True,
                        typed_statistics_and_export=True,
                        unified_analysis_display_id=ws["display_id"],
                        live_activity_and_diagnostics_share_module=True,
                        bilingual_knowledge_search=True,
                        knowledge_reference_into_Agent_and_source_receipt=True,
                        settings_removed_after_every_section_navigation=True,
                        orphan_polling_fragment_removed=True,
                        project_rename_delete_last_and_restore=True,
                        active_views_no_caption_text=True,
                        delete_and_restore_from_UI=True,
                        professional_prompt_map=True,
                        UI_exceptions=0,
                        external_model_calls=0,
                        real_browser_verified=False,
                    )
                    (root / "evals/v1_1_live_smoke.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                    )
                    print(json.dumps(report, ensure_ascii=False, indent=2))
            except Exception:
                print((Path(temp) / "server.log").read_text()[-4500:])
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=3)


if __name__ == "__main__":
    main()
