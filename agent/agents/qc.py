from agent.agents.evidence_agent import EvidenceAgent


class QCAgent(EvidenceAgent):
    def __init__(self, gateway):
        super().__init__(
            "qc", gateway, ["get_inspection", "get_dataset", "retrieve_evidence"]
        )
