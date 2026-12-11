"""Descriptive result facts across the full run, never a new scientific analysis."""

import math
import statistics

from services import analysis
from services.security import DomainError


def _valid(value):
    return (
        value.get("accepted", True)
        and isinstance(value.get("value"), (int, float))
        and math.isfinite(value["value"])
    )


def describe_results(ctx, run_id, subject_id=None, subject_ids=None, query=None):
    job = analysis.get_run(ctx, run_id)
    if job["kind"] != "analysis":
        raise DomainError("WRONG_OPERATION_KIND", "请选择分析任务。", 422)
    if not job["result_ref"]:
        return {
            "run_id": run_id,
            "status": job["status"],
            "ready": False,
            "error": job.get("error"),
        }
    result = ctx.object("result", job["result_ref"])
    plan = ctx.object("plan", job["plan_id"])
    dataset = ctx.object("dataset", plan["dataset_id"])
    all_records = result.get("results", [])
    bio = result.get("biophysical", [])
    wanted = set(subject_ids or ([subject_id] if subject_id else []))
    if wanted:
        found = {r["subject_id"] for r in all_records + bio}
        if wanted - found:
            raise DomainError("NOT_FOUND", "该任务没有此被试结果。", 404)
        all_records = [r for r in all_records if r["subject_id"] in wanted]
        bio = [r for r in bio if r["subject_id"] in wanted]
    import re

    requested_nodes = []
    roi_ids = re.findall(
        r"(?:ROI|节点|脑区)\s*[:=：]?\s*([A-Za-z0-9_.-]+)", query or "", re.I
    )
    for i in re.findall(r"第(\d+)个(?:节点|脑区)", query or ""):
        if 1 <= int(i) <= len(dataset["atlas"]):
            roi_ids.append(dataset["atlas"][int(i) - 1]["roi_id"])
    if roi_ids:
        available = {n["roi_id"] for r in all_records for n in r.get("nodes", [])}
        if set(roi_ids) - available:
            raise DomainError(
                "ROI_NOT_FOUND", "指定ROI编号不在当前结果中，请核对ROI清单。", 422
            )
        requested_nodes = [
            dict(
                subject_id=r["subject_id"],
                model_id=r.get("model_id", "statistical"),
                metric=r.get("metric", "signed_spearman_rho"),
                **n,
            )
            for r in all_records
            for n in r.get("nodes", [])
            if n["roi_id"] in roi_ids
        ]
    from services.model_presentation import METRIC_HELP

    groups = {}
    for model in dict.fromkeys(r.get("model_id", "statistical") for r in all_records):
        records = [r for r in all_records if r.get("model_id", "statistical") == model]
        group = summarize_records(records)
        group.update(
            model_id=model,
            metric=records[0].get("metric", "signed_spearman_rho"),
            meaning=METRIC_HELP[model],
        )
        groups[model] = group
    # Cross-model scalars are deliberately undefined; never average rho/R²/overlap.
    summary = (
        next(iter(groups.values()))
        if len(groups) == 1
        else {
            "record_count": len(all_records),
            "unique_subject_count": len({r["subject_id"] for r in all_records + bio}),
            "valid_global_count": sum(g["valid_global_count"] for g in groups.values()),
            "global_mean": None,
            "global_min": None,
            "global_max": None,
            "network_ranking": [],
            "pair_comparison": None,
            "subjects": [],
            "subjects_shown": 0,
        }
    )
    return dict(
        summary,
        ready=True,
        run_id=run_id,
        status=job["status"],
        completed_at=job["ended"],
        dataset_name=dataset["name"],
        adapter_version=plan["adapter_version"],
        parameters=plan["parameters"],
        model_parameters=plan.get("model_parameters", {}),
        scope="registered_run_descriptive_only",
        total_run_records=len(result.get("results", [])),
        subject_filter=sorted(wanted) if wanted else None,
        requested_nodes=requested_nodes[:40],
        requested_node_count=len(requested_nodes),
        model_summaries=groups,
        biophysical=[
            {
                k: r[k]
                for k in [
                    "subject_id",
                    "session_id",
                    "run_label",
                    "best_g",
                    "best_loss",
                    "valid_candidates",
                    "protocol",
                ]
                if k in r
            }
            for r in bio
        ],
        failures=result.get("failures", []),
        limitations=[
            "描述性结果，不能据此提供显著性、诊断或健康优劣结论。",
            "不同模型指标不可直接求均值或比较大小。",
            "拟合R²为样本内结果，不代表泛化性能。",
        ],
    )


