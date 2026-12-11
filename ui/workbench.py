"""One workbench: upload/config above, Agent conversation and outputs below."""

import io, zipfile
from urllib.parse import quote
import pandas as pd
import streamlit as st
from ui.refresh import refresh
from pydantic import ValidationError
from schemas.model_parameters import MODEL_IDS, ModelParameters
from services.model_presentation import MODEL_LABELS, LABELS
from services.presentation import STATUS, format_time
from ui.components import technical_export
from ui.upload_panel import render as upload, patch_workspace, metadata
from storage.database import digest
from ui.theme import section, context_chips


def configuration(client, pid, ws, writable):
    def refresh_controls():
        st.rerun(["analysis_setup_" + pid, "agent_dialogue_" + pid])

    key = "config_" + pid + "_" + (ws.get("dataset_id") or "new")
    sync_key = key + "_server_signature"
    signature = digest([ws["models"], ws["model_parameters"], ws["parameters"]])
    previous = st.session_state.get(sync_key)
    if previous is not None and previous != signature:
        # Agent changes arrive from the server; UI edits keep stable widget keys.
        # Changing keys on every edit would silently discard a second edit.
        for widget in list(st.session_state):
            if widget.startswith(key) and widget != sync_key:
                st.session_state.pop(widget, None)
    st.session_state[sync_key] = signature
    models = st.multiselect(
        "计算模型",
        MODEL_IDS,
        default=ws["models"],
        format_func=lambda m: MODEL_LABELS[m],
        on_change=refresh_controls,
        key=key + "_models",
    )
    if "communication" in models:
        from ui.coordinate_controls import render as coordinates

        coordinates(client, pid, ws, writable)
    params = ModelParameters.model_validate(ws["model_parameters"]).model_dump()
    common = dict(ws["parameters"])
    ok = bool(models)
    pass
    with st.expander("处理参数"):
        a, b = st.columns(2)
        common["min_global_valid_fraction"] = a.number_input(
            "全脑最低有效比例",
            min_value=0.01,
            max_value=1.0,
            value=common["min_global_valid_fraction"],
            step=0.05,
            on_change=refresh_controls,
            key=key + "global",
        )
        common["min_network_valid_fraction"] = b.number_input(
            "网络最低有效比例",
            min_value=0.01,
            max_value=1.0,
            value=common["min_network_valid_fraction"],
            step=0.05,
            on_change=refresh_controls,
            key=key + "network",
        )
        pass
        if "statistical" in models:
            with st.expander("统计模型"):
                common["sc_threshold"] = st.number_input(
                    "统计 SC 阈值",
                    value=common["sc_threshold"],
                    min_value=0.0,
                    step=0.001,
                    on_change=refresh_controls,
                    key=key + "stat_threshold",
                )
                common["sc_normalization"] = st.selectbox(
                    "统计 SC 归一化",
                    ["none", "max"],
                    index=["none", "max"].index(common["sc_normalization"]),
                    on_change=refresh_controls,
                    key=key + "stat_norm",
                )
                common["retain_zero_sc_edges"] = st.checkbox(
                    "零 SC 边参与 Spearman",
                    value=common["retain_zero_sc_edges"],
                    on_change=refresh_controls,
                    key=key + "stat_zero",
                )
        for model in models:
            if model == "statistical":
                continue
            with st.expander(MODEL_LABELS[model]):
                for field, value in params[model].items():
                    if field == "isolated_node_policy":
                        continue
                    label, help_ = LABELS[field]
                    widget = key + model + field
                    if field in ["sc_normalization", "search", "metric"]:
                        options = {
                            "sc_normalization": ["none", "max"],
                            "search": ["bayesian_ei", "grid"],
                            "metric": ["low_sqrt_r2", "low_r2"],
                        }[field]
                        params[model][field] = st.selectbox(
                            label,
                            options,
                            index=options.index(value),
                            help=help_,
                            on_change=refresh_controls,
                            key=widget,
                        )
                    elif isinstance(value, list):
                        raw = st.text_input(
                            label,
                            ", ".join(map(str, value)),
                            help=help_,
                            on_change=refresh_controls,
                            key=widget,
                        )
                        try:
                            params[model][field] = [
                                float(s.strip()) for s in raw.split(",")
                            ]
                        except ValueError:
                            ok = False
                            st.error(label + "需为逗号分隔的数值。")
                    else:
                        params[model][field] = st.number_input(
                            label,
                            value=value,
                            step=1 if isinstance(value, int) else 0.01,
                            help=help_,
                            on_change=refresh_controls,
                            key=widget,
                        )
    try:
        ModelParameters.model_validate(params)
    except ValidationError as exc:
        ok = False
        for error in exc.errors():
            st.error(" / ".join(map(str, error["loc"])) + "：" + error["msg"])
    if ok and (
        models != ws["models"]
        or params != ws["model_parameters"]
        or common != ws["parameters"]
    ):
        new = patch_workspace(
            client, ws, dict(models=models, model_parameters=params, parameters=common)
        )
        if new:
            ws.update(new)
            st.session_state[sync_key] = digest(
                [ws["models"], ws["model_parameters"], ws["parameters"]]
            )
        else:
            ok = False
    return bool(ok and writable and ws.get("dataset_id"))


