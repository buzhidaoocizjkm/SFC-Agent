from pydantic import Field
from schemas.statistics import StatsSchema
from schemas.contracts import StatisticalParameters
from schemas.model_parameters import ModelId, ModelParameters


class WorkspacePatch(StatsSchema):
    expected_revision: int | None = Field(default=None, ge=0)
    dataset_id: str | None = None
    run_id: str | None = None
    thread_id: str | None = None
    metadata_id: str | None = None
    models: list[ModelId] | None = Field(default=None, min_length=1, max_length=5)
    model_parameters: ModelParameters | None = None
    parameters: StatisticalParameters | None = None
