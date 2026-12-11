"""One compact, live panel for computation, planning, review and writing."""

import pandas as pd
import streamlit as st


def render(client, pid, ws, session_id=None, poll=True, value=None):
    def show():
        path = "/activity" + ("?session_id=" + session_id if session_id else "")
        feed = value if value is not None else (client.get(path, quiet=True) or {})
        st.markdown("**" + feed.get("current", "等待下一步操作") + "**")
        progress = feed.get("progress")
        if progress:
            st.progress(
                progress["fraction"],
                text=f"已处理 {progress['completed']} / {progress['total']} 个被试 × 模型任务",
            )
            if progress["status"] == "running" and not progress["worker_alive"]:
                st.write("后台连接待恢复，已完成的检查点保留。")
        execution = feed.get("execution")
        if execution:
            with st.expander("分析计划 · 第 " + str(execution["revision"]) + " 版"):
                pass
                names = {
                    "pending": "待执行",
                    "running": "进行中",
                    "waiting": "等待",
                    "completed": "完成",
                    "skipped": "后续可选",
                    "blocked": "需处理",
                }
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "步骤": s["title"],
                                "状态": names.get(s["status"], s["status"]),
                                "完成条件": s["success_condition"],
                            }
                            for s in execution["steps"]
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
                for r in execution.get("replans", [])[-3:]:
                    pass
        if feed.get("events"):
            with st.expander("执行记录"):
                if feed.get("display_id"):
                    pass
                st.dataframe(
                    pd.DataFrame(feed["events"]), hide_index=True, width="stretch"
                )
        for request in feed.get("recent_requests", []):
            if request["status"] == "failed":
                st.warning(
                    (request.get("error") or {}).get("message", "对话请求未完成。")
                )
                if st.button("重试本条请求", key="retry_req_" + request["id"]):
                    if client.post("/assistant/requests/" + request["id"] + "/retry"):
                        st.rerun()
        if poll:
            signature = [
                (feed.get("task") or {}).get("stage"),
                [(r["id"], r["status"]) for r in feed.get("recent_requests", [])],
                (feed.get("task") or {}).get("statistics_report_id"),
            ]
            key = "activity_signature_" + pid
            prior = st.session_state.get(key)
            st.session_state[key] = signature
            if prior is not None and prior != signature:
                st.rerun(scope="app")

    if poll:

        @st.fragment(run_every=2)
        def follow():
            show()

        follow()
    else:
        show()