@st.fragment(run_every=3)
def inspection(client, ws):
    if not ws.get("dataset_id"):
        return
    report = client.get("/datasets/" + ws["dataset_id"] + "/inspection", quiet=True)
    if not report:
        return
    if "records" in report:
        if not report["passed"]:
            st.error("数据检查存在阻断问题，修正后重新上传。")
        label = (
            f"检查通过 · {len(report['records'])}条记录"
            if report["passed"]
            else "数据检查详情"
        )
        with st.expander(label, expanded=not report["passed"]):
            from ui.components import inspection_view

            inspection_view(report)
    else:
        pass


def history_panel(client, pid, ws):
    runs = [
        r
        for r in (client.get("/runs", cache_seconds=2) or [])
        if r["kind"] == "analysis"
    ]
    if not runs:
        return
    with st.expander("历史分析"):
        chosen = st.selectbox(
            "选择分析",
            runs,
            format_func=lambda r: r.get("display_id", r["id"])
            + " · "
            + STATUS.get(r["status"], r["status"]),
            key="analysis_history_" + pid,
        )
        if st.button("打开分析", key="history_open_" + pid):
            if patch_workspace(client, ws, dict(run_id=chosen["id"], thread_id=None)):
                refresh()


def task_card(client, ws, task, writable):
    if not task:
        return
    tid = ws["thread_id"]
    stage = task["stage"]
    if stage in ["queued", "running", "completed", "partial", "inspecting", "idle"]:
        if writable and stage in ["queued", "running"] and task.get("run_id"):
            if st.button("取消本次计算", key="cancel_active_" + tid):
                client.post("/runs/" + task["run_id"] + "/cancel")
                refresh()
        return
    with st.container(border=True):
        st.markdown("**" + task["stage_label"] + "**")
        if task.get("error"):
            st.warning(task["error"]["message"])
        if stage == "awaiting_approval":
            changed = (
                task.get("models") != ws["models"]
                or task.get("parameters") != ws["parameters"]
                or task.get("model_parameters") != ws["model_parameters"]
            )
            if changed:
                st.warning("上方设置已更改，请重新生成方案后确认。")
            st.write(
                "模型："
                + "、".join(
                    MODEL_LABELS[m] for m in task.get("models", ["statistical"])
                )
            )
            p = task.get("preview") or {}
            pass
            with st.expander("核对本次参数"):
                st.dataframe(
                    pd.DataFrame(task.get("parameter_rows", [])),
                    hide_index=True,
                    width="stretch",
                )
                if task.get("model_parameter_rows"):
                    st.dataframe(
                        pd.DataFrame(task["model_parameter_rows"]),
                        hide_index=True,
                        width="stretch",
                    )
                for model, rows in p.get("models", {}).items():
                    if model != "statistical":
                        pass
                        st.dataframe(
                            pd.DataFrame(rows[:10]), hide_index=True, width="stretch"
                        )
            if st.button(
                "确认并计算",
                type="primary",
                disabled=not writable or changed,
                key="confirm_" + task["plan_hash"],
            ):
                if client.post(
                    "/threads/" + tid + "/confirm",
                    dict(plan_id=task["plan_id"], expected_plan_hash=task["plan_hash"]),
                ):
                    refresh()
        elif stage in ["completed", "partial"]:
            pass
        elif stage == "qc_blocked":
            q = task.get("inspection_summary") or {}
            if q.get("issues"):
                st.dataframe(
                    pd.DataFrame(q["issues"]), hide_index=True, width="stretch"
                )
        if writable and stage in ["queued", "running"] and task.get("run_id"):
            if st.button("取消本次计算"):
                client.post("/runs/" + task["run_id"] + "/cancel")
                refresh()
        with st.expander("运行详情"):
            pass
            if task.get("plan_id"):
                technical_export(client, "plan", task["plan_id"], "plan_" + tid)


