"""Bounded offline commands plus typed hints for the configured Planner."""

import copy, re
from schemas.contracts import AnalysisDecision
from schemas.statistics import StatisticsRequest

ALIASES = {
    "statistical": ["统计模型", "statistical"],
    "communication": ["通信模型", "communication"],
    "graph_harmonic": ["图谐波", "图协波", "graph_harmonic"],
    "multilayer": ["多层", "multilayer"],
    "biophysical": ["生物物理", "FastDMF", "biophysical"],
}


def mentioned_models(text):
    return [
        model
        for model, labels in ALIASES.items()
        if any(label.lower() in text.lower() for label in labels)
    ]


def is_statistics(text, previous=None, context=None):
    if any(
        t in text
        for t in ["是什么", "什么意思", "如何做", "怎么做", "介绍", "原理", "含义"]
    ):
        return False
    if (
        previous
        and context
        and re.search("用|选择|改为|变量|列", text)
        and any(
            c.lower() in text.lower()
            for c in context.get("metadata_columns", [])
            if c not in ["subject_id", "session_id", "run_label"]
        )
    ):
        return True
    return bool(
        re.search(
            r"描述性统计|统计分析|标准差|中位数|[tT]\s*检验|[tT]-?test|相关分析|相关性检验|两组.{0,8}(比较|差异)|组间.{0,8}(比较|检验)|与.{0,30}(年龄|量表|score|BIS|BDI|SAS).{0,10}相关",
            text,
            re.I,
        )
        or (
            previous
            and any(
                t in text
                for t in [
                    "改为Spearman",
                    "改用Spearman",
                    "改为Pearson",
                    "改用置换",
                    "改为置换",
                    "改用渐近",
                ]
            )
        )
    )


