"""Durable conversational analysis workflow. No credentials/matrices in task state.

The model selects an AnalysisDecision; this service enforces the scientific DAG.
Human approval is a separate authenticated request, never an LLM tool.
"""

import asyncio
import json
import re
import time

from schemas.contracts import AnalysisDecision, StatisticalParameters
from schemas.model_parameters import ModelParameters, MODEL_IDS
from services import analysis
from services.presentation import (
    inspection_tables,
    parameter_rows,
    narrate_context,
    task_context,
    format_time,
)
from services.security import DomainError
from storage.database import canonical, digest, uid

DEFAULT_PARAMETERS = StatisticalParameters(
    vector_axis="column",
    retain_zero_sc_edges=True,
    sc_threshold=0.0,
    sc_normalization="none",
    min_global_valid_fraction=1.0,
    min_network_valid_fraction=1.0,
).model_dump()

STAGES = {
    "idle": "尚未开始",
    "needs_dataset": "等待选择数据集",
    "inspecting": "等待矩阵检查",
    "qc_blocked": "数据存在阻断问题",
    "planning": "正在准备方案",
    "awaiting_approval": "等待你确认方案",
    "submitting": "正在提交",
    "outcome_unknown": "提交结果待核对",
    "queued": "已排队",
    "running": "正在计算",
    "completed": "已完成",
    "partial": "已完成，部分指标未达覆盖门槛",
    "failed": "执行失败",
    "cancelled": "已取消",
    "blocked": "已阻断",
    "discarded": "草稿已撤回",
    "needs_capability": "所选模型尚未接入",
    "awaiting_parameters": "等待补充模型参数或坐标",
    "awaiting_statistics": "需要补充统计信息",
}


def offline_decision(message, task=None, context=None, previous_statistics=None):
    """Narrow explicit commands for offline acceptance, not a pretend language model."""
    if re.search(r"(导出|下载|打包).{0,12}(结果|计算|数据包)", message):
        return AnalysisDecision(action="export_results")
    from agent.language import is_statistics, stats_decision, model_edit

    if is_statistics(message, previous_statistics, context):
        return stats_decision(message, context, previous_statistics)
    edit = model_edit(message, task)
    if edit:
        return edit
    task = task or {}
    text = message.strip()
    if any(x in text for x in ["撤回方案", "放弃方案", "取消草稿"]):
        return AnalysisDecision(action="discard")
    if any(x in text for x in ["重新分析", "新建分析", "新一批", "再算一次"]):
        action = "new_analysis"
    elif any(x in text for x in ["检查矩阵", "检查数据", "检查这批", "检查一下"]):
        action = "inspect"
    elif any(
        x in text
        for x in [
            "继续",
            "进度",
            "完成了吗",
            "状态",
            "刷新任务",
            "在做什么",
            "在计算什么",
            "在干什么",
            "当前步骤",
        ]
    ):
        action = "status"
    elif any(x in text for x in ["结果", "全脑值", "网络值"]):
        action = "results"
    elif any(x in text for x in ["诊断", "报错", "失败原因"]):
        action = "diagnostics"
    elif any(
        x in text
        for x in [
            "开始计算",
            "运行",
            "执行分析",
            "帮我分析",
            "做统计",
            "生成方案",
            "准备方案",
            "计算SFC",
        ]
    ) or re.search(r"(?:生成|准备|创建).{0,12}方案", text):
        action = "prepare"
    else:
        action = "method"
    patch = {}
    # Questions about a setting do not change it. An imperative must be explicit.
    command = bool(
        re.search(
            r"(?:设为|设置|改为|改成|调整|使用|按默认|采用|保留零|不保留零|去掉零)",
            text,
        )
    )
    if command and not any(
        w in text
        for w in ["为什么", "什么区别", "会怎样", "是什么意思", "是否", "吗", "？", "?"]
    ):
        match = re.search(
            r"(?:SC|sc)?\s*阈值\s*(?:设为|设置为|改为|改成|=|：|为)?\s*(-?\d+(?:\.\d+)?)",
            text,
        )
        if match:
            patch["sc_threshold"] = float(match.group(1))
        if any(w in text for w in ["不保留零", "去掉零", "零SC不参与", "零 SC 不参与"]):
            patch["retain_zero_sc_edges"] = False
        elif any(w in text for w in ["保留零", "零SC参与", "零 SC 参与"]):
            patch["retain_zero_sc_edges"] = True
        if "不归一化" in text:
            patch["sc_normalization"] = "none"
        elif "max归一化" in text or "最大值归一化" in text:
            patch["sc_normalization"] = "max"
        if "列向量" in text:
            patch["vector_axis"] = "column"
        elif "行向量" in text:
            patch["vector_axis"] = "row"
        for label, field in [
            ("全脑", "min_global_valid_fraction"),
            ("网络", "min_network_valid_fraction"),
        ]:
            m = re.search(
                label
                + r"(?:最低)?(?:有效比例|覆盖率)\s*(?:设为|设置为|改为|改成|为)?\s*(\d+(?:\.\d+)?)\s*(%|％)?",
                text,
            )
            if m:
                patch[field] = float(m.group(1)) / (100 if m.group(2) else 1)
        if "按默认" in text:
            patch = {
                k: v
                for k, v in DEFAULT_PARAMETERS.items()
                if k
                in [
                    "vector_axis",
                    "retain_zero_sc_edges",
                    "sc_threshold",
                    "sc_normalization",
                    "min_global_valid_fraction",
                    "min_network_valid_fraction",
                ]
            }
    if patch:
        action = "modify"
    requested = (
        [
            name
            for label, name in [
                ("通信模型", "communication"),
                ("图谐波", "graph_harmonic"),
                ("多层", "multilayer"),
                ("生物物理", "biophysical"),
            ]
            if label in text
        ]
        if action in ["prepare", "new_analysis"]
        else []
    )
    if "全部模型" in text or "五个模型" in text:
        requested = [
            "statistical",
            "communication",
            "graph_harmonic",
            "multilayer",
            "biophysical",
        ]
    return AnalysisDecision(
        action=action, parameters=patch, requested_models=requested, goal=text[:500]
    )