@st.fragment
def result_panel(client, ws):
    rid = ws.get("run_id")
    if not rid:
        return
    job = client.get("/runs/" + rid, quiet=True) or {}
    if not job.get("result_ref"):
        return
    overview = client.get(
        "/runs/" + rid + "/overview",
        quiet=True,
        cache_seconds=120,
        cache_token=job["result_ref"],
    )
    if not overview:
        return
    with st.expander("本次计算结果 · 全部被试", expanded=True):
        pass
        pass
        if overview["global_rows"]:
            st.dataframe(
                pd.DataFrame(overview["global_rows"]), hide_index=True, width="stretch"
            )
        if overview.get("biophysical_rows"):
            pass
            st.dataframe(
                pd.DataFrame(overview["biophysical_rows"]),
                hide_index=True,
                width="stretch",
            )
        if overview.get("failures"):
            st.warning(
                f"{len(overview['failures'])}项模型计算失败，详细诊断随结果保存。"
            )
        if overview["network_rows"]:
            with st.expander("全部被试子网络结果"):
                st.dataframe(
                    pd.DataFrame(overview["network_rows"]),
                    hide_index=True,
                    width="stretch",
                )
        if overview["subjects"]:
            sid = st.selectbox(
                "查看节点结果的被试", overview["subjects"], key="nodes_subject_" + rid
            )
            if st.checkbox("展开节点表", key="show_nodes_" + rid):
                selected = (
                    client.get(
                        "/runs/" + rid + "/overview?subject_id=" + quote(sid, safe=""),
                        cache_seconds=120,
                        cache_token=job["result_ref"],
                    )
                    or {}
                )
                st.dataframe(
                    pd.DataFrame(selected.get("node_rows", [])),
                    hide_index=True,
                    width="stretch",
                )
        if st.button("准备全部计算结果", key="prepare_" + rid):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
                for name in overview.get("files", []):
                    raw = client.get("/runs/" + rid + "/files/" + name, binary=True)
                    if raw is None:
                        return
                    z.writestr(name, raw)
            st.session_state["result_zip_" + rid] = stream.getvalue()
        if st.session_state.get("result_zip_" + rid):
            st.download_button(
                "下载计算结果 ZIP",
                st.session_state["result_zip_" + rid],
                file_name=(overview.get("display_id") or "SFC_results") + ".zip",
                key="result_download_" + rid,
                on_click="ignore",
            )


