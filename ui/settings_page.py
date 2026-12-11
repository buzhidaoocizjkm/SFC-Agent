"""Model, knowledge and diagnostics live here instead of repeating on every page."""

import pandas as pd
import streamlit as st
from services.presentation import format_time
from ui.components import model_label, technical_export
from ui.theme import section


def trace_rows(events):
    starts = {e["span_id"]: e for e in events if e["event"] == "started"}
    names = {
        "llm": "模型",
        "tool": "工具",
        "worker": "后台计算",
        "plan": "方案",
        "inspection": "数据检查",
        "agent": "Agent",
        "model": "数值模型",
        "simulation": "仿真",
        "rag": "知识检索",
        "embedding": "语义向量",
        "statistics": "统计分析",
        "knowledge": "文档入库",
    }
    rows = []
    for e in events:
        category = e["stage"].split(".")[0]
        if category not in names or e["event"] not in [
            "finished",
            "failed",
            "blocked",
            "degraded",
        ]:
            continue
        start = starts.get(e["span_id"])
        elapsed = e["data"].get("duration_ms")
        if elapsed is None and start:
            elapsed = (e["created"] - start["created"]) * 1000
        rows.append(
            {
                "阶段": names[category]
                + " · "
                + e["data"].get("phase", e["stage"].split(".")[-1]),
                "状态": "完成" if e["event"] == "finished" else "未完成",
                "耗时": f"{elapsed/1000:.2f}s" if elapsed is not None else "—",
                "问题": e["data"].get("code", "—"),
            }
        )
    return rows


def render(client, pid, role, model_status):
    section("SET", "设置")
    selected_key = "settings_section_" + pid
    saved_key = "settings_choice_" + pid
    if selected_key not in st.session_state:
        st.session_state[selected_key] = st.session_state.get(saved_key, "模型连接")

    def remember_section():
        st.session_state[saved_key] = st.session_state[selected_key]

    page = st.radio(
        "设置栏目",
        ["模型连接", "知识库", "运行诊断", "Agent设计"],
        horizontal=True,
        label_visibility="collapsed",
        key=selected_key,
        on_change=remember_section,
    )

    @st.fragment(key="settings_body_" + pid + "_" + page)
    def body():
        if page == "模型连接":
            model_connection(client, pid, role, client.get("/model/status") or {})
        elif page == "知识库":
            from ui.knowledge_panel import render as knowledge

            knowledge(client, pid, role)
        elif page == "运行诊断":
            diagnostics(client, pid, role)
        else:
            architecture(client, pid, role)

    body()