def stats_decision(text, context=None, previous=None):
    context = context or {}
    old = copy.deepcopy(previous or {})
    value = (
        StatisticsRequest.model_validate(old).model_dump()
        if old
        else StatisticsRequest().model_dump()
    )
    if re.search("描述性|均值|标准差|中位数", text):
        value["operation"] = "descriptive"
    elif re.search("配对", text):
        value["operation"] = "paired_t"
    elif re.search("相关|spearman|pearson", text, re.I):
        value["operation"] = "pearson" if "pearson" in text.lower() else "spearman"
    elif re.search("组|t检验|t-test", text, re.I):
        value["operation"] = "independent_t"
    if value["operation"] not in ["spearman", "pearson"]:
        value["p_method"] = "asymptotic"
    if re.search("网络|子网", text):
        value["level"] = "network"
        value["targets"] = None
    elif re.search("节点|脑区|ROI", text, re.I):
        value["level"] = "node"
        value["targets"] = None
    elif "全脑" in text:
        value["level"] = "global"
        value["targets"] = None
    models = mentioned_models(text)
    if any(t in text for t in ["所有模型", "各个模型", "分别统计所有", "全部模型"]):
        models = context.get("models", [])
    if models:
        value["models"] = models
    if value["models"] is None and len(context.get("models", [])) == 1:
        value["models"] = context["models"]
    columns = context.get("metadata_columns", [])
    matches = [
        c
        for c in columns
        if c.lower() in text.lower()
        and c not in ["subject_id", "session_id", "run_label"]
    ]
    if value["operation"] == "independent_t":
        if len(matches) == 1:
            value["group_column"] = matches[0]
        elif "group" not in columns and "分组" in columns:
            value["group_column"] = "分组"
        value["equal_var"] = "welch" not in text.lower()
    elif value["operation"] in ["spearman", "pearson"]:
        if len(matches) == 1:
            value["score_column"] = matches[0]
        elif "年龄" in text and "age" in columns:
            value["score_column"] = "age"
        elif not value["score_column"]:
            m = re.search(r"(?:与|和)\s*([A-Za-z][A-Za-z0-9_]*)", text)
            if m:
                value["score_column"] = m.group(1)
    if "不校正" in text or "未校正" in text:
        value["correction"] = "none"
    elif "FDR" in text.upper() or "BH" in text.upper():
        value["correction"] = "fdr_bh"
    if "置换" in text:
        value["p_method"] = "permutation"
    elif "渐近" in text:
        value["p_method"] = "asymptotic"
    m = re.search(r"置换\s*(\d+)\s*次", text)
    if m:
        value["permutations"] = int(m.group(1))
    if any(
        t in text for t in ["控制年龄", "控制性别", "协变量", "多元回归", "混合效应"]
    ):
        value["covariates"] = ["requested_adjustment"]
    if value["level"] == "network":
        targets = [
            n
            for n in context.get("networks", [])
            if re.search(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", text, re.I)
        ]
        if targets:
            value["targets"] = targets
    elif value["level"] == "node":
        m = re.search(r"ROI\s*[:=]?\s*([A-Za-z0-9_.-]+)", text, re.I)
        if m:
            value["targets"] = [m.group(1)]
    if value["operation"] == "paired_t":
        m = re.search(r"(?:任务|run_id)\s*[:=：]?\s*([a-f0-9]{32})", text)
        if m:
            value["comparison_run_id"] = m.group(1)
    return AnalysisDecision(
        action="statistics",
        statistics=StatisticsRequest.model_validate(value),
        goal=text[:500],
    )


def model_edit(text, task=None):
    if any(
        t in text
        for t in [
            "吗",
            "？",
            "?",
            "什么意思",
            "如何",
            "怎么",
            "为什么",
            "会怎样",
            "是否",
            "能否",
        ]
    ):
        return None
    explicit = bool(
        re.search("设置|改为|改成|改用|只用|采用|使用|选择|设为|设成", text)
    )
    if not explicit:
        return None
    models = mentioned_models(text)
    settings = {}
    for model, key, pattern in [
        ("graph_harmonic", "low_mode_end", r"KL\s*(?:改为|设为|=|为|：)?\s*(\d+)"),
        (
            "communication",
            "n_pcs",
            r"(?:PCA(?:成分数)?|主成分数)\s*(?:改为|设为|=|为|：)?\s*(\d+)",
        ),
        ("biophysical", "tr", r"TR\s*(?:改为|设为|=|为|：)?\s*(\d+(?:\.\d+)?)"),
        (
            "biophysical",
            "nb_steps",
            r"(?:仿真步数|步数)\s*(?:改为|设为|=|为|：)?\s*(\d+)",
        ),
        (
            "biophysical",
            "evaluations",
            r"(?:G候选次数|候选次数)\s*(?:改为|设为|=|为|：)?\s*(\d+)",
        ),
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            settings.setdefault(model, {})[key] = (
                float(m.group(1)) if key == "tr" else int(m.group(1))
            )
    if len(models) == 1 and models[0] != "statistical":
        m = re.search(
            r"(SC|FC)?阈值\s*(?:改为|设为|=|为|：)?\s*(\d+(?:\.\d+)?)", text, re.I
        )
        if m:
            settings.setdefault(models[0], {})[
                (
                    "fc_threshold"
                    if (m.group(1) or "").upper() == "FC" and models[0] == "multilayer"
                    else "sc_threshold"
                )
            ] = float(m.group(2))
    if not models and not settings:
        return None
    common = {}
    if models == ["statistical"]:
        m = re.search(
            r"(?:SC)?阈值\s*(?:改为|设为|=|为|：)?\s*(\d+(?:\.\d+)?)", text, re.I
        )
        if m:
            common["sc_threshold"] = float(m.group(1))
    choose = bool(
        re.search(
            r"(只用|改用|选择|选用|使用|采用).{0,12}(模型|多层|图谐波|图协波|FastDMF)",
            text,
            re.I,
        )
    )
    if (settings or common) and task and not choose:
        models = []
    return AnalysisDecision(
        action="modify",
        parameters=common,
        requested_models=models,
        model_parameters=settings or None,
        goal=text[:500],
    )
