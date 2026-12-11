from agent.agents.evidence_agent import EvidenceAgent


class ReviewerAgent(EvidenceAgent):
    def __init__(self, gateway):
        super().__init__(
            "reviewer",
            gateway,
            ["get_plan", "get_inspection", "analyze_results", "get_statistical_report"],
        )
