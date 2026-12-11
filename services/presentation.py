"""Deterministic, source-linked explanations; scientific values come from stored results."""

import numpy as np
import re

STATUS = {
    "queued": "等待执行",
    "running": "正在执行",
    "completed": "已完成",
    "partial": "部分结果未达覆盖要求",
    "failed": "执行失败",
    "blocked": "检查未通过",
    "cancel_requested": "正在取消",
    "cancelled": "已取消",
}
PARAMS = {
    "sc_symmetrization": (
        "SC均值对称化",
        "按原统计脚本计算(SC+SC.T)/2，使用副本，不覆盖原始矩阵。",
    ),
    "vector_axis": (
        "节点连接方向",
        "column表示取每个节点的列，去掉自身连接；非对称SC中行列含义不同。",
    ),
    "retain_zero_sc_edges": (
        "零SC连接参与相关",
        "保留时，SC为0的连接仍与对应FC配对；关闭时只使用处理后SC>0的连接。",
    ),
    "sc_threshold": (
        "SC绝对阈值",
        "低于阈值的SC置0；阈值越高可能产生更多孤立节点。先阈值、后归一化。",
    ),
    "sc_normalization": (
        "SC归一化",
        "none不处理，max除以SC最大值；不改变排序时Spearman通常不变。",
    ),
    "min_global_valid_fraction": (
        "全脑最低有效比例",
        "低于该比例时全脑值不被接受，不会补零或伪造有效节点。",
    ),
    "min_network_valid_fraction": (
        "网络最低有效比例",
        "每个网络单独检查；不足时该网络值为空。",
    ),
}


def parameter_rows(p):
    rows = []
    for key, (name, help_) in PARAMS.items():
        v = p.get(key)
        if key.endswith("fraction") and v is not None:
            v = f"{v:.0%}"
        elif key == "retain_zero_sc_edges":
            v = "参与" if v else "不参与"
        elif key == "vector_axis":
            v = {"column": "列向量", "row": "行向量"}.get(v, v)
        if key == "sc_normalization":
            v = {"none": "不归一化", "max": "除以SC最大值"}.get(v, v)
        if key == "sc_symmetrization":
            v = "均值对称化" if v == "mean" else "旧方案未声明；请创建新版方案"
        rows.append(
            {
                "设置": name,
                "本次选择": "尚未设置" if v is None else str(v),
                "影响": help_,
            }
        )
    return rows


def inspection_tables(report):
    rows = []
    issues = []
    for r in report.get("records", []):
        matrices = r.get("matrices", {})
        row = {"被试": r["subject_id"], "结论": "通过" if r["passed"] else "需处理"}
        row.update(
            {"SC文件": r.get("sc_filename", ""), "FC文件": r.get("fc_filename", "")}
        )
        for kind in ("sc", "fc"):
            m = matrices.get(kind, {})
            s = m.get("summary", {})
            row[kind.upper() + "维度"] = " × ".join(map(str, m.get("shape", [])))
            row[kind.upper() + "非有限值"] = len(
                m.get("nonfinite_locations_1based", [])
            )
            row[kind.upper() + "最大不对称差"] = s.get("max_absolute_asymmetry")
        row["FC负连接比例"] = (
            matrices.get("fc", {}).get("summary", {}).get("negative_fraction_raw")
        )
        rows.append(row)
        for f in r.get("findings", []):
            mod = next(
                (k.upper() for k, m in matrices.items() if f in m.get("findings", [])),
                "配对",
            )
            issues.append(
                {
                    "被试": r["subject_id"],
                    "对象": mod,
                    "程度": "阻断" if f.get("blocks_numeric_qc") else "提示",
                    "问题": f.get("confirmed_finding", f["code"]),
                    "建议": "；".join(f.get("recommended_actions", [])),
                    "问题代码": f["code"],
                }
            )
    return rows, issues


