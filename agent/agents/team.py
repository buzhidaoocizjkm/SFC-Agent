from agent.agents.planner import PlannerAgent
from agent.agents.qc import QCAgent
from agent.agents.reviewer import ReviewerAgent
from agent.agents.reporter import ReporterAgent


class AgentTeam:
    def __init__(self, db, gateway):
        self.db, self.gateway = db, gateway
        self.planner = PlannerAgent()
        self.qc = QCAgent(gateway)
        self.reviewer = ReviewerAgent(gateway)
        self.reporter = ReporterAgent()

    def qc_review(self, ctx, task):
        if not task or not task.get("inspection_summary"):
            return None
        q = task["inspection_summary"]
        return self.qc.run(
            ctx,
            {
                "policy_summary": (
                    "矩阵检查通过。"
                    if q["passed"]
                    else "存在数值/顺序阻断项，禁止计算。"
                ),
                "inspection": q,
                "models": task.get("models", ["statistical"]),
                "preprocessing_preview": (task.get("preview") or {}).get("models", {}),
                "missing_parameters": task.get("missing_parameters", []),
                "references": {
                    "inspection_id": task.get("inspection_id"),
                    "dataset_id": task.get("dataset_id"),
                },
            },
        )

    def review(self, ctx, task, facts, run_id=None):
        if facts.get("protocol") and facts.get("total_tests") is not None:
            return self.reviewer.run(
                ctx,
                {
                    "policy_summary": "统计由确定性工具计算。核对实际样本量、排除、检验、校正族和参数；不要将描述性数值当显著性。",
                    "statistics": facts,
                    "references": {"run_id": run_id, "report_id": facts["id"]},
                    "scope": "statistical_report_review",
                },
            )
        if task and task.get("plan_id") and task["stage"] == "awaiting_approval":
            plan = ctx.object("plan", task["plan_id"])
            return self.reviewer.run(
                ctx,
                {
                    "policy_summary": "服务端方案已通过结构、数据版本、模型能力检查；仍需用户确认。",
                    "plan": plan,
                    "references": {
                        "plan_id": plan["id"],
                        "inspection_id": plan["inspection_id"],
                    },
                    "qc_findings": task.get("inspection_summary", {}),
                },
            )
        if run_id and facts.get("ready"):
            return self.reviewer.run(
                ctx,
                {
                    "policy_summary": "结果由Worker和数值契约校验发布；各指标必须按模型分开解读，不能平均R²、ρ和拟合损失。",
                    "results": facts,
                    "references": {"run_id": run_id},
                    "scope": "advisory_independent_review_not_recomputing_numerics",
                },
            )
        return None