class TaskWorkflow:
    def __init__(self, db, gateway):
        self.db, self.gateway = db, gateway

    def load(self, ctx, thread_id):
        ctx.require("read")
        with self.db.connect() as c:
            row = c.execute(
                "SELECT * FROM agent_tasks WHERE thread_id=?", (thread_id,)
            ).fetchone()
        if not row:
            return None
        if row["project_id"] != ctx.project_id or row["actor_id"] != ctx.user_id:
            raise DomainError("THREAD_FORBIDDEN", "任务会话不属于当前主体和项目。", 403)
        return json.loads(row["state"])

    def save(self, ctx, state):
        ctx.require("read")
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT * FROM agent_tasks WHERE thread_id=?", (state["thread_id"],)
            ).fetchone()
            if row and (
                row["project_id"] != ctx.project_id or row["actor_id"] != ctx.user_id
            ):
                c.rollback()
                raise DomainError("THREAD_FORBIDDEN", "不能覆盖其他主体的任务。", 403)
            revision = (row["revision"] if row else 0) + 1
            state.update(revision=revision, updated=time.time())
            c.execute(
                "INSERT INTO agent_tasks VALUES(?,?,?,?,?,?) ON CONFLICT(thread_id) DO UPDATE SET state=excluded.state,revision=excluded.revision,updated=excluded.updated",
                (
                    state["thread_id"],
                    ctx.project_id,
                    ctx.user_id,
                    canonical(state),
                    revision,
                    state["updated"],
                ),
            )
            c.commit()
        ctx.db.event(
            ctx,
            "task.state",
            "checkpoint",
            {
                "thread_id": state["thread_id"],
                "revision": revision,
                "stage": state["stage"],
                "dataset_id": state.get("dataset_id"),
                "plan_id": state.get("plan_id"),
                "run_id": state.get("run_id"),
            },
        )
        return state

    def call(self, ctx, name, arguments, state):
        state["next_tool"] = name
        self.save(ctx, state)
        return asyncio.run(self.gateway.call(ctx, name, arguments, timeout=20))

    def new(self, thread_id):
        return {
            "thread_id": thread_id,
            "stage": "idle",
            "dataset_id": None,
            "parameters": dict(DEFAULT_PARAMETERS),
            "parameter_sources": {},
            "goal": "",
            "missing_parameters": [],
            "plan_id": None,
            "plan_hash": None,
            "plan_nonce": uid(),
            "approval_status": "not_requested",
            "run_id": None,
            "inspection_job_id": None,
            "inspection_id": None,
            "artifacts": [],
            "error": None,
            "next_tool": None,
            "prepare_requested": False,
            "models": ["statistical"],
            "model_parameters": ModelParameters().model_dump(),
        }

    def invalidate(self, state):
        if state.get("run_id"):
            state.setdefault("previous_run_ids", []).append(state["run_id"])
        state.update(
            plan_id=None,
            plan_hash=None,
            plan_nonce=uid(),
            approval_status="not_requested",
            run_id=None,
            artifacts=[],
            preview=None,
            error=None,
        )

    def select_dataset(self, ctx, state, selected):
        if selected == "":
            selected = None
            if state.get("dataset_id"):
                self.invalidate(state)
                state.update(
                    dataset_id=None,
                    inspection_job_id=None,
                    inspection_id=None,
                    inspection_summary=None,
                    stage="needs_dataset",
                )
        if selected is None:
            selected = state.get("dataset_id")
        if not selected:
            candidates = ctx.db.list("dataset", ctx.project_id)
            if len(candidates) == 1:
                selected = candidates[0]["id"]
            else:
                state.update(stage="needs_dataset", missing_parameters=["dataset_id"])
                state["dataset_choices"] = [
                    {"id": d["id"], "name": d["name"]} for d in candidates
                ]
                return False
        d = self.call(ctx, "get_dataset", {"dataset_id": selected}, state)
        if state.get("dataset_id") != selected or state.get("dataset_hash") not in [
            None,
            d["dataset_hash"],
        ]:
            self.invalidate(state)
            state.update(
                inspection_job_id=None, inspection_id=None, inspection_summary=None
            )
        state.update(
            dataset_id=selected,
            dataset_hash=d["dataset_hash"],
            dataset=d,
            missing_parameters=[],
        )
        return True

    def compact_inspection(self, report):
        rows, issues = inspection_tables(report)
        locations = []
        for r in report.get("records", []):
            for kind, m in r.get("matrices", {}).items():
                if m.get("nonfinite_locations_1based"):
                    locations.append(
                        {
                            "subject_id": r["subject_id"],
                            "matrix": kind.upper(),
                            "count": len(m["nonfinite_locations_1based"]),
                            "locations_1based": m["nonfinite_locations_1based"][:8],
                        }
                    )
        return {
            "passed": report["passed"],
            "record_count": len(rows),
            "passed_count": sum(r["passed"] for r in report.get("records", [])),
            "issue_count": len(issues),
            "issues": issues[:20],
            "nonfinite": locations[:20],
            "rows": rows[:20],
            "rows_shown": min(20, len(rows)),
            "all_subject_ids": list(
                dict.fromkeys(r["subject_id"] for r in report.get("records", []))
            ),
            "details_in_inspection_id": report["id"],
        }

    def inspect(self, ctx, state):
        ctx.require("dataset:write")
        if not state.get("inspection_job_id"):
            job = self.call(
                ctx, "inspect_dataset", {"dataset_id": state["dataset_id"]}, state
            )
            state["inspection_job_id"] = job["id"]
            self.save(ctx, state)
        job = self.call(
            ctx, "get_operation_status", {"run_id": state["inspection_job_id"]}, state
        )
        state["inspection_status"] = job["status"]
        if job["status"] in ["queued", "running"]:
            state.update(stage="inspecting", next_tool="get_operation_status")
            return False
        if job["status"] not in ["completed", "blocked"] or not job.get("result_ref"):
            state.update(
                stage="failed",
                error=job.get("error")
                or {
                    "code": "INSPECTION_FAILED",
                    "message": "矩阵检查未完成，请查看检查任务日志。",
                },
            )
            return False
        report = self.call(
            ctx, "get_inspection", {"object_id": state["inspection_job_id"]}, state
        )
        state.update(
            inspection_id=report["id"],
            inspection_summary=self.compact_inspection(report),
        )
        if not report["passed"]:
            state.update(stage="qc_blocked", next_tool=None)
            return False
        return True

    def prepare(self, ctx, state):
        from agent.plan_executor import PlanExecutor

        executor = PlanExecutor(self)
        if not state.get("execution"):
            executor.start(ctx, state)
        executor.run(ctx, state)

    def approve(self, ctx, state, confirmation):
        ctx.require("plan:write")
        ctx.require("run:write")
        if confirmation.plan_id != state.get(
            "plan_id"
        ) or confirmation.expected_plan_hash != state.get("plan_hash"):
            raise DomainError(
                "STALE_APPROVAL",
                "方案已修改或切换，旧确认失效。请阅读当前方案后重新确认。",
            )
        if state["stage"] not in [
            "awaiting_approval",
            "submitting",
            "outcome_unknown",
            "queued",
            "running",
            "completed",
            "partial",
            "failed",
        ]:
            raise DomainError("APPROVAL_NOT_READY", "当前没有可确认执行的方案。")
        p = ctx.object("plan", state["plan_id"])
        d = ctx.object("dataset", state["dataset_id"])
        if (
            p["plan_hash"] != state["plan_hash"]
            or d["dataset_hash"] != p["expected_dataset_hash"]
        ):
            raise DomainError(
                "INPUT_CHANGED", "方案或数据版本已改变，必须重新生成方案。"
            )
        from computation.registry import bundle_version

        if (
            p["adapter_version"] != bundle_version(p["models"])
            or p["runtime_hash"] != analysis.runtime_fingerprint()
        ):
            raise DomainError(
                "RUNTIME_CHANGED", "计算代码或运行环境已改变，请重新生成并确认方案。"
            )
        # Only this server entry receives the authenticated human request. No model
        # tool exposes this operation, and prompt text alone is never approval.
        analysis.confirm_plan(ctx, p["id"], p["plan_hash"])
        approval_id = digest(
            ["agent_approval", state["thread_id"], p["plan_hash"], ctx.user_id]
        )
        ctx.db.put(
            "agent_approval",
            ctx.project_id,
            {
                "thread_id": state["thread_id"],
                "actor_id": ctx.user_id,
                "plan_id": p["id"],
                "plan_hash": p["plan_hash"],
                "approved_at": time.time(),
                "source": "authenticated_confirmation_endpoint",
            },
            approval_id,
        )
        ctx.db.event(
            ctx,
            "task.approval",
            "confirmed",
            {
                "approval_id": approval_id,
                "plan_id": p["id"],
                "plan_hash": p["plan_hash"],
            },
        )
        state.update(
            approval_status="approved",
            approval_id=approval_id,
            idempotency_key="agent:" + digest([state["thread_id"], p["plan_hash"]]),
        )
        if not state.get("run_id"):
            state["stage"] = "submitting"
            self.save(ctx, state)
            self.submit(ctx, state)
        else:
            self.reconcile(ctx, state)

    def submit(self, ctx, state):
        approval = ctx.object("agent_approval", state.get("approval_id", ""))
        if (
            approval["actor_id"] != ctx.user_id
            or approval["plan_hash"] != state["plan_hash"]
            or approval["thread_id"] != state["thread_id"]
        ):
            raise DomainError(
                "PLAN_NOT_CONFIRMED", "未找到与当前会话和方案一致的人工确认。"
            )
        job = self.call(
            ctx,
            "submit_run",
            {
                "plan_id": state["plan_id"],
                "expected_plan_hash": state["plan_hash"],
                "idempotency_key": state["idempotency_key"],
            },
            state,
        )
        state.update(
            run_id=job["id"], stage=job["status"], next_tool="get_operation_status"
        )

    def reconcile(self, ctx, state):
        if state.get("execution"):
            from agent.plan_executor import PlanExecutor

            PlanExecutor(self).run(ctx, state)
            return
        if state["stage"] in [
            "awaiting_approval",
            "discarded",
            "needs_capability",
            "qc_blocked",
            "blocked",
        ] and not state.get("run_id"):
            return
        if (
            not state.get("run_id")
            and state.get("idempotency_key")
            and state.get("approval_status") == "approved"
        ):
            found = self.call(
                ctx,
                "get_submission_status",
                {"idempotency_key": state["idempotency_key"]},
                state,
            )
            if found["recorded"]:
                state["run_id"] = found["job"]["id"]
            else:
                # Explicit resume, first reconciled; same persisted key makes a
                # delayed original commit and this request converge to one job.
                self.submit(ctx, state)
        if state.get("run_id"):
            job = self.call(
                ctx, "get_operation_status", {"run_id": state["run_id"]}, state
            )
            state.update(
                stage=job["status"],
                error=job.get("error"),
                completed_at=job.get("ended"),
            )
            if job["status"] in ["completed", "partial"]:
                value = self.call(
                    ctx, "get_results", {"run_id": state["run_id"]}, state
                )
                state["artifacts"] = list(value.get("files", {}))
                state["result_context"] = task_context(ctx, state["run_id"])
                state["next_tool"] = None
            else:
                state["next_tool"] = (
                    "get_operation_status"
                    if job["status"] in ["queued", "running"]
                    else None
                )
        elif state.get("inspection_job_id"):
            if state.get("prepare_requested"):
                self.prepare(ctx, state)
            else:
                if self.inspect(ctx, state):
                    state.update(stage="idle", next_tool=None)
        elif state.get("dataset_id") and state["stage"] == "outcome_unknown":
            # The inspection may have committed before its operation ID was saved.
            # queue_inspection deduplicates by project/dataset/content hash.
            if state.get("prepare_requested"):
                self.prepare(ctx, state)
            elif self.inspect(ctx, state):
                state.update(stage="idle", next_tool=None)

    def advance(
        self,
        ctx,
        thread_id,
        decision,
        dataset_id=None,
        confirmation=None,
        metadata_id=None,
    ):
        state = self.load(ctx, thread_id) or self.new(thread_id)
        if metadata_id is not None:
            state["metadata_id"] = metadata_id
        state.setdefault("models", ["statistical"])
        state.setdefault("model_parameters", ModelParameters().model_dump())
        decision = AnalysisDecision.model_validate(decision)
        try:
            if confirmation is not None:
                self.approve(ctx, state, confirmation)
                if state.get("execution"):
                    from agent.plan_executor import PlanExecutor

                    PlanExecutor(self).run(ctx, state)
            elif decision.action == "discard":
                ctx.require("plan:write")
                if state.get("run_id"):
                    raise DomainError(
                        "RUN_ALREADY_SUBMITTED",
                        "任务已提交，撤回草稿不会取消后台计算。请在任务与结果中查看或明确取消该任务。",
                    )
                self.invalidate(state)
                state.update(stage="discarded", prepare_requested=False)
            elif decision.action in ["inspect", "prepare", "modify", "new_analysis"]:
                # The role check happens before making or changing a task draft.
                ctx.require(
                    "dataset:write" if decision.action == "inspect" else "plan:write"
                )
                if not self.select_dataset(ctx, state, dataset_id):
                    self.save(ctx, state)
                    return state
                unsupported = [
                    m for m in decision.requested_models if m not in MODEL_IDS
                ]
                if unsupported:
                    state.update(
                        stage="needs_capability", unsupported_models=unsupported
                    )
                else:
                    state.pop("unsupported_models", None)
                    changed = decision.parameters.model_dump(exclude_none=True)
                    models = decision.requested_models or state["models"]
                    patch = (
                        decision.model_parameters.model_dump(exclude_unset=True)
                        if decision.model_parameters
                        else {}
                    )
                    if (
                        any(state["parameters"].get(k) != v for k, v in changed.items())
                        or any(
                            state["model_parameters"].get(m, {}).get(k) != v
                            for m, values in patch.items()
                            for k, v in values.items()
                        )
                        or models != state["models"]
                        or decision.action == "new_analysis"
                        or (state.get("error") or {}).get("code")
                        in [
                            "RUNTIME_CHANGED",
                            "INPUT_CHANGED",
                            "WORKSPACE_PLAN_CHANGED",
                            "EXECUTION_STOPPED",
                        ]
                    ):
                        self.invalidate(state)
                    elif state.get("plan_id") or state.get("run_id"):
                        self.reconcile(ctx, state) if state.get("run_id") else None
                        self.save(ctx, state)
                        return state
                    state["models"] = models
                    for name, values in patch.items():
                        state["model_parameters"][name].update(values)
                    state["model_parameters"] = ModelParameters.model_validate(
                        state["model_parameters"]
                    ).model_dump()
                    state["parameters"] = StatisticalParameters.model_validate(
                        dict(state["parameters"], **changed)
                    ).model_dump()
                    state["parameter_sources"].update(
                        {k: "本轮用户需求" for k in changed}
                    )
                    if decision.goal:
                        state["goal"] = decision.goal
                    if decision.action == "new_analysis":
                        from services.identity import create
                        from services import workspace

                        session = create(
                            ctx, ctx.object("dataset", state["dataset_id"]), new=True
                        )
                        current = workspace.get(ctx)
                        if current.get("dataset_id") == state["dataset_id"]:
                            current["analysis_session_id"] = session["id"]
                            ctx.db.put(
                                "workspace",
                                ctx.project_id,
                                current,
                                workspace.identifier(ctx),
                            )
                    state["prepare_requested"] = decision.action != "inspect"
                    if state["prepare_requested"]:
                        from agent.plan_executor import PlanExecutor

                        PlanExecutor(self).start(
                            ctx,
                            state,
                            [s.model_dump() for s in decision.execution_steps],
                            (
                                decision.statistics.model_dump()
                                if decision.statistics
                                else None
                            ),
                        )
                        self.prepare(ctx, state)
                    elif self.inspect(ctx, state):
                        state.update(stage="idle", next_tool=None)
            elif decision.action in ["status", "results", "diagnostics"]:
                self.reconcile(ctx, state)
            state["error"] = (
                None
                if state["stage"]
                not in [
                    "failed",
                    "blocked",
                    "outcome_unknown",
                    "awaiting_parameters",
                    "qc_blocked",
                    "awaiting_statistics",
                ]
                else state.get("error")
            )
        except DomainError as exc:
            if exc.status in [401, 403] or exc.code == "STALE_APPROVAL":
                raise
            state["error"] = {"code": exc.code, "message": exc.message}
            if exc.code in [
                "XYZ_REQUIRED",
                "BIO_TR_REQUIRED",
                "NATIVE_BUILD_REQUIRED",
                "HARMONIC_MODES_INVALID",
                "COMMUNICATION_SAMPLE_SIZE",
                "BIO_SSIM_WINDOW",
            ]:
                state.update(
                    stage="awaiting_parameters",
                    missing_parameters=exc.details.get("missing", [exc.code]),
                    approval_status="not_requested",
                )
                return self.save(ctx, state)
            if exc.code == "OUTCOME_UNKNOWN":
                state["stage"] = "outcome_unknown"
            elif exc.code in [
                "QC_BLOCKED",
                "PREPROCESS_EMPTY_GRAPH",
                "SC_POLICY_REQUIRES_REIMPORT",
                "INPUT_CHANGED",
                "RUNTIME_CHANGED",
            ]:
                state.update(stage="blocked", approval_status="invalidated")
            else:
                # Do not erase the pending tool/reference: a later explicit resume
                # can reconcile a committed operation after transient failure.
                state["last_failed_tool"] = state.get("next_tool")
        return self.save(ctx, state)

    def public(self, state):
        if not state:
            return None
        value = {
            k: v
            for k, v in state.items()
            if k not in ["approval_id", "idempotency_key", "plan_nonce"]
        }
        value["stage_label"] = STAGES.get(state["stage"], state["stage"])
        if state["stage"] == "awaiting_parameters":
            value["stage_label"] = {
                "XYZ_REQUIRED": "通信模型缺少有效空间坐标",
                "BIO_TR_REQUIRED": "生物物理模型尚未设置 TR",
                "NATIVE_BUILD_REQUIRED": "生物物理模型尚未编译",
                "COMMUNICATION_SAMPLE_SIZE": "通信模型节点数量不足",
                "HARMONIC_MODES_INVALID": "图谐波模式参数需要调整",
                "BIO_SSIM_WINDOW": "生物物理 SSIM 窗口需要调整",
            }.get((state.get("error") or {}).get("code"), value["stage_label"])
        value["parameter_rows"] = parameter_rows(state["parameters"])
        from services.model_presentation import model_parameter_rows

        value["model_parameter_rows"] = model_parameter_rows(
            state.get("models", ["statistical"]), state.get("model_parameters", {})
        )
        return value

    def narrative(self, state):
        if not state:
            return "当前还没有对话分析任务。上传并选择数据集后，可以说：帮我按默认规则做统计耦合分析。"
        if state.get("execution"):
            d = state.get("dataset", {})
            lines = [
                f"{d.get('record_count',0)} 名被试 · {d.get('node_count',0)}个脑区 · {len(state['models'])} 个模型。"
            ]
            stage = state["stage"]
            if stage == "inspecting":
                lines.append("正在检查全部配对，完成后自动推进计划。")
            elif stage == "awaiting_approval":
                lines.append(
                    "完整计划已就绪，计算尚未执行。确认方案后将按所选模型计算并核对结果。"
                )
            elif stage in ["queued", "running"]:
                lines.append("已提交计算，当前模型和被试见运行动态。")
            elif stage in ["completed", "partial"]:
                lines.append(
                    "计算与结果整理完成。"
                    if stage == "completed"
                    else "已生成部分结果，请核对失败项和覆盖。"
                )
                for r in (
                    state.get("result_context", {})
                    .get("result_summary", {})
                    .get("records", [])[:3]
                ):
                    v = r["global"]["value"]
                    lines.append(
                        r["subject_id"]
                        + "：全脑SFC="
                        + (f"{v:.6f}" if v is not None else "覆盖不足")
                    )
                lines.append("可查看完整结果、解读或进入统计分析。")
            elif stage == "awaiting_parameters":
                lines.append(
                    "请补充模型配置："
                    + (state.get("error") or {}).get(
                        "message", "、".join(state.get("missing_parameters", []))
                    )
                )
            elif stage == "outcome_unknown":
                lines.append("操作返回中断，已保留执行状态，将按同一标识核对后接续。")
            elif stage == "qc_blocked":
                lines.append("检查存在阻断项，请修正数据；不自动填补。")
                for loc in (state.get("inspection_summary") or {}).get("nonfinite", [])[
                    :4
                ]:
                    lines.append(
                        loc["subject_id"]
                        + " / "
                        + loc["matrix"]
                        + "："
                        + "、".join(
                            f"第{r}行第{c}列" for r, c in loc["locations_1based"]
                        )
                    )
            elif state.get("error"):
                lines.append(state["error"]["message"])
            return "\n\n".join(lines)
        d = state.get("dataset", {})
        lines = []
        if d:
            lines.append(
                f"数据集：{d['name']}；{d['record_count']}条配对记录、{d['node_count']}个脑区、{len(d['network_ids'])}个网络；FC声明为{d['fc_representation']}。"
            )
        lines.append("当前进度：" + STAGES.get(state["stage"], state["stage"]) + "。")
        q = state.get("inspection_summary")
        if q:
            lines.append(
                f"矩阵检查：{q['passed_count']}/{q['record_count']}条记录通过，共{q['issue_count']}条问题/提示。ROI检查依据上传时的顺序声明，不能证明文件中脑区身份。"
            )
            for issue in q["issues"][:3]:
                lines.append(
                    f"- {issue['被试']} / {issue['对象']}：{issue['问题']}；建议：{issue['建议']}"
                )
            for loc in q["nonfinite"][:8]:
                positions = "、".join(
                    f"第{r}行第{c}列" for r, c in loc["locations_1based"]
                )
                lines.append(
                    f"- {loc['subject_id']} 的 {loc['matrix']} 有{loc['count']}个非有限值，位置（从1开始）：{positions}。请核对上游计算，不自动填补。"
                )
        if state["stage"] == "needs_dataset":
            lines.append(
                "请先在对话上方选择已上传的数据集；多个数据集时我不会擅自选择。准备方案后还需要你确认，才会提交计算。"
            )
        elif state["stage"] == "inspecting":
            lines.append(
                "检查已交给后台Worker。完成后可点击“刷新并继续”，网页也会在打开此会话时自动接续；目前未提交分析计算。"
            )
        elif state["stage"] == "awaiting_approval":
            lines.append(
                "方案已生成，尚未执行。所选模型："
                + "、".join(state.get("models", ["statistical"]))
                + "；负FC置零、SC均值对称化，各模型参数见确认卡片。"
            )
            p = state.get("preview") or {}
            lines.append(
                f"处理预览：{p.get('sc_asymmetric_records', 0)}条记录的SC需对称化；{p.get('negative_fc_edges_to_zero', 0)}条FC负边将置零（每对连接计一次）；处理后孤立节点合计{p.get('isolated_nodes_after', 0)}个，常量FC连接向量合计{p.get('constant_fc_profiles_after', 0)}个。原始矩阵不被覆盖。"
            )
            lines.append("阅读下方方案后点击“确认并计算”；也可在对话中修改参数。")
        elif state["stage"] in ["completed", "partial"]:
            lines.append("完成时间：" + format_time(state.get("completed_at")) + "。")
            summary = state.get("result_context", {}).get("result_summary", {})
            lines.extend(
                r["subject_id"]
                + "：全脑SFC="
                + (
                    f"{r['global']['value']:.6f}"
                    if r["global"]["value"] is not None
                    else "缺失"
                )
                for r in summary.get("records", [])[:3]
            )
            lines.append("可以继续问我分析结果，或到结果页下载。")
        elif state["stage"] == "awaiting_parameters":
            lines.append(
                "需补充："
                + "、".join(state.get("missing_parameters", []))
                + "。请查看上方相应模型的设置；坐标保存后会自动切换到新数据版本，再生成方案。"
            )
        elif state["stage"] == "needs_capability":
            lines.append(
                "请求含未知模型，请选择统计、通信、图谐波、多层或生物物理模型。"
            )
        elif state["stage"] == "outcome_unknown":
            lines.append(
                "工具调用超时，暂不能断言该操作未落库。下次继续时先核对持久状态：检查使用数据版本、草稿使用稳定批次标识、分析提交使用幂等键，再安全接续。不要另建任务盲目重发。"
            )
        elif state["stage"] == "qc_blocked":
            lines.append(
                "存在阻断问题，未生成可执行方案。请按上述定位修正源数据并重新登记；不会自动替换NaN、删除被试或修改脑区顺序。"
            )
        if state.get("run_id"):
            lines.append("分析任务 run_id：" + state["run_id"])
        if state.get("error"):
            lines.append(
                "需要处理："
                + state["error"]["message"]
                + "（"
                + state["error"]["code"]
                + "）。"
            )
        return "\n\n".join(lines)
