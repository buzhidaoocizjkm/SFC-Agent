"""Explicit statistical requests; never executable Python or guessed grouping."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from schemas.model_parameters import ModelId


class StatsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class MetadataInput(StatsSchema):
    dataset_id: str
    filename: str = Field(default="participants.csv", min_length=1, max_length=200)
    csv_text: str = Field(min_length=1, max_length=2000000)


class StatisticsRequest(StatsSchema):
    operation: Literal[
        "descriptive", "independent_t", "paired_t", "spearman", "pearson"
    ] = "descriptive"
    models: list[ModelId] | None = Field(default=None, min_length=1, max_length=5)
    level: Literal["global", "network", "node"] = "global"
    targets: list[str] | None = Field(default=None, min_length=1, max_length=2000)
    group_column: str = "group"
    groups: list[str] | None = Field(default=None, min_length=2, max_length=2)
    score_column: str | None = Field(default=None, max_length=100)
    equal_var: bool = True
    correction: Literal["fdr_bh", "none"] = "fdr_bh"
    p_method: Literal["asymptotic", "permutation"] = "asymptotic"
    permutations: int = Field(default=9999, ge=99, le=20000)
    seed: int = Field(default=2026, ge=0, le=2147483647)
    comparison_run_id: str | None = None
    session_id: str | None = None
    run_label: str | None = None
    covariates: list[str] = Field(default_factory=list, max_length=10)


class StatisticsInput(StatsSchema):
    run_id: str
    metadata_id: str | None = None
    request: StatisticsRequest = Field(default_factory=StatisticsRequest)
