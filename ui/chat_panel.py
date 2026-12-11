"""A bounded conversation, separate from numerical outputs and task controls."""

from html import escape
import streamlit as st
from storage.database import digest
from ui.refresh import refresh
from ui.theme import section


def phase_for(ws, history):
    task = history.get("task") or {}
    stage = task.get("stage", "idle")
    if (
        history.get("statistics_report_id")
        or task.get("statistics_report_id")
        or stage == "awaiting_statistics"
    ):
        return 4
    if not ws.get("dataset_id"):
        return 0
    if not task or stage in [
        "idle",
        "inspecting",
        "planning",
        "needs_dataset",
        "awaiting_parameters",
        "qc_blocked",
        "blocked",
        "outcome_unknown",
    ]:
        return 1
    return 2 if stage in ["awaiting_approval", "queued", "running", "submitting"] else 3


def message_label(message):
    if message["role"] == "user":
        return "你", ""
    meta = message.get("meta") or {}
    mode = meta.get("mode")
    badge = {
        "configured_model": "AI 回答",
        "offline_extractive": "本地摘要",
        "degraded_extractive": "本地摘要",
        "task_workflow": "流程反馈",
    }.get(mode, "")
    return "分析助手", badge


def bubble(message, key, pending=False):
    role = "user" if message["role"] == "user" else "assistant"
    label, badge = message_label(message)
    with st.container(key="dialogue_message_" + key), st.chat_message(
        role, avatar=":material/person:" if role == "user" else ":material/neurology:"
    ):
        st.markdown(
            '<div class="sfc-message-heading sfc-role-'
            + role
            + '"><span>'
            + label
            + "</span>"
            + (
                ('<span class="sfc-source-badge">' + escape(badge) + "</span>")
                if badge
                else ""
            )
            + "</div>",
            unsafe_allow_html=True,
        )
        st.markdown(message["content"])
        refs = (message.get("meta") or {}).get("knowledge_sources", [])
        if refs:
            with st.expander("本轮读取的资料"):
                for ref in refs:
                    st.write(
                        ref["title"]
                        + (" · 未审核Wiki" if ref.get("kind") == "draft_wiki" else "")
                    )
                    st.write(ref["locator"])
        if pending:
            pass


def active_pending(client, pid, ws):
    pending = st.session_state.get("chat_pending_" + pid)
    if not pending or pending.get("thread_id") != ws.get("thread_id"):
        return None
    item = client.get("/assistant/requests/" + pending["id"], quiet=True)
    if item and item["status"] == "completed":
        st.session_state.pop("chat_pending_" + pid, None)
        return None
    return dict(
        pending,
        status=(item or {}).get("status", "queued"),
        error=(item or {}).get("error"),
    )