def model_connection(client, pid, role, model_status):
    st.markdown("**模型连接**")
    st.write(model_label(model_status))
    source = (
        "项目已保存设置"
        if model_status.get("source") == "project"
        else "API进程环境变量"
    )
    pass
    if model_status.get("configured"):
        pass
    pass
    with st.form("model_config"):
        mode = st.selectbox(
            "服务",
            ["openai_compatible", "ollama"],
            index=1 if model_status.get("mode") == "ollama" else 0,
            format_func=lambda x: (
                "OpenAI兼容API / 千问" if x == "openai_compatible" else "本机Ollama"
            ),
        )
        base = st.text_input(
            "Base URL",
            value=model_status.get("base_url")
            or "https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
        model = st.text_input(
            "模型名称", value=model_status.get("model") or "qwen-plus"
        )
        key = st.text_input("API Key（留空保留原密钥）", type="password")
        enable = st.checkbox(
            "启用模型",
            (
                model_status.get("enabled", True)
                if model_status.get("configured")
                else True
            ),
        )
        profile = st.selectbox(
            "兼容设置",
            ["standard", "dashscope_non_thinking", "dashscope_thinking_stream"],
            index=[
                "standard",
                "dashscope_non_thinking",
                "dashscope_thinking_stream",
            ].index(model_status.get("compatibility_profile", "standard")),
            format_func=lambda x: {
                "standard": "标准（沿用服务默认思考设置）",
                "dashscope_non_thinking": "DashScope混合模型：关闭思考",
                "dashscope_thinking_stream": "DashScope：思考＋流式",
            }[x],
        )
        pass
        a, b = st.columns(2)
        timeout = a.number_input(
            "超时（秒）", 5, 90, int(model_status.get("timeout_seconds", 30))
        )
        maximum = b.number_input(
            "最大输出Token",
            256,
            8192,
            int(model_status.get("max_output_tokens", 2048)),
            step=256,
        )
        with st.expander("费用估算（可选）"):
            pass
            ip = st.number_input(
                "输入单价（元/百万Token）",
                value=model_status.get("input_price_cny_per_million"),
                min_value=0.0,
                step=0.1,
            )
            op = st.number_input(
                "输出单价（元/百万Token）",
                value=model_status.get("output_price_cny_per_million"),
                min_value=0.0,
                step=0.1,
            )
        a, b = st.columns(2)
        saved = a.form_submit_button("保存连接", disabled=role != "owner")
        tested = b.form_submit_button(
            "保存并测试", disabled=role != "owner", type="primary"
        )
        if saved or tested:
            value = {
                "mode": mode,
                "base_url": base,
                "model": model,
                "enable": enable,
                "timeout_seconds": timeout,
                "compatibility_profile": profile,
                "max_output_tokens": maximum,
                "input_price_cny_per_million": ip,
                "output_price_cny_per_million": op,
            }
            if key:
                value["api_key"] = key
            if client.put("/model/settings", value):
                if tested:
                    with st.spinner("测试本次配置，最多3次模型调用…"):
                        client.post("/model/test")
                st.rerun()
    if st.button("测试已保存连接", disabled=role != "owner"):
        with st.spinner("测试中，最多3次模型调用…"):
            result = client.post("/model/test")
        if result:
            st.rerun()
    last = model_status.get("last_test")
    if last and model_status.get("last_test_current"):
        pass
        show_model_test(last)


def show_model_test(result):
    (
        st.success
        if result.get("tool_calling_ok")
        else st.warning if result.get("text_ok") else st.error
    )(result["message"])
    labels = {
        "connection_configuration": "读取模型配置",
        "connection_text": "普通文本回复",
        "connection_tools": "请求工具调用",
        "connection_finalize": "回读工具结果",
    }
    failure = result.get("failure") or result.get("tool_error")
    if failure:
        st.write(
            "失败阶段："
            + labels.get(failure.get("phase"), failure.get("phase", "未知"))
        )
        st.info(failure["message"])
        values = {
            "错误": failure["code"],
            "HTTP": failure.get("http_status"),
            "服务错误码": failure.get("provider_error_code"),
            "参数": failure.get("parameter"),
            "Request ID": failure.get("provider_request_id"),
        }
    with st.expander("测试明细"):
        if failure:
            st.write(
                " · ".join(f"{k}：{v}" for k, v in values.items() if v is not None)
            )
        config = result.get("tested_configuration")
        if config:
            st.write({k: v for k, v in config.items() if k != "configuration_id"})
        if result.get("checks"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "阶段": labels[c["phase"]],
                            "结论": {
                                "passed": "通过",
                                "failed": "失败",
                                "not_run": "未执行",
                            }[c["status"]],
                        }
                        for c in result["checks"]
                    ]
                ),
                hide_index=True,
                width="stretch",
            )


def diagnostics(client, pid, role):
    from ui.activity_panel import render as activity

    ws = client.get("/workspace") or {}
    runs = [r for r in (client.get("/runs") or []) if r["kind"] == "analysis"]
    selected = None
    if runs:
        chosen = st.selectbox(
            "分析记录",
            runs,
            format_func=lambda r: r.get("display_id", r["id"]),
            key="diagnostic_analysis_" + pid,
        )
        selected = chosen.get("analysis_session_id")
    activity(client, pid, ws, session_id=selected, poll=False)
    with st.expander("调用与费用"):
        metrics = client.get("/metrics") or {}
        a, b, c = st.columns(3)
        a.metric("模型调用", metrics.get("llm_calls", 0))
        b.metric("输入 Token", metrics.get("input_tokens_known", 0))
        c.metric("输出 Token", metrics.get("output_tokens_known", 0))
        amount = metrics.get("known_estimated_cost_cny")
        st.write(
            "费用估算：" + (f"¥{amount:.6f}" if amount is not None else "未配置单价")
        )
    if runs:
        with st.expander("技术记录导出"):
            technical_export(client, "run", chosen["id"], "diagnostic_" + chosen["id"])


def architecture(client, pid, role):
    profile = client.get("/agent/profile")
    if profile:
        st.write("Agent角色数：" + str(profile["agent_count"]))
        st.write(
            "提示词模板数："
            + str(profile["prompt_count"])
            + "；一个角色可按任务使用多个模板。"
        )
        st.write(profile["strategy"])
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "角色": r["name"],
                        "执行方式": r.get("execution_style", ""),
                        "可用工具": "、".join(r["tools"]),
                    }
                    for r in profile["roles"]
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "模板": k,
                        "所属角色": v["role"],
                        "用途": v["purpose"],
                        "运行时组合": " + ".join(v["composition"]),
                    }
                    for k, v in profile["prompts"].items()
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        name = st.selectbox(
            "提示词",
            list(profile["prompts"]),
            format_func=lambda x: {
                "system": "Reporter基础约束 / 方法问答",
                "planner": "任务规划",
                "result_interpreter": "结果解读",
                "qc": "质检Agent",
                "reviewer": "复核Agent",
                "statistics_interpreter": "统计解读",
                "document_translation": "文献中文翻译",
            }[x],
        )
        st.text(profile["prompts"][name]["text"])