def report_panel(client, report_id, key):
    report = client.get("/statistics/" + report_id, quiet=True, cache_seconds=120)
    if not report:
        return
    with st.expander("统计明细与下载", expanded=False):
        rows = [
            {k: v for k, v in row.items() if k != "used_subject_ids"}
            for row in report["rows"]
        ]
        st.dataframe(
            pd.DataFrame(rows).rename(
                columns={
                    "model_id": "模型",
                    "metric": "指标",
                    "target": "范围",
                    "operation": "方法",
                    "n_total": "总样本",
                    "n": "有效样本",
                    "n_excluded": "排除数",
                    "mean": "均值",
                    "sd": "标准差",
                    "median": "中位数",
                    "minimum": "最小值",
                    "maximum": "最大值",
                    "statistic": "统计量",
                    "p_value": "P值",
                    "q_value": "BH校正Q值",
                    "status": "状态",
                    "missing_reason": "缺失原因",
                    "group_1": "组1",
                    "group_2": "组2",
                    "n_1": "组1样本",
                    "n_2": "组2样本",
                    "mean_1": "组1均值",
                    "mean_2": "组2均值",
                    "mean_difference": "均值差",
                    "ci_low": "95%CI下界",
                    "ci_high": "95%CI上界",
                    "cohen_d": "Cohen d",
                    "reject_null_at_0_05": "在0.05水平拒绝零假设",
                }
            ),
            hide_index=True,
            width="stretch",
        )
        if st.button("准备统计结果", key="prepare_statistics_" + key):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
                for name in report["files"]:
                    raw = client.get(
                        "/statistics/" + report_id + "/files/" + name, binary=True
                    )
                    if raw is None:
                        return
                    z.writestr(name, raw)
            st.session_state["statistics_zip_" + key] = stream.getvalue()
        if st.session_state.get("statistics_zip_" + key):
            st.download_button(
                "下载统计报告 ZIP",
                st.session_state["statistics_zip_" + key],
                file_name="SFC_statistics.zip",
                key="stats_download_" + key,
                on_click="ignore",
            )


def submit_message(client, pid, ws, message, statistics=None):
    import uuid
    from schemas.contracts import ParameterPatch

    body = dict(
        message=message,
        use_workspace=True,
        dataset_id=ws.get("dataset_id"),
        run_id=ws.get("run_id"),
        thread_id=ws.get("thread_id"),
        models=ws["models"],
        model_parameters=ws["model_parameters"],
        parameters={
            k: v
            for k, v in ws["parameters"].items()
            if k in ParameterPatch.model_fields
        },
    )
    if statistics is not None:
        body["statistics_request"] = statistics
    key = "assistant_pending_nonce_" + pid
    pending = st.session_state.get(key)
    if not pending or pending["payload"] != digest(body):
        pending = {"payload": digest(body), "key": uuid.uuid4().hex}
        st.session_state[key] = pending
    item = client.post("/assistant/messages", body, idempotency_key=pending["key"])
    if item:
        st.session_state.pop(key, None)
        st.session_state["pending_request_" + pid] = item["id"]
        st.session_state["chat_pending_" + pid] = dict(
            id=item["id"], thread_id=item["thread_id"], message=message
        )
        refresh()


