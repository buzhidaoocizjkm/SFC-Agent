"""Versioned scientific choices. Defaults are proposals, never user approval."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

MODEL_IDS = (
    "statistical",
    "communication",
    "graph_harmonic",
    "multilayer",
    "biophysical",
)
ModelId = Literal[
    "statistical", "communication", "graph_harmonic", "multilayer", "biophysical"
]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Preprocessing(Settings):
    sc_threshold: float = Field(default=0.0, ge=0)
    sc_normalization: Literal["none", "max"] = "none"


class Communication(Preprocessing):
    n_pcs: int = Field(default=3, ge=1, le=20)
    min_feature_coverage: float = Field(default=0.8, gt=0, le=1)
    min_complete_pairs: int = Field(default=20, ge=4, le=2000)
    gammas: list[float] = Field(
        default_factory=lambda: [0.25, 0.5, 1.0, 2.0], min_length=1, max_length=8
    )
    markov_times: list[float] = Field(
        default_factory=lambda: [1.0, 2.5, 5.0, 10.0], min_length=1, max_length=8
    )

    @model_validator(mode="after")
    def positive(self):
        if min(self.gammas + self.markov_times) <= 0:
            raise ValueError("gamma/time必须大于0")
        return self


class Harmonic(Preprocessing):
    low_mode_end: int = Field(default=14, ge=2, le=1998)
    metric: Literal["low_sqrt_r2", "low_r2"] = "low_sqrt_r2"


class Multilayer(Preprocessing):
    fc_threshold: float = Field(default=0.0, ge=0)
    isolated_node_policy: Literal["missing"] = "missing"


class Biophysical(Preprocessing):
    sc_threshold: float = Field(default=0.001, ge=0)
    tr: float | None = Field(default=None, gt=0, le=20)
    nb_steps: int = Field(default=820000, ge=10000, le=5000000)
    batch_size: int = Field(default=5000, ge=100, le=50000)
    seed: int = Field(default=2026, ge=0, le=2140000000)
    g_min: float = Field(default=0.1, gt=0, le=20)
    g_max: float = Field(default=5.0, gt=0, le=20)
    evaluations: int = Field(default=20, ge=2, le=100)
    replicates: int = Field(default=1, ge=1, le=10)
    search: Literal["bayesian_ei", "grid"] = "bayesian_ei"
    filter_low: float = Field(default=0.01, gt=0)
    filter_high: float = Field(default=0.1, gt=0)
    discard_frames: int = Field(default=5, ge=0, le=1000)
    ssim_window: int = Field(default=11, ge=3, le=31)
    ssim_sigma: float = Field(default=1.5, gt=0, le=5)
    trial_timeout_seconds: int = Field(default=1800, ge=5, le=86400)

    @model_validator(mode="after")
    def coherent(self):
        if self.g_min >= self.g_max:
            raise ValueError("G下界必须小于上界")
        if self.filter_low >= self.filter_high:
            raise ValueError("滤波下界必须小于上界")
        if self.tr is not None and self.filter_high >= 1 / (2 * self.tr):
            raise ValueError("滤波上界须低于Nyquist频率")
        if self.ssim_window % 2 != 1:
            raise ValueError("SSIM窗口必须为奇数")
        if self.nb_steps % self.batch_size:
            raise ValueError("原FastDMF核心要求本接口步数为batch_size整倍数")
        if (
            self.tr is not None
            and int(self.nb_steps * 0.001 / self.tr) - 2 * self.discard_frames < 20
        ):
            raise ValueError("裁剪后BOLD至少20帧")
        return self


class ModelParameters(Settings):
    communication: Communication = Field(default_factory=Communication)
    graph_harmonic: Harmonic = Field(default_factory=Harmonic)
    multilayer: Multilayer = Field(default_factory=Multilayer)
    biophysical: Biophysical = Field(default_factory=Biophysical)
