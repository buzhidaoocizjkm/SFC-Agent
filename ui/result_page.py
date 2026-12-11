"""Native numerical tables and downloads; result interpretation lives in chat."""

import io
from urllib.parse import quote
import zipfile
import pandas as pd
import streamlit as st
from services.presentation import format_time, parameter_rows
from ui.components import run_label, technical_export


def render(client, pid, writable):
    runs = [r for r in (client.get("/runs") or []) if r["kind"] == "analysis"]
    if not runs:
        st.info("暂无分析任务。上传数据后，在对话中生成方案。")
        return
    byid = {r["id"]: r for r in runs}
    key = "result_run_" + pid
    if st.session_state.get(key) not in byid:
        st.session_state[key] = runs[0]["id"]
    rid = st.selectbox(
        "任务", list(byid), key=key, format_func=lambda x: run_label(byid[x])
    )
    run = byid[rid]
    st.caption("完成：" + format_time(run.get("ended")) + " · run_id：" + rid)
    if run.get("error"):
        st.error(run["error"].get("message", "任务失败。"))
    if not run.get("result_ref"):
        st.info("任务尚未发布结果。")
        st.button("刷新")
        if (
            writable
            and run["status"] in ["queued", "running"]
            and st.button("取消任务")
        ):
            client.post("/runs/" + rid + "/cancel")
            st.rerun()
        if writable and run["status"] == "failed" and st.button("重试此任务"):
            plan = next(
                (p for p in (client.get("/plans") or []) if p["id"] == run["plan_id"]),
                None,
            )
            if plan:
                client.post(
                    "/runs/" + rid + "/retry", {"expected_plan_hash": plan["plan_hash"]}
                )
                st.rerun()
        return
    overview = client.get("/runs/" + rid + "/overview")
    if not overview:
        return
    a, b = st.columns(2)
    if a.button("让Agent分析", type="primary"):
        st.session_state["pending_run_" + pid] = rid
        st.session_state["pending_question_" + pid] = (
            "请简要分析这次结果，包括全脑差异、网络特点和解释范围。"
        )
        st.session_state["pending_page"] = "对话"
        st.rerun()
    if b.button("准备结果下载"):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
            for name in overview.get(
                "files", ["subject_sfc.csv", "global.csv", "networks.csv", "nodes.csv"]
            ):
                data = client.get("/runs/" + rid + "/files/" + name, binary=True)
                if data is None:
                    return
                z.writestr(name, data)
        st.session_state["results_zip_" + rid] = stream.getvalue()
    if st.session_state.get("results_zip_" + rid):
        st.download_button(
            "下载全部结果",
            st.session_state["results_zip_" + rid],
            file_name="SFC_results_" + rid[:8] + ".zip",
        )
    if overview.get("failures"):
        st.warning("部分模型失败，已保留其余有效结果。")
        st.dataframe(
            pd.DataFrame(
                [
                    {k: r.get(k) for k in ["subject_id", "model_id", "code", "message"]}
                    for r in overview["failures"]
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    choices = list(
        dict.fromkeys(r.get("模型", "statistical") for r in overview["global_rows"])
    )
    from services.model_presentation import MODEL_LABELS, METRIC_HELP

    chosen = (
        st.selectbox("结果模型", choices, format_func=lambda m: MODEL_LABELS[m])
        if choices
        else None
    )
    if chosen:
        st.caption(METRIC_HELP[chosen])
    tabs = st.tabs(["全脑", "网络", "节点", "生物物理"])
    with tabs[0]:
        st.dataframe(
            pd.DataFrame(
                [
                    r
                    for r in overview["global_rows"]
                    if r.get("模型", "statistical") == chosen
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    with tabs[1]:
        st.dataframe(
            pd.DataFrame(
                [
                    r
                    for r in overview["network_rows"]
                    if r.get("模型", "statistical") == chosen
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    with tabs[2]:
        sid = (
            st.selectbox("被试", overview["subjects"]) if overview["subjects"] else None
        )
        nodes = (
            client.get("/runs/" + rid + "/overview?subject_id=" + quote(sid, safe=""))
            if sid
            else None
        )
        if nodes:
            st.dataframe(
                pd.DataFrame(
                    [
                        r
                        for r in nodes["node_rows"]
                        if r.get("模型", "statistical") == chosen
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
    with tabs[3]:
        if overview.get("biophysical_rows"):
            st.caption(
                "原FastDMF C++核心；Python GP搜索和显式SSIM协议。G是拟合参数，不是三级SFC。"
            )
            st.dataframe(
                pd.DataFrame(overview["biophysical_rows"]),
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("本任务没有生物物理拟合结果。")
    with st.expander("参数与来源"):
        context = client.get("/runs/" + rid + "/context") or {}
        st.caption("算法：" + overview["adapter_version"])
        if overview["adapter_version"] not in [
            "statistical-0.2.0",
            "sfc-multimodel-1.0.0",
        ]:
            st.warning("这是历史算法结果；如需新版结果，请生成新方案重算。")
        st.dataframe(
            pd.DataFrame(parameter_rows(context.get("parameters", {}))),
            hide_index=True,
            width="stretch",
        )
        from services.model_presentation import model_parameter_rows

        specific = model_parameter_rows(
            overview.get("models", ["statistical"]),
            overview.get("model_parameters", {}),
        )
        if specific:
            st.dataframe(pd.DataFrame(specific), hide_index=True, width="stretch")
        st.dataframe(
            pd.DataFrame(overview.get("sources", [])), hide_index=True, width="stretch"
        )
        technical_export(client, "run", rid, "run_" + rid)