@st.fragment
def statistics_panel(client, pid, ws, writable):
    if not ws.get("run_id"):
        return
    job = client.get("/runs/" + ws["run_id"], quiet=True) or {}
    if job.get("status") not in ["completed", "partial"]:
        return
    with st.expander(
        "统计分析", expanded=st.session_state.get("open_statistics_" + pid, False)
    ):
        metadata(client, pid, ws, writable)
        info = (
            client.get(
                "/runs/" + ws["run_id"] + "/overview",
                quiet=True,
                cache_seconds=120,
                cache_token=job.get("result_ref"),
            )
            or {}
        )
        allowed = [m for m in info.get("models", []) if m != "biophysical"]
        if not allowed:
            st.info("本次仅包含生物物理仿真参数，没有可用于当前 SFC 统计的节点指标。")
            return
        a, b = st.columns(2)
        operation = a.selectbox(
            "统计方法",
            ["descriptive", "independent_t", "paired_t", "spearman", "pearson"],
            format_func=lambda k: {
                "descriptive": "描述性统计",
                "independent_t": "两组独立 t 检验",
                "paired_t": "配对 t 检验",
                "spearman": "Spearman 相关",
                "pearson": "Pearson 相关",
            }[k],
            key="stats_op_" + pid,
        )
        level = b.selectbox(
            "分析范围",
            ["global", "network", "node"],
            format_func=lambda k: {
                "global": "全脑",
                "network": "子网络",
                "node": "节点",
            }[k],
            key="stats_level_" + pid,
        )
        models = st.multiselect(
            "统计模型",
            allowed,
            default=allowed,
            format_func=lambda k: MODEL_LABELS[k],
            key="stats_models_" + ws["run_id"],
        )
        request = dict(operation=operation, level=level, models=models)
        needs_table = operation in ["independent_t", "spearman", "pearson"]
        available = ws.get("metadata_summary")
        if needs_table and not available:
            st.write("此方法需要先添加匹配的分组或量表 CSV。")
        if operation == "independent_t":
            request["group_column"] = st.text_input(
                "分组列名", "group", key="stats_group_" + pid
            )
        if operation in ["spearman", "pearson"]:
            request["score_column"] = st.text_input(
                "量表列名", key="stats_score_" + pid
            )
        if operation == "paired_t":
            previous = [
                r
                for r in (client.get("/runs") or [])
                if r["kind"] == "analysis"
                and r["id"] != ws["run_id"]
                and r["status"] in ["completed", "partial"]
            ]
            if previous:
                request["comparison_run_id"] = st.selectbox(
                    "配对的另一分析",
                    previous,
                    format_func=lambda r: r.get("display_id", r["id"]),
                )["id"]
            else:
                st.write("需要另一份按被试编号匹配的已完成分析。")
        enabled = bool(
            writable
            and models
            and (available or not needs_table)
            and (
                operation not in ["spearman", "pearson"] or request.get("score_column")
            )
            and (operation != "paired_t" or request.get("comparison_run_id"))
        )
        if st.button("执行统计分析", type="primary", disabled=not enabled):
            submit_message(client, pid, ws, "按所选设置执行统计分析", request)


def setup_panel(client, pid, writable):
    ws = client.get("/workspace")
    if not ws:
        return
    task = (
        (
            (client.get("/threads/" + ws["thread_id"] + "/task", quiet=True) or {}).get(
                "task"
            )
            or {}
        )
        if ws.get("thread_id")
        else {}
    )
    stage = task.get("stage", "idle")
    notice = st.session_state.pop("workspace_notice_" + pid, None)
    if notice:
        st.toast(notice)
    with st.container(key="data_card"):
        a, b = st.columns([4, 1])
        a.markdown("**" + (ws.get("display_id") or "开始一项新分析") + "**")
        current = ws.get("dataset_summary")
        if current:
            a.write(
                f"{current['records']} 名被试 · {current['nodes']} 个脑区 · {len(ws['models'])} 个模型"
            )
        upload(client, pid, ws, writable)
        inspection(client, ws)
        with st.expander(
            "计算模型与参数",
            expanded=not bool(current) or stage == "awaiting_parameters",
        ):
            ready = configuration(client, pid, ws, writable)
        settings_changed = bool(task) and any(
            task.get(k) != ws[k] for k in ("models", "model_parameters", "parameters")
        )
        if (
            current
            and stage not in ["queued", "running", "submitting"]
            and (
                settings_changed
                or stage
                not in [
                    "awaiting_approval",
                    "completed",
                    "partial",
                    "awaiting_statistics",
                ]
            )
        ):
            label = "更新计划并继续" if task else "制定分析计划"
            if st.button(
                label, type="primary", disabled=not ready, use_container_width=True
            ):
                submit_message(
                    client,
                    pid,
                    ws,
                    (
                        "按当前设置重新分析，生成完整分析方案"
                        if stage in ["cancelled", "failed"]
                        or (stage == "blocked" and task.get("run_id"))
                        else "根据当前模型与参数生成完整分析方案，并逐步执行"
                    ),
                )
        history_panel(client, pid, ws)
    st.session_state["setup_spec_" + pid] = digest(
        [ws.get("dataset_id"), ws["models"], ws["parameters"], ws["model_parameters"]]
    )


def render(client, pid, writable):
    from ui.chat_panel import render as chat

    @st.fragment(key="analysis_setup_" + pid)
    def setup():
        setup_panel(client, pid, writable)

    @st.fragment(run_every=3, key="agent_dialogue_" + pid)
    def dialogue():
        chat(client, pid, writable)

    setup()
    dialogue()
