"""Compact typed parameter editors; every computation still requires approval."""

import streamlit as st
from pydantic import ValidationError
from schemas.model_parameters import ModelParameters, MODEL_IDS
from services.model_presentation import MODEL_LABELS, METRIC_HELP, LABELS


def render(task, key):
    current = (task or {}).get("model_parameters", {})
    defaults = ModelParameters.model_validate(current).model_dump()
    with st.expander("模型与参数"):
        models = st.multiselect(
            "计算模型",
            MODEL_IDS,
            default=(task or {}).get("models", ["statistical"]),
            format_func=lambda m: MODEL_LABELS[m],
            key=key + "_models",
        )
        changes = {}
        for model in models:
            st.caption(METRIC_HELP[model])
            if model == "statistical":
                continue
            with st.expander(MODEL_LABELS[model] + "参数"):
                params = {}
                for field, value in defaults[model].items():
                    label, help_ = LABELS[field]
                    widget = key + model + field
                    if field == "isolated_node_policy":
                        continue
                    if field in ["sc_normalization", "search", "metric"]:
                        options = {
                            "sc_normalization": ["none", "max"],
                            "search": ["bayesian_ei", "grid"],
                            "metric": ["low_sqrt_r2", "low_r2"],
                        }[field]
                        params[field] = st.selectbox(
                            label,
                            options,
                            index=options.index(value),
                            help=help_,
                            key=widget,
                        )
                    elif isinstance(value, list):
                        raw = st.text_input(
                            label, ", ".join(map(str, value)), help=help_, key=widget
                        )
                        try:
                            params[field] = [float(v.strip()) for v in raw.split(",")]
                        except ValueError:
                            st.error(label + "应为逗号分隔数值。")
                    else:
                        params[field] = st.number_input(
                            label,
                            value=value,
                            step=1 if isinstance(value, int) else 0.01,
                            help=help_,
                            key=widget,
                        )
                changes[model] = params
                if model == "biophysical":
                    st.caption(
                        f"上限：每被试{params.get('evaluations',20)*params.get('replicates',1)}次仿真。先用少量候选验收，正式研究需预先固定搜索规则。"
                    )
        valid = bool(models)
        try:
            ModelParameters.model_validate(changes)
        except ValidationError as exc:
            valid = False
            for err in exc.errors():
                st.error(" / ".join(map(str, err["loc"])) + "：" + err["msg"])
        apply = st.button(
            "应用并生成待确认方案", disabled=not valid, key=key + "_apply"
        )
    return models, changes, apply
