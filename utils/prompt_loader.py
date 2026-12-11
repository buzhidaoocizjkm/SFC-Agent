"""Keeps the original Demo's prompt-loader responsibility."""

from pathlib import Path


def load_system_prompts():
    return (Path(__file__).resolve().parents[1] / "prompts/sfc_agent.txt").read_text(
        encoding="utf-8"
    )


def load_report_prompts():
    return (
        load_system_prompts()
        + "\n"
        + (
            Path(__file__).resolve().parents[1] / "prompts/result_analysis.txt"
        ).read_text(encoding="utf-8")
    )


def load_planner_prompts():
    return (Path(__file__).resolve().parents[1] / "prompts/task_planner.txt").read_text(
        encoding="utf-8"
    )


def load_rag_prompts():
    return load_system_prompts() + "\n知识问答须引用项目授权来源；证据不足时明确说明。"