def summarize_records(records):
    values = [r["global"]["value"] for r in records if _valid(r["global"])]
    subjects = []
    network_values = {}
    for r in records:
        usable = [(n, v["value"]) for n, v in r["networks"].items() if _valid(v)]
        for n, v in usable:
            network_values.setdefault(n, []).append(v)
        subjects.append(
            {
                "subject_id": r["subject_id"],
                "session_id": r.get("session_id", ""),
                "run_label": r.get("run_label", ""),
                "global": r["global"],
                "networks": r["networks"],
                "highest_network": max(usable, key=lambda x: x[1]) if usable else None,
                "lowest_network": min(usable, key=lambda x: x[1]) if usable else None,
                "highest_nodes": sorted(
                    (
                        {
                            "roi_id": n["roi_id"],
                            "network_id": n["network_id"],
                            "value": n["value"],
                        }
                        for n in r.get("nodes", [])
                        if n.get("valid") and n.get("value") is not None
                    ),
                    key=lambda x: x["value"],
                    reverse=True,
                )[:3],
                "lowest_nodes": sorted(
                    (
                        {
                            "roi_id": n["roi_id"],
                            "network_id": n["network_id"],
                            "value": n["value"],
                        }
                        for n in r.get("nodes", [])
                        if n.get("valid") and n.get("value") is not None
                    ),
                    key=lambda x: x["value"],
                )[:3],
            }
        )
    ranking = sorted(
        (
            {
                "network": n,
                "mean": statistics.mean(v),
                "min": min(v),
                "max": max(v),
                "n_valid": len(v),
            }
            for n, v in network_values.items()
        ),
        key=lambda x: x["mean"],
        reverse=True,
    )
    pair = None
    if len(records) == 2 and len(values) == 2:
        high, low = sorted(subjects, key=lambda r: r["global"]["value"], reverse=True)
        pair = {
            "higher": high["subject_id"]
            + ("/" + high["session_id"] if high["session_id"] else "")
            + ("/" + high["run_label"] if high["run_label"] else ""),
            "lower": low["subject_id"]
            + ("/" + low["session_id"] if low["session_id"] else "")
            + ("/" + low["run_label"] if low["run_label"] else ""),
            "absolute_difference": high["global"]["value"] - low["global"]["value"],
            "network_differences": [
                {
                    "network": n,
                    "higher_subject_minus_lower_subject": v["value"]
                    - low["networks"][n]["value"],
                }
                for n, v in high["networks"].items()
                if _valid(v) and n in low["networks"] and _valid(low["networks"][n])
            ],
        }
    return {
        "record_count": len(records),
        "unique_subject_count": len({r["subject_id"] for r in records}),
        "valid_global_count": len(values),
        "global_mean": statistics.mean(values) if values else None,
        "global_min": min(values) if values else None,
        "global_max": max(values) if values else None,
        "network_ranking": ranking,
        "pair_comparison": pair,
        "subjects": subjects,
        "subjects_shown": len(subjects),
    }


def narrate_analysis(value):
    """Useful fallback, clearly marked by the caller as local descriptive analysis."""
    if not value.get("ready"):
        return "任务尚未发布结果，请等待后台计算。"
    if value.get("requested_nodes"):
        lines = ["指定节点的已发布结果："]
        for n in value["requested_nodes"][:12]:
            lines.append(
                f"- {n['subject_id']} / {n['model_id']} / ROI {n['roi_id']}："
                + (
                    f"{n['value']:.6f}"
                    if n["value"] is not None
                    else "缺失（" + str(n.get("missing_reason")) + "）"
                )
            )
        if value.get("requested_node_count", 0) > 12:
            lines.append("其余值请下载完整nodes.csv。")
        return "\n\n".join(lines)
    groups = value.get("model_summaries", {})
    if len(groups) > 1 or value.get("biophysical"):
        from services.model_presentation import MODEL_LABELS

        sections = []
        for model, group in groups.items():
            sections.append(
                "**"
                + MODEL_LABELS[model]
                + "**（"
                + group["meaning"]
                + "）\n\n"
                + narrate_analysis(dict(group, ready=True))
            )
        for r in value.get("biophysical", []):
            sections.append(
                f"**生物物理 · {r['subject_id']}**：最优G={r['best_g']:.6f}，拟合损失={r['best_loss']:.6f}，有效候选{r['valid_candidates']}个。这是FastDMF仿真拟合，不是节点SFC。"
            )
        if value.get("failures"):
            sections.append(
                f"另有{len(value['failures'])}项模型计算失败，请查看结果页诊断。"
            )
        return "\n\n".join(sections) or "尚无有效结果。"
    lines = [
        f"本次有{value['record_count']}条记录，{value['valid_global_count']}条全脑SFC满足覆盖要求。"
    ]
    for s in value["subjects"][:20]:
        g = s["global"]
        number = f"{g['value']:.6f}" if _valid(g) else "缺失或未达覆盖要求"
        line = f"- **{s['subject_id']}**：全脑SFC **{number}**；有效节点{g['n_valid_nodes']}/{g['n_total_nodes']}。"
        if s["highest_network"]:
            high, low = s["highest_network"], s["lowest_network"]
            line += f" 最高网络为{high[0]}（{high[1]:.6f}），最低为{low[0]}（{low[1]:.6f}）。"
        lines.append(line)
    if value["record_count"] > 20:
        lines.append("以上展示前20条；汇总覆盖全部记录，全部被试数值见下方结果表。")
    if value["global_mean"] is not None:
        lines.append(
            f"全脑SFC的记录均值为 **{value['global_mean']:.6f}**，范围{value['global_min']:.6f}～{value['global_max']:.6f}。这是被试结果汇总，不是重新计算节点耦合。"
        )
    if value.get("pair_comparison"):
        p = value["pair_comparison"]
        text = f"{p['higher']}比{p['lower']}高 **{p['absolute_difference']:.6f}**。"
        if p["network_differences"]:
            d = max(
                p["network_differences"],
                key=lambda r: abs(r["higher_subject_minus_lower_subject"]),
            )
            text += f"网络差异绝对值最大为{d['network']}（前者减后者={d['higher_subject_minus_lower_subject']:.6f}）。"
        lines.append(text + "这只是两条记录的描述性差异，不能据此声称存在统计显著性。")
    if value["network_ranking"]:
        r = value["network_ranking"][0]
        lines.append(
            f"按当前记录均值排序，{r['network']}网络最高（{r['mean']:.6f}；有效记录{r['n_valid']}条）。"
        )
    lines.append("这些数值须按当前模型的指标含义解释；不能直接解释为更健康或更异常。")
    return "\n\n".join(lines)
