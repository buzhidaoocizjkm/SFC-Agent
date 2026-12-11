"""Conversation is the primary workflow. Detail panels are opt-in."""

import pandas as pd
import streamlit as st
from services.presentation import STATUS, format_time
from ui.components import run_label, remember_reply, technical_export


def show_task(client, pid, thread_id, task, writable):
    with st.container(border=True):
        st.markdown("**" + task["stage_label"] + "**")
        if task.get("error"):
            st.warning(task["error"]["message"])
        q = task.get("inspection_summary")
        if q and not q["passed"]:
            st.dataframe(pd.DataFrame(q["issues"]), hide_index=True, width="stretch")
            for x in q.get("nonfinite", []):
                st.write(
                    x["subject_id"]
                    + " / "
                    + x["matrix"]
                    + "："
                    + "、".join(f"第{i}行第{j}列" for i, j in x["locations_1based"])
                )
        if task["stage"] == "awaiting_approval":
            rows = [
                {"参数": r["设置"], "选择": r["本次选择"]}
                for r in task["parameter_rows"]
            ]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            if task.get("model_parameter_rows"):
                st.dataframe(
                    pd.DataFrame(task["model_parameter_rows"]),
                    hide_index=True,
                    width="stretch",
                )
            p = task.get("preview") or {}
            st.caption(
                f"预览：{p.get('sc_asymmetric_records',0)}条SC对称化；{p.get('negative_fc_edges_to_zero',0)}条负FC边置零；{p.get('isolated_nodes_after',0)}个孤立节点。"
            )
            previews = [
                dict({"模型": model}, **row)
                for model, rows in p.get("models", {}).items()
                if model != "statistical"
                for row in rows[:10]
            ]
            if previews:
                st.dataframe(
                    pd.DataFrame(previews).rename(
                        columns={
                            "subject_id": "被试",
                            "sc_threshold": "SC阈值",
                            "positive_sc_edges": "SC正边",
                            "sc_density": "SC密度",
                            "isolated_sc_nodes": "SC孤立节点",
                            "positive_fc_edges": "FC正边",
                        }
                    ),
                    hide_index=True,
                    width="stretch",
                )
            if st.button(
                "确认并计算",
                key="confirm_" + task["plan_hash"],
                disabled=not writable,
                type="primary",
            ):
                reply = client.post(
                    "/threads/" + thread_id + "/confirm",
                    {
                        "plan_id": task["plan_id"],
                        "expected_plan_hash": task["plan_hash"],
                    },
                )
                if reply:
                    remember_reply(reply, pid)
                    st.rerun()
        if task["stage"] in ["completed", "partial"]:
            st.caption("完成于 " + format_time(task.get("completed_at")))
            if st.button("查看结果", key="view_result_" + thread_id):
                st.session_state["result_run_" + pid] = task["run_id"]
                st.session_state["pending_page"] = "结果"
                st.rerun()
        with st.expander("任务详情"):
            st.caption("run_id：" + (task.get("run_id") or "尚未提交"))
            st.dataframe(
                pd.DataFrame(task["parameter_rows"]), hide_index=True, width="stretch"
            )
            if task.get("plan_id"):
                technical_export(client, "plan", task["plan_id"], thread_id)
        if task["stage"] in [
            "inspecting",
            "queued",
            "running",
            "outcome_unknown",
            "failed",
        ]:
            if st.button("刷新并继续", key="resume_" + thread_id):
                reply = client.post("/threads/" + thread_id + "/resume")
                if reply:
                    remember_reply(reply, pid)
                    st.rerun()

    @st.fragment(
        run_every=3 if task["stage"] in ["inspecting", "queued", "running"] else None
    )
    def follow():
        value = client.get("/threads/" + thread_id + "/task", quiet=True) or {}
        live = (value.get("task") or {}).get("live_operation") or {}
        if task["stage"] in ["inspecting", "queued", "running"]:
            st.caption("后台：" + STATUS.get(live.get("status"), "等待状态"))
            if live.get("status") in [
                "completed",
                "partial",
                "blocked",
                "failed",
                "cancelled",
            ]:
                reply = client.post("/threads/" + thread_id + "/resume", quiet=True)
                if reply:
                    remember_reply(reply, pid)
                    st.rerun()

    follow()