def result_tables(result, subject_id=None, include_nodes=True):
    global_rows = []
    net_rows = []
    nodes = []
    for r in result.get("results", []):
        base = {
            "模型": r.get("model_id", "statistical"),
            "指标": r.get("metric", "signed_spearman_rho"),
            "被试": r["subject_id"],
            "时点": r.get("session_id", ""),
            "run": r.get("run_label", ""),
        }
        g = r["global"]
        global_rows.append(
            dict(
                base,
                SFC=g["value"],
                有效节点=g["n_valid_nodes"],
                总节点=g["n_total_nodes"],
                覆盖率=g["coverage"],
                通过=g["accepted"],
            )
        )
        for k, v in r["networks"].items():
            net_rows.append(
                dict(
                    base,
                    网络=k,
                    SFC=v["value"],
                    有效节点=v["n_valid_nodes"],
                    总节点=v["n_total_nodes"],
                    覆盖率=v["coverage"],
                    通过=v["accepted"],
                )
            )
        if include_nodes and (subject_id is None or subject_id == r["subject_id"]):
            for n in r["nodes"]:
                nodes.append(
                    dict(
                        base,
                        ROI=n["roi_id"],
                        网络=n["network_id"],
                        SFC=n["value"],
                        有效=n["valid"],
                        缺失原因=n["missing_reason"] or "",
                        参与连接数=n["n_pairs"],
                    )
                )
    return global_rows, net_rows, nodes


def summarize_result(result):
    records = result.get("results", [])
    models = set(r.get("model_id", "statistical") for r in records)
    if len(models) > 1:
        return {
            "record_count": len(records),
            "valid_global_count": sum(
                r["global"].get("accepted", True) for r in records
            ),
            "mean_subject_global": None,
            "min_subject_global": None,
            "max_subject_global": None,
            "records": [
                {
                    "subject_id": r["subject_id"],
                    "model_id": r.get("model_id", "statistical"),
                    "global": r["global"],
                    "networks": r["networks"],
                }
                for r in records[:5]
            ],
            "records_shown": min(5, len(records)),
            "biophysical": result.get("biophysical", []),
            "node_values_omitted": True,
        }
    valid = [r["global"]["value"] for r in records if r["global"]["value"] is not None]
    return {
        "record_count": len(records),
        "valid_global_count": len(valid),
        "mean_subject_global": float(np.mean(valid)) if valid else None,
        "min_subject_global": min(valid) if valid else None,
        "max_subject_global": max(valid) if valid else None,
        "records": [
            {
                "subject_id": r["subject_id"],
                "global": r["global"],
                "networks": r["networks"],
            }
            for r in records[:5]
        ],
        "records_shown": min(5, len(records)),
        "node_values_omitted": True,
        "biophysical": result.get("biophysical", []),
    }


def task_context(ctx, run_id, query=""):
    if not run_id:
        return {}
    from services.analysis import get_run

    job = get_run(ctx, run_id)
    context = {
        "run_id": run_id,
        "display_id": job.get("display_id", run_id),
        "status": job["status"],
        "kind": job["kind"],
        "error": job.get("error"),
        "created": job.get("created"),
        "started": job.get("started"),
        "ended": job.get("ended"),
    }
    if job.get("plan_id"):
        plan = ctx.object("plan", job["plan_id"])
        d = ctx.object("dataset", plan["dataset_id"])
        context.update(
            adapter_version=plan.get("adapter_version", "旧版本未记录"),
            batch_name=plan.get("batch_name", ""),
            parameters=plan["parameters"],
            models=plan.get("models", ["statistical"]),
            model_parameters=plan.get("model_parameters", {}),
            dataset_name=d["name"],
            nodes=len(d["atlas"]),
            subject_count=len(d["records"]),
            fc_representation=d["fc_representation"],
            sc_structure=d.get("sc_structure", "undirected"),
        )
    if job.get("result_ref") and job["kind"] == "analysis":
        result = ctx.object("result", job["result_ref"])
        catalog = list(
            dict.fromkeys(
                r["subject_id"]
                for r in result["results"] + result.get("biophysical", [])
            )
        )
        context["available_subjects"] = catalog
        selected = [
            sid
            for sid in catalog
            if re.search(
                r"(?<![A-Za-z0-9_.-])" + re.escape(sid) + r"(?![A-Za-z0-9_.-])", query
            )
        ]
        if len(selected) == 1:
            context["selected_subject"] = selected[0]
            result = dict(
                result,
                results=[
                    r for r in result["results"] if r["subject_id"] == selected[0]
                ],
            )
        elif len(selected) > 1:
            context["selected_subjects"] = selected
        context["result_summary"] = summarize_result(result)
    return context


