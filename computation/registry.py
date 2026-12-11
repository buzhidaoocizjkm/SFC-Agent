"""Actual model capabilities, semantic gates and one numerical dispatch point."""

import numpy as np
from computation import (
    statistical,
    graph_harmonic,
    multilayer,
    communication,
    biophysical,
)
from computation.fastdmf_native import status as native_status
from schemas.model_parameters import ModelParameters
from services.security import DomainError

VERSIONS = {
    "statistical": "statistical-0.2.0",
    "graph_harmonic": "harmonic-1.0.0",
    "multilayer": "two-layer-1.0.0",
    "communication": "communication-1.0.0",
    "biophysical": "fastdmf-native-1.0.0",
}
METRICS = {
    "statistical": "signed_spearman_rho",
    "graph_harmonic": "harmonic_low_sqrt_r2",
    "multilayer": "two_layer_topological_overlap",
    "communication": "communication_pca_in_sample_r2",
    "biophysical": "fastdmf_ssim_fit_v1",
}


def bundle_version(models):
    return (
        VERSIONS["statistical"] if models == ["statistical"] else "sfc-multimodel-1.0.0"
    )


def capabilities():
    return {
        m: {
            "implemented": True,
            "version": v,
            "metric": METRICS[m],
            "levels": (
                ["G", "loss", "trials", "BOLD", "simulated_FC"]
                if m == "biophysical"
                else ["node", "network", "global"]
            ),
            "requires": (
                ["explicit_XYZ_mm"]
                if m == "communication"
                else ["TR", "native_compiler_build"] if m == "biophysical" else []
            ),
            "environment_ready": (
                native_status()["available"] if m == "biophysical" else True
            ),
        }
        for m, v in VERSIONS.items()
    }


def validate_coordinates(coordinates, atlas):
    if coordinates is None:
        return
    value = (
        coordinates.model_dump() if hasattr(coordinates, "model_dump") else coordinates
    )
    if [r["roi_id"] for r in value["rows"]] != [a["roi_id"] for a in atlas]:
        raise DomainError(
            "XYZ_ROI_ORDER_MISMATCH", "XYZ坐标编号/顺序必须逐行与ROI清单一致。", 422
        )
    xyz = np.array(
        [[r[k] for k in ["x", "y", "z"]] for r in value["rows"]], dtype=float
    )
    if not np.isfinite(xyz).all() or len(np.unique(xyz, axis=0)) != len(xyz):
        raise DomainError("XYZ_INVALID", "XYZ含非有限值或重复坐标。", 422)


def validate_plan_models(dataset, models, settings):
    if len(set(models)) != len(models):
        raise DomainError("DUPLICATE_MODEL", "模型不能重复。", 422)
    n = len(dataset["atlas"])
    settings = ModelParameters.model_validate(settings).model_dump()
    if "communication" in models:
        if not dataset.get("coordinates"):
            raise DomainError(
                "XYZ_REQUIRED",
                "通信模型需要独立的真实XYZ坐标。请在数据页补充，或先选择其他模型。",
                422,
                {"missing": ["communication.coordinates"]},
            )
        validate_coordinates(dataset["coordinates"], dataset["atlas"])
        p = settings["communication"]
        if n - 1 < p["min_complete_pairs"] or p["n_pcs"] + 1 >= n - 1:
            raise DomainError(
                "COMMUNICATION_SAMPLE_SIZE",
                "节点数不足以满足完整连接数或PCA回归自由度。",
                422,
            )
    if (
        "graph_harmonic" in models
        and settings["graph_harmonic"]["low_mode_end"] >= n - 1
    ):
        raise DomainError(
            "HARMONIC_MODES_INVALID", "KL须小于N-1，以保留回归残差自由度。", 422
        )
    if "biophysical" in models:
        p = settings["biophysical"]
        if p["tr"] is None:
            raise DomainError(
                "BIO_TR_REQUIRED",
                "请提供本批数据的真实TR；不能从FC矩阵推断。",
                422,
                {"missing": ["biophysical.tr"]},
            )
        if p["ssim_window"] > n:
            raise DomainError("BIO_SSIM_WINDOW", "SSIM窗口不能超过脑区数。", 422)
        if not native_status()["available"]:
            raise DomainError(
                "NATIVE_BUILD_REQUIRED",
                "请先运行 python -m scripts.build_native 构建本机FastDMF核心。",
                503,
            )
    return settings


def calculate(model, sc, fc, common, settings, atlas, coordinates=None, **runtime):
    if model == "statistical":
        out = statistical.calculate(sc, fc, common, atlas)
    elif model == "graph_harmonic":
        out = graph_harmonic.calculate(sc, fc, settings[model], atlas, common)
    elif model == "multilayer":
        out = multilayer.calculate(sc, fc, settings[model], atlas, common)
    elif model == "communication":
        xyz = np.array([[r[k] for k in ["x", "y", "z"]] for r in coordinates["rows"]])
        out = communication.calculate(sc, fc, settings[model], atlas, common, xyz)
    elif model == "biophysical":
        out = biophysical.calculate(sc, fc, settings[model], atlas, common, **runtime)
    else:
        raise ValueError("UNKNOWN_MODEL")
    out.update(model_id=model, model_version=VERSIONS[model])
    return out
