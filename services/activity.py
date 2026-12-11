"""A single observable activity feed for planning, agents, numerical work and diagnostics."""

import json, time
from services.security import DomainError
from services.model_presentation import MODEL_LABELS
from services.presentation import format_time

PHASES = {
    "task_planner": "Planner 正在制定完整计划",
    "task_replanner": "Planner 正在根据执行结果重规划",
    "qc_agent": "QC 正在核对检查报告",
    "reviewer_agent": "Reviewer 正在复核",
    "result_interpreter": "Reporter 正在解读结果",
    "statistics_interpreter": "Reporter 正在整理统计解释",
    "document_translation": "Reporter 正在翻译文献",
    "answer": "正在整理回答",
}


def get(ctx, session_id=None):
    from services import workspace
    from services.identity import active, for_run

    ctx.require("read")
    ws = workspace.summary(ctx)
    session = ctx.object("analysis_session", session_id) if session_id else active(ctx)
    if (
        session
        and session["actor_id"] != ctx.user_id
        and ctx.db.role(ctx.project_id, ctx.user_id) != "owner"
    ):
        raise DomainError("FORBIDDEN", "无权查看该分析的协作记录。", 403)
    sid = session["id"] if session else None
    with ctx.db.connect() as c:
        jobs = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC",
                (ctx.project_id,),
            ).fetchall()
        ]
    related = []
    for job in jobs:
        if job["kind"] not in ["analysis", "inspection"]:
            continue
        s = for_run(ctx, job)
        if s and s["id"] == sid:
            related.append(job)
    traces = {j["trace_id"] for j in related}
    requests = [
        r
        for r in ctx.db.list("assistant_request", ctx.project_id)
        if r["actor_id"] == ctx.user_id
        and (r.get("session_id") == sid if sid else not r.get("session_id"))
    ]
    traces.update(r["trace_id"] for r in requests)
    events = [
        e
        for e in ctx.db.events(ctx.project_id)
        if e["data"].get("analysis_session_id") == sid
        and sid
        or e["trace_id"] in traces
    ]
    rows = []
    open_spans = {}
    for e in events:
        stage = e["stage"]
        data = e["data"]
        title = None
        if stage == "execution.step":
            from schemas.execution import STEP_LABELS

            title = data.get("title") or STEP_LABELS.get(data.get("step"))
        elif stage == "llm.call":
            title = PHASES.get(data.get("phase"), "模型正在处理请求")
        elif stage.startswith("model."):
            m = stage.split(".", 1)[1]
            title = MODEL_LABELS.get(m, m) + (
                " · " + str(data["subject_id"]) if data.get("subject_id") else ""
            )
        elif stage == "simulation.trial":
            title = f"生物物理仿真 · G={data.get('g','—')}"
        elif stage == "planner.replan":
            title = "已修订剩余计划，保留完成的步骤"
        elif stage in ["agent.qc", "agent.reviewer"]:
            title = ("QC" if stage == "agent.qc" else "Reviewer") + " 复核"
        elif stage == "assistant.request":
            title = "已接收对话任务"
        if not title:
            continue
        if e["event"] == "started":
            open_spans[e["span_id"]] = title
        elif e["event"] in ["finished", "failed", "blocked", "waiting"]:
            open_spans.pop(e["span_id"], None)
        if e["event"] not in [
            "started",
            "finished",
            "failed",
            "blocked",
            "waiting",
            "queued",
        ]:
            continue
        rows.append(
            {
                "时间": format_time(e["created"]),
                "活动": title,
                "状态": {
                    "started": "进行中",
                    "finished": "完成",
                    "failed": "失败",
                    "blocked": "需处理",
                    "waiting": "等待",
                    "queued": "排队",
                }[e["event"]],
                "说明": data.get("summary")
                or data.get("message")
                or data.get("code")
                or (data.get("observation") or {}).get("message", ""),
            }
        )
    current_request = next(
        (r for r in reversed(requests) if r["status"] in ["queued", "running"]), None
    )
    job = next((j for j in related if j["kind"] == "analysis"), None) or next(
        iter(related), None
    )
    progress = None
    current = next(reversed(open_spans.values()), None) if open_spans else None
    if job and job["kind"] == "analysis":
        plan = ctx.object("plan", job["plan_id"])
        d = ctx.object("dataset", plan["dataset_id"])
        total = len(d["records"]) * len(plan["models"])
        cp = json.loads(job["checkpoint"]) if job.get("checkpoint") else {}
        done = len(cp.get("completed", cp.get("results", [])))
        if job["status"] in ["completed", "partial"]:
            done = total
        progress = {
            "completed": done,
            "total": total,
            "fraction": min(1, done / max(1, total)),
            "status": job["status"],
            "worker_alive": job["status"] == "running"
            and (job.get("lease_until") or 0) > time.time(),
        }
    tid = ws.get("thread_id") if ws.get("analysis_session_id") == sid else None
    task = None
    if tid:
        with ctx.db.connect() as c:
            row = c.execute(
                "SELECT state FROM agent_tasks WHERE thread_id=? AND actor_id=? AND project_id=?",
                (tid, ctx.user_id, ctx.project_id),
            ).fetchone()
        if row:
            task = json.loads(row["state"])
    if current_request and not current:
        current = (
            "任务已排队" if current_request["status"] == "queued" else "Agent 正在处理"
        )
    if not current and task:
        current = {
            "awaiting_approval": "计划已就绪，等待确认计算",
            "awaiting_parameters": "需要补充模型配置",
            "qc_blocked": "检查未通过，请处理数据",
            "completed": "计算与结果整理完成",
            "partial": "结果已生成，部分项需核对",
        }.get(task["stage"])
    return {
        "analysis_session_id": sid,
        "display_id": session["display_id"] if session else None,
        "current": current or "等待下一步操作",
        "progress": progress,
        "events": rows[-16:],
        "busy": bool(current_request or job and job["status"] in ["queued", "running"]),
        "active_request_id": current_request["id"] if current_request else None,
        "execution": (task or {}).get("execution"),
        "task": task,
        "recent_requests": [
            {k: r.get(k) for k in ["id", "status", "thread_id", "error"]}
            for r in requests[-5:]
        ],
    }
