"""Shared display helpers; numerical facts stay in backend services."""

import pandas as pd
import streamlit as st
from services.presentation import STATUS, format_time, inspection_tables


def run_label(run):
    return (
        STATUS.get(run["status"], run["status"])
        + " · "
        + format_time(run.get("ended") or run.get("created"))
        + " · "
        + run["id"][:8]
    )


def model_label(status):
    if not status.get("configured"):
        return "未配置模型"
    if not status.get("enabled"):
        return "模型已停用"
    test = status.get("last_test") or {}
    if status.get("last_test_current"):
        if test.get("tool_calling_ok"):
            return status["model"] + " · 回复/工具测试通过"
        if test.get("text_ok") or test.get("ok"):
            return status["model"] + " · 普通回复可用"
        return status["model"] + " · 连接测试失败"
    return status["model"] + " · 待测试"


def inspection_view(report):
    if "records" not in report:
        st.info("检查" + STATUS.get(report.get("status"), "等待执行") + "。")
        return
    rows, issues = inspection_tables(report)
    passed = sum(r["passed"] for r in report["records"])
    if report["passed"]:
        st.success(f"{passed}/{len(rows)}条检查通过。")
    else:
        st.error(f"{len(rows)-passed}条记录需要处理，暂不能计算。")
    if issues:
        st.dataframe(pd.DataFrame(issues), hide_index=True, width="stretch")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.download_button(
        "下载全部被试检查表",
        pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"),
        file_name="Subject_QC.csv",
        key="qc_download_" + report["id"],
        on_click="ignore",
    )
    with st.expander("异常位置"):
        for r in report["records"]:
            for name, m in r.get("matrices", {}).items():
                loc = m.get("nonfinite_locations_1based", [])
                if loc:
                    st.write(
                        r["subject_id"]
                        + " / "
                        + name.upper()
                        + "："
                        + "、".join(f"第{i}行第{j}列" for i, j in loc[:8])
                    )


def technical_export(client, kind, object_id, key):
    if st.button("导出详细记录", key="tech_" + key):
        value = client.post("/exports", {"kind": kind, "object_id": object_id})
        if value:
            data = client.get("/exports/" + value["id"] + "/download", binary=True)
            if data:
                st.session_state["tech_bytes_" + key] = data
    if st.session_state.get("tech_bytes_" + key):
        st.download_button(
            "下载记录ZIP",
            st.session_state["tech_bytes_" + key],
            file_name="SFC_records.zip",
            key="tech_dl_" + key,
        )


def remember_reply(reply, pid):
    st.session_state["pending_thread_" + pid] = reply["thread_id"]
    st.session_state["last_trace_" + pid] = reply["trace_id"]
    st.session_state["sync_run_" + pid] = {
        "thread_id": reply["thread_id"],
        "run_id": reply.get("run_id"),
    }