def render(client, pid, writable):
    threads = client.get("/threads") or []
    tids = [t["id"] for t in threads]
    key = "thread_choice_" + pid
    pending = st.session_state.pop("pending_thread_" + pid, None)
    if pending in tids:
        st.session_state[key] = pending
    preset = st.session_state.pop("pending_question_" + pid, None)
    if preset:
        st.session_state[key] = None
    if st.button("新对话"):
        st.session_state[key] = None
    if st.session_state.get(key) not in [None] + tids:
        st.session_state[key] = None
    selected = st.selectbox(
        "会话",
        [None] + tids,
        key=key,
        format_func=lambda x: "新对话" if x is None else "会话 " + x[:8],
    )
    history = client.get("/threads/" + selected + "/history") if selected else {}
    history = history or {}
    task = history.get("task")
    datasets = client.get("/datasets") or []
    runs = [r for r in (client.get("/runs") or []) if r["kind"] == "analysis"]
    byrun = {r["id"]: r for r in runs}
    bydata = {d["id"]: d for d in datasets}
    dk = "chat_data_" + pid + (selected or "new")
    rk = "chat_run_" + pid + (selected or "new")
    if dk not in st.session_state:
        st.session_state[dk] = (
            (task or {}).get("dataset_id")
            or st.session_state.get("last_dataset_" + pid)
            or (datasets[-1]["id"] if len(datasets) == 1 else None)
        )
    if rk not in st.session_state:
        completed = [r for r in runs if r["status"] in ["completed", "partial"]]
        st.session_state[rk] = history.get("run_id") or (
            (completed[0]["id"] if completed else None) if not task else None
        )
    forced = st.session_state.pop("pending_run_" + pid, None)
    sync = st.session_state.pop("sync_run_" + pid, None)
    if sync and sync["thread_id"] == selected:
        st.session_state[rk] = sync["run_id"]
    if forced in byrun:
        st.session_state[rk] = forced
    if st.session_state.get(dk) not in [None] + list(bydata):
        st.session_state[dk] = None
    if st.session_state.get(rk) not in [None] + list(byrun):
        st.session_state[rk] = None
    a, b = st.columns(2)
    dataset = a.selectbox(
        "分析数据",
        [None] + list(bydata),
        key=dk,
        format_func=lambda x: bydata[x]["name"] if x else "选择数据集",
    )
    run = b.selectbox(
        "解读任务",
        [None] + list(byrun),
        key=rk,
        format_func=lambda x: run_label(byrun[x]) if x else "暂不关联",
    )
    from ui.model_controls import render as model_controls

    models, model_params, apply_models = model_controls(
        task, "models_" + pid + (selected or "new")
    )
    if apply_models:
        preset = "使用所选模型和参数生成方案"
    for m in history.get("messages", []):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            meta = m.get("meta", {})
            if m["role"] == "assistant" and meta:
                mode = meta.get("mode")
                label = (
                    "模型 · " + meta.get("model", "")
                    if mode == "configured_model"
                    else (
                        "本地结果分析"
                        if mode == "offline_extractive"
                        else (
                            "任务状态"
                            if mode in ["offline_workflow", "workflow_control"]
                            else "模型失败，已使用本地事实"
                        )
                    )
                )
                st.caption(
                    label
                    + (
                        " · " + meta["failure"].get("code", "")
                        if meta.get("failure")
                        else ""
                    )
                )
    if history.get("agent_notes"):
        with st.expander("协作复核"):
            for note in history["agent_notes"]:
                st.write(note["agent"].upper() + "：" + note["summary"])
                st.caption(
                    {
                        "configured_model": "模型复核",
                        "deterministic_policy": "本地规则说明",
                        "degraded_policy": "模型复核未完成，显示规则结论",
                    }.get(note["source"], note["source"])
                )
    if task:
        show_task(client, pid, selected, task, writable)
    if not history.get("messages"):
        st.info("上传数据后可让助手生成方案；选择已完成任务可直接分析结果。")
    prompt = st.chat_input("例如：简要分析这次结果；或帮我生成统计分析方案") or preset
    if prompt:
        body = {
            "message": prompt,
            "thread_id": selected,
            "dataset_id": dataset,
            "models": models or None,
            "model_parameters": model_params,
        }
        if run != history.get("run_id"):
            # The selector is an explicit view; persist it only on selection change.
            if run is not None or not task:
                body["run_id"] = run or ""
        with st.spinner("处理中…"):
            reply = client.post("/chat", body)
        if reply:
            remember_reply(reply, pid)
            st.rerun()