def narrate_context(context):
    if not context:
        return "尚未关联分析任务。请在聊天上方选择任务，或从任务与结果点击“带此任务去聊天”。"
    text = f"当前分析：{context.get('display_id',context['run_id'])}\n\n状态：{STATUS.get(context['status'],context['status'])}。"
    if context.get("parameters"):
        text += f"数据集：{context['dataset_name']}；{context['subject_count']}条配对记录，{context['nodes']}个节点。\n\n所选模型：{"、".join(context.get("models",["statistical"]))}；负FC置零，SC均值对称化。"
        text += (
            "\n\n算法版本："
            + context.get("adapter_version", "未记录")
            + "；SC处理："
            + (
                "均值对称化"
                if context["parameters"].get("sc_symmetrization") == "mean"
                else "历史版本未声明对称化"
            )
            + "。"
        )
        text += "\n\nSC数据声明：" + (
            "有向/非对称权重；请核对上游方法依据。"
            if context.get("sc_structure") == "directed"
            else "无向网络。"
        )
    if context.get("error"):
        text += "\n\n失败原因：" + context["error"].get(
            "message", context["error"].get("code", "需查看诊断记录")
        )
    summary = context.get("result_summary")
    if summary:
        text += f"\n\n结果已登记：{summary['record_count']}条记录，其中{summary['valid_global_count']}条全脑值满足覆盖门槛。"
        for r in summary["records"]:
            v = r["global"]["value"]
            value = "缺失（覆盖不足）" if v is None else f"{v:.6f}"
            text += f"\n- {r['subject_id']} / {r.get('model_id','statistical')}：全脑SFC={value}；有效节点{r['global']['n_valid_nodes']}/{r['global']['n_total_nodes']}。"
            text += (
                "\n  网络SFC："
                + "；".join(
                    k
                    + "="
                    + ("覆盖不足/缺失" if v["value"] is None else f"{v['value']:.6f}")
                    for k, v in r["networks"].items()
                )
                + "。"
            )
        for r in summary.get("biophysical", [])[:5]:
            text += f"\n- {r['subject_id']}：生物物理最优G={r['best_g']:.6f}，拟合损失={r['best_loss']:.6f}。"
        if summary["record_count"] > summary["records_shown"]:
            text += "\n仅展示前5条；其余记录和完整节点值请在任务结果下载。"
    elif context["status"] in ("queued", "running"):
        text += "\n\n尚未发布计算结果；请等待Worker，不会用预期值代替真实输出。"
    return text


def format_time(epoch, missing="尚未发生"):
    if epoch is None:
        return missing
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.fromtimestamp(epoch, ZoneInfo("Asia/Shanghai")).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def timeline_rows(events):
    """Use recorded durations or span start/end; never render an unexplained None."""
    starts = {}
    for e in events:
        if e["event"] == "started":
            starts[(e["span_id"], e["stage"])] = e["created"]
    rows = []
    for e in events:
        value = e["data"].get("duration_ms")
        if value is None and e["event"] in ("finished", "failed", "blocked"):
            start = starts.get((e["span_id"], e["stage"]))
            if start is not None:
                value = max(0, (e["created"] - start) * 1000)
        duration = (
            f"{value:.1f}"
            if value is not None
            else ("开始事件" if e["event"] == "started" else "无对应计时记录")
        )
        rows.append(
            {
                "时间": format_time(e["created"]),
                "步骤代码": e["stage"],
                "事件代码": e["event"],
                "耗时毫秒": duration,
                "说明": e["data"].get("code")
                or e["data"].get("exception")
                or (
                    "任务事实已关联"
                    if e["stage"] == "context.assemble"
                    else "无异常说明"
                ),
            }
        )
    return rows
