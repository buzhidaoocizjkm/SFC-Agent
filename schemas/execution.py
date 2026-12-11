"""A complete domain plan. No model-provided code, approval or arbitrary tools."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

STEP_ORDER = (
    "data",
    "inspect",
    "validate",
    "preview",
    "plan",
    "confirm",
    "compute",
    "verify",
    "report",
    "statistics",
)
STEP_LABELS = dict(
    zip(
        STEP_ORDER,
        (
            "确认数据",
            "检查全部矩阵",
            "核对模型条件",
            "预览处理",
            "生成计算方案",
            "确认方案",
            "逐模型计算",
            "核对结果覆盖",
            "整理结果",
            "统计分析",
        ),
    )
)


class ExecutionStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: Literal[
        "data",
        "inspect",
        "validate",
        "preview",
        "plan",
        "confirm",
        "compute",
        "verify",
        "report",
        "statistics",
    ]
    title: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=1, max_length=300)
    depends_on: list[str] = Field(default_factory=list, max_length=10)
    success_condition: str = Field(min_length=1, max_length=300)


class ReplanDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    strategy: Literal[
        "retry_step",
        "wait_for_input",
        "retry_failed_models",
        "stop",
    ]
    reason: str = Field(min_length=1, max_length=500)
    remaining_steps: list[ExecutionStep] = Field(default_factory=list, max_length=10)
    user_message: str = Field(min_length=1, max_length=500)


def default_steps():
    conditions = [
        "完整被试、ROI和数据版本已绑定",
        "所有登记记录均有检查结论且无阻断",
        "所选模型的坐标、TR和环境条件满足",
        "所有记录均有处理预览",
        "版本化方案已保存且参数可审核",
        "认证用户已确认当前方案哈希",
        "每名被试每个模型均有成功或失败记录",
        "已发布结果与输入及所选模型覆盖一致",
        "按模型整理实际指标与限制",
        "明确请求的统计报告已生成；未请求时保留后续入口",
    ]
    return [
        ExecutionStep(
            key=k,
            title=STEP_LABELS[k],
            purpose=STEP_LABELS[k],
            depends_on=[STEP_ORDER[i - 1]] if i else [],
            success_condition=conditions[i],
        )
        for i, k in enumerate(STEP_ORDER)
    ]


def validate_steps(steps):
    if not steps:
        return [s.model_dump() for s in default_steps()]
    rows = [ExecutionStep.model_validate(s) for s in steps]
    if [s.key for s in rows] != list(STEP_ORDER):
        raise ValueError(
            "完整计划必须包含所有领域步骤，并遵循数据、检查、确认、计算、统计的依赖顺序"
        )
    for i, s in enumerate(rows):
        if i and STEP_ORDER[i - 1] not in s.depends_on:
            raise ValueError("计划不能跳过前置步骤")
        if any(d not in STEP_ORDER[:i] for d in s.depends_on):
            raise ValueError("计划存在无效或循环依赖")
    return [s.model_dump() for s in rows]
