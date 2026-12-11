from typing import Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    SecretStr,
    model_validator,
)
from schemas.model_parameters import ModelId, ModelParameters
from schemas.statistics import StatisticsRequest
from schemas.execution import ExecutionStep


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ProjectInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)


class ProjectRename(ProjectInput):
    expected_name: str | None = None


class KnowledgeRef(StrictModel):
    kind: Literal["document", "wiki", "source"]
    object_id: str = Field(min_length=1, max_length=128)


class KnowledgeRead(StrictModel):
    reference: KnowledgeRef
    offset: int = Field(default=0, ge=0)
    max_chars: int = Field(default=10000, ge=500, le=16000)


class KnowledgeList(StrictModel):
    limit: int = Field(default=50, ge=1, le=100)


class WikiEdit(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    expected_hash: str


class AtlasNode(StrictModel):
    roi_id: str = Field(min_length=1, max_length=100)
    network_id: str = Field(min_length=1, max_length=100)
    roi_name: str = Field(default="", max_length=200)


MatrixValue = StrictFloat | Literal["NaN", "Inf", "-Inf"]


class MatrixRecord(StrictModel):
    subject_id: str = Field(min_length=1, max_length=100)
    session_id: str = Field(default="", max_length=100)
    run_label: str = Field(default="", max_length=100)
    sc: list[list[MatrixValue]] = Field(min_length=2, max_length=2000)
    fc: list[list[MatrixValue]] = Field(min_length=2, max_length=2000)
    sc_roi_ids: list[str] = Field(min_length=2, max_length=2000)
    fc_roi_ids: list[str] = Field(min_length=2, max_length=2000)
    sc_filename: str = Field(default="", max_length=260)
    fc_filename: str = Field(default="", max_length=260)


class Coordinate(StrictModel):
    roi_id: str = Field(min_length=1, max_length=100)
    x: float
    y: float
    z: float


class Coordinates(StrictModel):
    rows: list[Coordinate] = Field(min_length=3, max_length=2000)
    units: Literal["mm"]
    space: str = Field(min_length=1, max_length=100)
    provenance: str = Field(min_length=1, max_length=1000)
    roi_order_confirmed: Literal[True]


class DatasetInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    fc_representation: Literal["pearson_r", "fisher_z"]
    atlas: list[AtlasNode] = Field(min_length=3, max_length=2000)
    records: list[MatrixRecord] = Field(min_length=1, max_length=100)
    sc_structure: Literal["undirected", "directed"] = "undirected"
    sc_preprocessing: Literal["mean_symmetrize", "none"] = "none"
    coordinates: Coordinates | None = None


class ImportStart(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    fc_representation: Literal["pearson_r", "fisher_z"]
    atlas: list[AtlasNode] = Field(min_length=3, max_length=2000)
    subject_ids: list[str] = Field(min_length=1, max_length=2000)
    sc_structure: Literal["undirected", "directed"] = "undirected"
    roi_order_confirmed: Literal[True]
    sc_preprocessing: Literal["mean_symmetrize", "none"] = "none"
    coordinates: Coordinates | None = None
    start_agent: bool = False


class ReportInput(StrictModel):
    kind: Literal["inspection", "plan", "run", "trace"]
    object_id: str = Field(min_length=1, max_length=128)


class StatisticalParameters(StrictModel):
    sc_symmetrization: Literal["mean"] = "mean"
    vector_axis: Literal["column", "row"]
    retain_zero_sc_edges: bool
    sc_threshold: float = Field(ge=0)
    sc_normalization: Literal["none", "max"]
    min_global_valid_fraction: float = Field(gt=0, le=1)
    min_network_valid_fraction: float = Field(gt=0, le=1)
    correlation: Literal["spearman"] = "spearman"
    fc_negative_policy: Literal["zero_keep_shape"] = "zero_keep_shape"
    aggregation: Literal["native_node_nanmean"] = "native_node_nanmean"


class PlanInput(StrictModel):
    dataset_id: str
    expected_dataset_hash: str = Field(pattern="^[a-f0-9]{64}$")
    models: list[ModelId] = Field(min_length=1, max_length=5)
    parameters: StatisticalParameters
    model_parameters: ModelParameters = Field(default_factory=ModelParameters)
    execution_nonce: str | None = Field(default=None, max_length=64)
    batch_name: str = Field(default="", max_length=120)


class PreviewInput(StrictModel):
    dataset_id: str
    parameters: StatisticalParameters


class ConfirmInput(StrictModel):
    expected_plan_hash: str = Field(pattern="^[a-f0-9]{64}$")


class SubmitInput(StrictModel):
    plan_id: str
    expected_plan_hash: str = Field(pattern="^[a-f0-9]{64}$")


class JobOutput(StrictModel):
    analysis_session_id: str | None = None
    display_id: str | None = None
    id: str
    project_id: str
    actor_id: str
    plan_id: str | None
    task_key: str
    idempotency_key: str
    payload_hash: str
    status: Literal[
        "queued",
        "running",
        "cancel_requested",
        "cancelled",
        "completed",
        "partial",
        "failed",
        "blocked",
    ]
    attempt: int = Field(ge=0)
    lease_until: float | None
    worker_id: str | None
    created: float
    started: float | None
    ended: float | None
    result_ref: str | None
    error: dict | None
    trace_id: str
    kind: Literal["analysis", "inspection", "translation"]
    dataset_id: str | None
    deduplicated: bool = False


class ToolInput(StrictModel):
    tool: str = Field(min_length=1, max_length=80)
    arguments: dict


class SourceInput(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=100000)
    locator: str = Field(min_length=1, max_length=500)


class SourceEdit(SourceInput):
    expected_hash: str


class WikiClaim(StrictModel):
    text: str = Field(min_length=1, max_length=1000)
    source_id: str = Field(min_length=1, max_length=128)
    source_hash: str = Field(pattern="^[a-f0-9]{64}$")
    locator: str = Field(min_length=1, max_length=500)
    supporting_text: str = Field(min_length=1, max_length=1000)
    model_id: ModelId | None = None
    metric: str = Field(default="", max_length=100)
    atlas: str = Field(default="", max_length=100)


class WikiInput(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    evidence: dict[str, str] = Field(min_length=1, max_length=20)
    claims: list[WikiClaim] = Field(default_factory=list, max_length=30)


class ParameterPatch(StrictModel):
    """Only reviewed scientific settings; approval/identity are deliberately absent."""

    vector_axis: Literal["column", "row"] | None = None
    retain_zero_sc_edges: bool | None = None
    sc_threshold: float | None = Field(default=None, ge=0)
    sc_normalization: Literal["none", "max"] | None = None
    min_global_valid_fraction: float | None = Field(default=None, gt=0, le=1)
    min_network_valid_fraction: float | None = Field(default=None, gt=0, le=1)


class ChatInput(StrictModel):
    message: str = Field(min_length=1, max_length=6000)
    thread_id: str | None = None
    run_id: str | None = None
    dataset_id: str | None = Field(default=None, max_length=128)
    models: list[ModelId] | None = Field(default=None, min_length=1, max_length=5)
    model_parameters: ModelParameters | None = None
    metadata_id: str | None = None
    use_workspace: bool = False
    parameters: ParameterPatch | None = None
    statistics_request: StatisticsRequest | None = None
    knowledge_refs: list[KnowledgeRef] = Field(default_factory=list, max_length=5)


class TaskConfirmation(StrictModel):
    plan_id: str = Field(min_length=1, max_length=128)
    expected_plan_hash: str = Field(pattern="^[a-f0-9]{64}$")


class AnalysisDecision(StrictModel):
    """LLM tool-call contract. A model cannot approve or submit a plan directly."""

    action: Literal[
        "inspect",
        "prepare",
        "modify",
        "status",
        "results",
        "diagnostics",
        "method",
        "new_analysis",
        "discard",
        "statistics",
        "export_results",
    ]
    parameters: ParameterPatch = Field(default_factory=ParameterPatch)
    requested_models: list[str] = Field(default_factory=list, max_length=5)
    goal: str = Field(default="", max_length=500)
    clarification: str = Field(default="", max_length=500)
    model_parameters: ModelParameters | None = None
    statistics: StatisticsRequest | None = None
    execution_steps: list[ExecutionStep] = Field(default_factory=list, max_length=10)


class RouteDecision(StrictModel):
    intent: Literal["method", "results", "diagnostics", "configure", "inspect"]
    brief_reason: str = Field(max_length=400)


class MembershipInput(StrictModel):
    user_id: str
    role: Literal["viewer", "analyst", "owner"]


class ProjectSettings(StrictModel):
    allow_external_llm: bool


class ModelConnectionInput(StrictModel):
    mode: Literal["ollama", "openai_compatible"]
    base_url: str = Field(min_length=8, max_length=500)
    model: str = Field(min_length=1, max_length=150)
    api_key: SecretStr | None = None
    timeout_seconds: int = Field(default=30, ge=5, le=90)
    enable: bool = True
    compatibility_profile: Literal[
        "standard", "dashscope_non_thinking", "dashscope_thinking_stream"
    ] = "standard"
    max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    input_price_cny_per_million: float | None = Field(default=None, ge=0, le=100000)
    output_price_cny_per_million: float | None = Field(default=None, ge=0, le=100000)