def render(client, pid, writable):
    from ui.workbench import (
        submit_message,
        task_card,
        result_panel,
        statistics_panel,
        report_panel,
    )
    from ui.activity_panel import render as activity

    ws = client.get("/workspace")
    if not ws:
        return
    setup_spec = st.session_state.get("setup_spec_" + pid)
    if setup_spec is not None and setup_spec != digest(
        [ws.get("dataset_id"), ws["models"], ws["parameters"], ws["model_parameters"]]
    ):
        # Synchronize scientific controls only when the assistant changes the
        # analysis context; ordinary chat and result browsing stay local.
        st.rerun()
    pending = active_pending(client, pid, ws)
    history = (
        client.get("/threads/" + ws["thread_id"] + "/history")
        if ws.get("thread_id")
        else {}
    ) or {}
    task = history.get("task") or {}
    phase = phase_for(ws, history)
    feed = client.get("/activity", quiet=True) or {}
    busy = bool(
        pending
        and pending["status"] in ["queued", "running"]
        or any(
            r["status"] in ["queued", "running"]
            and r.get("thread_id") == ws.get("thread_id")
            for r in feed.get("recent_requests", [])
        )
    )
    messages = history.get("messages", [])
    tid = ws.get("thread_id") or "new"
    visible_key = "chat_visible_" + pid + tid
    shown = st.session_state.get(visible_key, 14)
    with st.container(key="conversation_card", border=True):
        st.markdown(
            '<div class="sfc-chat-title"><span class="sfc-chat-icon">◌</span><div><h3>与 Agent 对话</h3></div></div>',
            unsafe_allow_html=True,
        )
        status = feed.get("current", "等待你的消息")
        st.markdown(
            '<div class="sfc-chat-status"><span class="sfc-dot"></span>'
            + escape(status)
            + "</div>",
            unsafe_allow_html=True,
        )
        if len(messages) > shown:
            if st.button("查看更早消息", key="older_" + pid + tid, type="tertiary"):
                st.session_state[visible_key] = shown + 14
                refresh()
        count_key = "chat_count_" + pid + tid
        prior = st.session_state.get(count_key)
        count = [
            len(messages),
            pending.get("id") if pending else None,
            pending.get("status") if pending else None,
        ]
        auto = shown <= 14 and prior != count
        st.session_state[count_key] = count
        with st.container(
            height=520, border=False, key="dialogue_history_" + pid, autoscroll=auto
        ):
            if not messages and not pending:
                st.markdown(
                    '<div class="sfc-chat-empty"><strong>从这里开始对话</strong></div>',
                    unsafe_allow_html=True,
                )
            for i, message in enumerate(messages[-shown:]):
                message_key = (
                    tid + "_" + str(len(messages) - min(shown, len(messages)) + i)
                )
                bubble(message, message_key)
                meta = message.get("meta") or {}
                if meta.get("statistics_report_id"):
                    if st.button(
                        "查看这份统计报告",
                        key="chat_report_"
                        + tid
                        + str(len(messages) - min(shown, len(messages)) + i),
                    ):
                        st.session_state["chat_selected_report_" + pid + tid] = meta[
                            "statistics_report_id"
                        ]
                        refresh()
                export_id = meta.get("export_id")
                if export_id:
                    if st.button(
                        "准备下载结果包", key="chat_export_" + export_id + message_key
                    ):
                        raw = client.get(
                            "/exports/" + export_id + "/download", binary=True
                        )
                        if raw:
                            st.session_state["chat_export_bytes_" + export_id] = raw
                    if st.session_state.get("chat_export_bytes_" + export_id):
                        st.download_button(
                            "下载结果包",
                            st.session_state["chat_export_bytes_" + export_id],
                            file_name="SFC_results.zip",
                            key="dl_" + export_id + message_key,
                            on_click="ignore",
                        )
            if pending:
                # A queued request may not yet be in the committed history.
                if (
                    not messages
                    or messages[-1]["role"] != "user"
                    or messages[-1]["content"] != pending["message"]
                ):
                    bubble(
                        dict(role="user", content=pending["message"]),
                        "pending-user" + pending["id"],
                    )
                if pending["status"] == "failed":
                    st.warning(
                        (pending.get("error") or {}).get(
                            "message", "消息暂未完成，已保存。"
                        )
                    )
                    if st.button("重试这条消息", key="chat_retry_" + pending["id"]):
                        if client.post(
                            "/assistant/requests/" + pending["id"] + "/retry"
                        ):
                            refresh()
                else:
                    bubble(
                        dict(role="assistant", content="已收到，正在处理你的问题。"),
                        "pending-assistant" + pending["id"],
                        pending=True,
                    )
        placeholders = {
            0: "可以先问方法；计算前请上传 SC、FC 和 ROI 清单",
            1: "例如：还缺什么信息？请按当前设置制定方案",
            2: "例如：现在在计算哪个模型？",
            3: "例如：比较各模型的结果，解释主要差异",
            4: "例如：解释统计结果，或导出报告",
        }
        prompt = st.chat_input(
            placeholders[phase], key="agent_chat_input_" + pid + tid, disabled=busy
        )
        if prompt:
            submit_message(client, pid, ws, prompt)
        task_card(client, ws, task, writable)
        with st.expander("任务进度与执行记录", icon=":material/route:"):
            from ui.theme import journey

            journey(phase)
            activity(client, pid, ws, poll=False, value=feed)
    job = (
        (client.get("/runs/" + ws["run_id"], quiet=True) or {})
        if ws.get("run_id")
        else {}
    )
    if job.get("result_ref") and job.get("status") in ["completed", "partial"]:
        with st.container(key="analysis_output", border=True):
            section("RESULT", "分析结果")
            a, b = st.columns(2)
            if a.button("解读结果", use_container_width=True, disabled=busy):
                submit_message(client, pid, ws, "解释本次全部被试、各模型的结果")
            if b.button("进入统计分析", use_container_width=True):
                st.session_state["open_statistics_" + pid] = True
                refresh()
            result_panel(client, ws)
            if task.get("stage") == "awaiting_statistics":
                st.session_state["open_statistics_" + pid] = True
            statistics_panel(client, pid, ws, writable)
    report_id = (
        st.session_state.get("chat_selected_report_" + pid + tid)
        or history.get("statistics_report_id")
        or task.get("statistics_report_id")
    )
    if report_id:
        report_panel(client, report_id, ws.get("thread_id") or pid)
