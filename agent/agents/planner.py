import json
from langchain_core.messages import HumanMessage, SystemMessage
from model.factory import ChatModelFactory
from model.diagnostics import model_failure
from utils.prompt_loader import load_planner_prompts
from schemas.contracts import AnalysisDecision
from services.security import DomainError
from agent.task_workflow import offline_decision


class PlannerAgent:
    def decide(self, ctx, state, task):
        from agent.react_agent import ModelAudit

        """Dynamic language understanding has a typed tool-call boundary.

        The action selects a workflow operation; no model-controlled approval or
        arbitrary shell tool exists. Planner failure never falls through to writes.
        """
        text = state["messages"][-1].content
        model = None
        project = ctx.object("project", ctx.project_id)
        if project.get("allow_external_llm"):
            try:
                model = ChatModelFactory().generator(ctx)
                if model is not None:
                    prompt = load_planner_prompts()
                    # The planner emits machine-readable actions only.
                    facts = (
                        {
                            k: task.get(k)
                            for k in [
                                "stage",
                                "dataset_id",
                                "parameters",
                                "models",
                                "model_parameters",
                                "missing_parameters",
                                "goal",
                                "run_id",
                            ]
                        }
                        if task
                        else {}
                    )
                    if state.get("workspace_preferences"):
                        facts.update(state["workspace_preferences"])
                        facts["dataset_id"] = state.get("dataset_id")
                    recent = state["messages"][-8:]
                    history = [
                        {
                            "role": getattr(m, "type", ""),
                            "content": str(m.content)[:1800],
                        }
                        for m in recent
                    ]
                    # Forced tool_choice conflicts with thinking mode on some Qwen
                    # endpoints. Auto plus a strict response contract works without it.
                    bound = model.bind_tools([AnalysisDecision], tool_choice="auto")
                    output = bound.invoke(
                        [
                            SystemMessage(content=prompt),
                            HumanMessage(
                                content=json.dumps(
                                    {
                                        "current_task": facts,
                                        "selected_dataset_id": state.get("dataset_id"),
                                        "statistics_context": state.get(
                                            "statistics_context", {}
                                        ),
                                        "last_statistics_request": state.get(
                                            "last_statistics_request"
                                        ),
                                        "workspace_preferences": state.get(
                                            "workspace_preferences"
                                        ),
                                        "project_knowledge": getattr(
                                            ctx, "knowledge_context", {}
                                        ),
                                        "history": history,
                                        "current_user_request": text,
                                    },
                                    ensure_ascii=False,
                                )
                            ),
                        ],
                        {"callbacks": [ModelAudit(ctx, prompt, "task_planner")]},
                    )
                    calls = output.tool_calls
                    if len(calls) != 1 or calls[0]["name"] != "AnalysisDecision":
                        raise ValueError("planner_tool_contract_invalid")
                    decision = AnalysisDecision.model_validate(calls[0]["args"])
                    from schemas.execution import validate_steps, ExecutionStep

                    if (
                        decision.action in ["prepare", "modify", "new_analysis"]
                        and decision.execution_steps
                    ):
                        decision.execution_steps = [
                            ExecutionStep.model_validate(s)
                            for s in validate_steps(
                                [s.model_dump() for s in decision.execution_steps]
                            )
                        ]
                    ctx.db.event(
                        ctx,
                        "agent.decision",
                        "finished",
                        {
                            "source": "configured_model",
                            "decision": decision.model_dump(),
                        },
                    )
                    return decision, "configured_model"
            except Exception as exc:
                if isinstance(exc, DomainError) and exc.status in [401, 403]:
                    raise
                ctx.db.event(
                    ctx,
                    "agent.decision",
                    "degraded",
                    {**model_failure(exc, "task_planner"), "writes_executed": False},
                )
                return AnalysisDecision(action="method"), "planner_failed"
            finally:
                client = getattr(model, "http_client", None)
                if client is not None and hasattr(client, "close"):
                    client.close()
        decision = offline_decision(
            text,
            task,
            state.get("statistics_context"),
            state.get("last_statistics_request"),
        )
        ctx.db.event(
            ctx,
            "agent.decision",
            "finished",
            {"source": "offline_explicit_commands", "decision": decision.model_dump()},
        )
        return decision, "offline_commands"

    def replan(self, ctx, task, observation):
        """Replan the remaining work using actual execution observations."""
        from schemas.execution import ReplanDecision
        from pathlib import Path

        transient = observation.get("status") in [429, 503, 504] or observation[
            "code"
        ] in ["TOOL_TIMEOUT", "TRANSIENT_READ", "MODEL_CONNECTION_FAILED"]
        strategy = "retry_step" if transient else "wait_for_input"
        if observation["code"] == "MODEL_RUN_FAILED":
            strategy = "retry_failed_models"
        fallback = ReplanDecision(
            strategy=strategy,
            reason=observation["message"],
            user_message=observation["message"],
        )
        model = None
        if ctx.object("project", ctx.project_id).get("allow_external_llm"):
            try:
                from agent.react_agent import ModelAudit

                model = ChatModelFactory().generator(ctx)
                if model is not None:
                    prompt = (
                        load_planner_prompts()
                        + "\n本轮为重规划：仅调用ReplanDecision。根据真实失败观察选择恢复策略，不更改已确认科学参数，不删除已完成结果。"
                    )
                    result = model.bind_tools(
                        [ReplanDecision], tool_choice="auto"
                    ).invoke(
                        [
                            SystemMessage(content=prompt),
                            HumanMessage(
                                content=json.dumps(
                                    {
                                        "goal": task.get("goal"),
                                        "completed_steps": [
                                            s
                                            for s in task["execution"]["steps"]
                                            if s["status"] == "completed"
                                        ],
                                        "remaining_steps": [
                                            s
                                            for s in task["execution"]["steps"]
                                            if s["status"] != "completed"
                                        ],
                                        "observation": observation,
                                    },
                                    ensure_ascii=False,
                                )
                            ),
                        ],
                        {"callbacks": [ModelAudit(ctx, prompt, "task_replanner")]},
                    )
                    if (
                        len(result.tool_calls) != 1
                        or result.tool_calls[0]["name"] != "ReplanDecision"
                    ):
                        raise ValueError("replanner_contract")
                    return (
                        ReplanDecision.model_validate(result.tool_calls[0]["args"]),
                        "configured_model",
                    )
            except Exception as exc:
                ctx.db.event(
                    ctx,
                    "agent.replanner",
                    "degraded",
                    model_failure(exc, "task_replanner"),
                )
            finally:
                client = getattr(model, "http_client", None)
                if client is not None:
                    client.close()
        return fallback, "deterministic_recovery"
