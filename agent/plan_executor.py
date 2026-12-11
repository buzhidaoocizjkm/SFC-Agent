"""Persisted Plan-and-Execute: complete plans, dependency checks, observations and replanning."""

import json, time
from schemas.execution import validate_steps, STEP_ORDER
from services.security import DomainError
from storage.database import digest


class PlanExecutor:
    def __init__(self, workflow):
        self.w = workflow

    def start(self, ctx, state, steps=None, statistics=None):
        spec = digest(
            [
                state["dataset_id"],
                state.get("dataset_hash"),
                state["models"],
                state["parameters"],
                state["model_parameters"],
                state["plan_nonce"],
            ]
        )
        old = state.get("execution")
        from services.identity import active, create

        session = active(ctx)
        if not session or session["dataset_id"] != state["dataset_id"]:
            session = create(ctx, ctx.object("dataset", state["dataset_id"]))
        if (
            old
            and old.get("run_id")
            and old["spec_hash"] != spec
            and session["id"] == state.get("analysis_session_id")
        ):
            session = create(ctx, ctx.object("dataset", state["dataset_id"]), new=True)
            from services import workspace

            current = workspace.get(ctx)
            if current.get("dataset_id") == state["dataset_id"]:
                current["analysis_session_id"] = session["id"]
                ctx.db.put(
                    "workspace", ctx.project_id, current, workspace.identifier(ctx)
                )
        state.update(
            analysis_session_id=session["id"], display_id=session["display_id"]
        )
        ctx.session_id = session["id"]
        if old and old["spec_hash"] == spec:
            if statistics:
                old["statistics_request"] = statistics
            return
        rows = validate_steps(steps or [])
        keep = (
            {
                s["key"]: s
                for s in (old or {}).get("steps", [])
                if s["key"] in ["data", "inspect"] and s["status"] == "completed"
            }
            if old and old.get("dataset_hash") == state.get("dataset_hash")
            else {}
        )
        revision = (old or {}).get("revision", 0) + 1
        state["execution"] = {
            "spec_hash": spec,
            "dataset_hash": state.get("dataset_hash"),
            "revision": revision,
            "goal": state.get("goal"),
            "planner_source": "configured_model" if steps else "domain_template",
            "steps": [
                dict(
                    r,
                    status=keep.get(r["key"], {}).get("status", "pending"),
                    attempts=0,
                    observation=keep.get(r["key"], {}).get("observation"),
                )
                for r in rows
            ],
            "replans": list((old or {}).get("replans", [])),
            "statistics_request": statistics,
            "created": time.time(),
        }
        ctx.db.event(
            ctx,
            "planner.plan",
            "finished",
            {
                "revision": revision,
                "step_count": len(rows),
                "goal": state.get("goal"),
                "thread_id": state["thread_id"],
            },
        )
        self.w.save(ctx, state)

    def run(self, ctx, state):
        execution = state["execution"]
        if execution.get("stopped"):
            return
        for step in execution["steps"]:
            if step["status"] in ["completed", "skipped"]:
                continue
            if any(
                next(s for s in execution["steps"] if s["key"] == d)["status"]
                not in ["completed", "skipped"]
                for d in step["depends_on"]
            ):
                return
            step.update(
                status="running",
                started=step.get("started") or time.time(),
                attempts=step["attempts"] + 1,
            )
            execution["current_step"] = step["key"]
            self.w.save(ctx, state)
            span = ctx.db.event(
                ctx,
                "execution.step",
                "started",
                {
                    "step": step["key"],
                    "title": step["title"],
                    "thread_id": state["thread_id"],
                },
            )
            try:
                done, observation = self.execute(ctx, state, step["key"])
                step.update(
                    status=(
                        (
                            "skipped"
                            if observation.get("status") == "available_on_request"
                            else "completed"
                        )
                        if done
                        else "waiting"
                    ),
                    observation=observation,
                    updated=time.time(),
                )
                ctx.db.event(
                    ctx,
                    "execution.step",
                    "finished" if done else "waiting",
                    {
                        "step": step["key"],
                        "title": step["title"],
                        "observation": observation,
                        "thread_id": state["thread_id"],
                    },
                    span,
                )
                self.w.save(ctx, state)
                if not done:
                    return
            except DomainError as exc:
                observation = {
                    "code": exc.code,
                    "message": exc.message,
                    "status": exc.status,
                    "step": step["key"],
                }
                step.update(status="blocked", observation=observation)
                # Close this attempt before replanning or returning to a worker;
                # otherwise a recovered error looks perpetually active in the UI.
                ctx.db.event(
                    ctx,
                    "execution.step",
                    "blocked",
                    dict(
                        observation, title=step["title"], thread_id=state["thread_id"]
                    ),
                    span,
                )
                recovery = digest(
                    [
                        step["key"],
                        exc.code,
                        state["parameters"],
                        state["model_parameters"],
                    ]
                )
                repeated = sum(
                    r["observation_hash"] == recovery for r in execution["replans"]
                )
                if repeated < 2:
                    from agent.agents.planner import PlannerAgent

                    decision, source = PlannerAgent().replan(ctx, state, observation)
                    if decision.remaining_steps:
                        pending = [
                            s["key"]
                            for s in execution["steps"]
                            if s["status"] not in ["completed", "skipped"]
                        ]
                        if [s.key for s in decision.remaining_steps] != pending:
                            decision.strategy = "wait_for_input"
                            decision.user_message = (
                                "重规划未满足剩余步骤依赖，请核对当前配置后继续。"
                            )
                        else:
                            updates = {
                                s.key: s.model_dump() for s in decision.remaining_steps
                            }
                            try:
                                # Replanning must preserve the full dependency graph,
                                # including the authenticated confirmation gate.
                                fields = (
                                    "key",
                                    "title",
                                    "purpose",
                                    "depends_on",
                                    "success_condition",
                                )
                                proposed = validate_steps(
                                    [
                                        updates.get(s["key"], {k: s[k] for k in fields})
                                        for s in execution["steps"]
                                    ]
                                )
                            except ValueError:
                                decision.strategy = "wait_for_input"
                                decision.user_message = (
                                    "重规划包含无效依赖，请核对当前配置后继续。"
                                )
                            else:
                                for target, updated in zip(
                                    execution["steps"], proposed
                                ):
                                    if target["key"] in pending:
                                        target.update(updated)
                    execution["revision"] += 1
                    execution["replans"].append(
                        {
                            "observation_hash": recovery,
                            "reason": decision.reason,
                            "strategy": decision.strategy,
                            "source": source,
                            "revision": execution["revision"],
                            "created": time.time(),
                            "preserved_steps": [
                                s["key"]
                                for s in execution["steps"]
                                if s["status"] == "completed"
                            ],
                        }
                    )
                    ctx.db.event(
                        ctx, "planner.replan", "finished", execution["replans"][-1]
                    )
                    if decision.strategy == "stop":
                        execution["stopped"] = True
                        state.update(
                            stage="blocked",
                            next_tool=None,
                            error={
                                "code": "EXECUTION_STOPPED",
                                "message": decision.user_message,
                            },
                        )
                        self.w.save(ctx, state)
                        return
                    if (
                        decision.strategy == "retry_step"
                        and exc.status in [429, 503, 504]
                        and repeated == 0
                    ):
                        step["status"] = "pending"
                        self.w.save(ctx, state)
                        return self.run(ctx, state)
                    if (
                        decision.strategy == "retry_failed_models"
                        and step["key"] == "compute"
                        and state.get("approval_status") == "approved"
                    ):
                        from services.analysis import retry_run

                        job = retry_run(ctx, state["run_id"], state["plan_hash"])
                        state.update(stage=job["status"], error=None)
                        step["status"] = "waiting"
                        self.w.save(ctx, state)
                        return
                    state["replan_message"] = decision.user_message
                state["error"] = {"code": exc.code, "message": exc.message}
                state["stage"] = (
                    "awaiting_statistics"
                    if step["key"] == "statistics"
                    else (
                        "outcome_unknown"
                        if exc.code == "OUTCOME_UNKNOWN"
                        else (
                            "awaiting_parameters"
                            if exc.code
                            in [
                                "XYZ_REQUIRED",
                                "BIO_TR_REQUIRED",
                                "NATIVE_BUILD_REQUIRED",
                                "HARMONIC_MODES_INVALID",
                                "COMMUNICATION_SAMPLE_SIZE",
                                "BIO_SSIM_WINDOW",
                            ]
                            else "qc_blocked" if exc.code == "QC_BLOCKED" else "blocked"
                        )
                    )
                )
                state["missing_parameters"] = exc.details.get("missing", [exc.code])
                self.w.save(ctx, state)
                return
        execution["current_step"] = None
        state["stage"] = (
            "partial" if state.get("result_status") == "partial" else "completed"
        )
        state["next_tool"] = None
        self.w.save(ctx, state)

    def execute(self, ctx, state, key):
        w = self.w
        if key == "data":
            d = ctx.object("dataset", state["dataset_id"])
            return True, {
                "records": len(d["records"]),
                "models": state["models"],
                "dataset_id": d["id"],
            }
        if key == "inspect":
            done = w.inspect(ctx, state)
            if state["stage"] == "qc_blocked":
                raise DomainError(
                    "QC_BLOCKED", "矩阵检查存在阻断项，请修正数据后继续。"
                )
            if state["stage"] == "failed":
                raise DomainError(
                    "INSPECTION_FAILED",
                    (state.get("error") or {}).get("message", "检查任务失败。"),
                )
            return done, {
                "inspection_id": state.get("inspection_id"),
                "status": state.get("inspection_status"),
            }
        if key == "validate":
            from computation.registry import validate_plan_models

            issues = []
            for model in state["models"]:
                try:
                    validate_plan_models(
                        ctx.object("dataset", state["dataset_id"]),
                        [model],
                        state["model_parameters"],
                    )
                except DomainError as exc:
                    issues.append(
                        {
                            "model": model,
                            "code": exc.code,
                            "message": exc.message,
                            "missing": exc.details.get("missing", [exc.code]),
                        }
                    )
            if issues:
                raise DomainError(
                    issues[0]["code"],
                    "；".join(i["model"] + "：" + i["message"] for i in issues),
                    422,
                    {
                        "issues": issues,
                        "missing": [m for i in issues for m in i["missing"]],
                    },
                )
            return True, {"models": state["models"], "requirements": "satisfied"}
        if key == "preview":
            preview = w.call(
                ctx,
                "preview_parameters",
                {"dataset_id": state["dataset_id"], "parameters": state["parameters"]},
                state,
            )
            rows = preview["records"]
            state["preview"] = {
                "record_count": len(rows),
                "records": rows[:10],
                "negative_fc_edges_to_zero": sum(
                    r["fc_negative_edges_to_zero"] for r in rows
                ),
                "sc_asymmetric_records": sum(
                    r["sc_asymmetry_before"] > 0 for r in rows
                ),
                "isolated_nodes_after": sum(
                    len(r["isolated_nodes_after_1based"]) for r in rows
                ),
                "constant_fc_profiles_after": sum(
                    len(r["fc_constant_profiles_after_clip_1based"]) for r in rows
                ),
                "input_modified": False,
            }
            return True, {"records": len(rows), "input_modified": False}
        if key == "plan":
            from services.identity import active, create

            s = active(ctx) or create(ctx, ctx.object("dataset", state["dataset_id"]))
            plan = w.call(
                ctx,
                "create_plan",
                {
                    "dataset_id": state["dataset_id"],
                    "expected_dataset_hash": state["dataset_hash"],
                    "models": state["models"],
                    "parameters": state["parameters"],
                    "model_parameters": state["model_parameters"],
                    "execution_nonce": state["plan_nonce"],
                    "batch_name": s["display_id"],
                },
                state,
            )
            state["preview"]["models"] = plan.get("model_previews", {})
            state.update(
                plan_id=plan["id"],
                plan_hash=plan["plan_hash"],
                approval_status="pending",
                error=None,
                stage="awaiting_approval",
                display_id=s["display_id"],
            )
            from agent.agents.team import AgentTeam

            team = AgentTeam(ctx.db, w.gateway)
            state["execution_notes"] = [
                n
                for n in [team.qc_review(ctx, state), team.review(ctx, state, {}, None)]
                if n
            ]
            return True, {"plan_id": plan["id"], "display_id": s["display_id"]}
        if key == "confirm":
            done = state.get("approval_status") == "approved"
            if not done:
                state.update(stage="awaiting_approval", next_tool=None)
            return done, {
                "approval_status": state.get("approval_status"),
                "plan_hash": state["plan_hash"],
            }
        if key == "compute":
            if state.get("approval_status") != "approved":
                raise DomainError("PLAN_NOT_CONFIRMED", "请先确认当前方案。")
            if not state.get("run_id"):
                w.submit(ctx, state)
            state["execution"]["run_id"] = state["run_id"]
            job = w.call(
                ctx, "get_operation_status", {"run_id": state["run_id"]}, state
            )
            state.update(stage=job["status"], completed_at=job.get("ended"))
            if job["status"] == "cancelled":
                return False, {"run_id": job["id"], "status": "cancelled"}
            if job["status"] in ["failed", "blocked"]:
                raise DomainError(
                    "MODEL_RUN_FAILED",
                    (job.get("error") or {}).get("message", "模型任务未完成。"),
                )
            state["result_status"] = job["status"]
            return job["status"] in ["completed", "partial"], {
                "run_id": job["id"],
                "status": job["status"],
            }
        if key == "verify":
            value = w.call(ctx, "get_results", {"run_id": state["run_id"]}, state)
            state["artifacts"] = list(value.get("files", {}))
            from services.presentation import task_context

            state["result_context"] = task_context(ctx, state["run_id"])
            return True, {
                "result_records": len(value.get("results", [])),
                "biophysical_records": len(value.get("biophysical", [])),
                "failures": len(value.get("failures", [])),
            }
        if key == "report":
            from services.result_analysis import describe_results, narrate_analysis

            facts = describe_results(ctx, state["run_id"])
            state["execution_report"] = narrate_analysis(facts)
            return True, {
                "records": facts["total_run_records"],
                "summary_source": "deterministic_result_facts",
            }
        if key == "statistics":
            request = state["execution"].get("statistics_request")
            if not request:
                return True, {
                    "status": "available_on_request",
                    "message": "结果已就绪，可选择统计方法。",
                }
            models = [m for m in state["models"] if m != "biophysical"]
            if not request.get("models"):
                request = dict(request, models=models)
            report = w.call(
                ctx,
                "run_statistics",
                {
                    "run_id": state["run_id"],
                    "metadata_id": state.get("metadata_id"),
                    "request": request,
                },
                state,
            )
            state["statistics_report_id"] = report["id"]
            return True, {
                "report_id": report["id"],
                "completed_tests": report["completed_tests"],
            }
        raise DomainError("EXECUTION_STEP_UNKNOWN", "计划包含未授权步骤。")
