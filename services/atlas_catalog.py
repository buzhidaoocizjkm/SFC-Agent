"""Pinned official centroids. Match all ROI IDs/names, never infer XYZ from RGB."""

import csv
import hashlib
import json
from pathlib import Path
from functools import lru_cache
from typing import Literal
from schemas.contracts import StrictModel, Coordinates
from services.security import DomainError
from storage.database import digest

ROOT = Path(__file__).resolve().parents[1] / "assets/atlases/schaefer400"


class PresetInput(StrictModel):
    preset_id: Literal["1mm", "2mm"]
    expected_dataset_hash: str


@lru_cache(maxsize=2)
def load(preset_id):
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    if preset_id not in manifest:
        raise DomainError("ATLAS_PRESET_UNKNOWN", "未提供该坐标来源。", 422)
    meta = manifest[preset_id]
    path = ROOT / meta["filename"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
        raise DomainError("ATLAS_ASSET_CHANGED", "内置坐标文件校验失败。", 409)
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return meta, {r["ROI Label"]: r for r in rows}


def matches(atlas):
    _, official = load("2mm")
    return (
        len(atlas) == 400
        and len({r["roi_id"] for r in atlas}) == 400
        and all(
            r["roi_id"] in official
            and r.get("roi_name") == official[r["roi_id"]]["ROI Name"]
            for r in atlas
        )
    )


def coordinates(atlas, preset_id):
    if not matches(atlas):
        raise DomainError(
            "ATLAS_PRESET_MISMATCH",
            "须逐一匹配 Schaefer400 七网络的400个编号及名称；不会仅按矩阵大小套用坐标。",
            422,
        )
    meta, official = load(preset_id)
    return Coordinates(
        rows=[
            dict(
                roi_id=r["roi_id"],
                x=float(official[r["roi_id"]]["R"]),
                y=float(official[r["roi_id"]]["A"]),
                z=float(official[r["roi_id"]]["S"]),
            )
            for r in atlas
        ],
        units="mm",
        space=meta["space"],
        provenance=meta["url"] + ";sha256:" + meta["sha256"],
        roi_order_confirmed=True,
    )


def catalog(ctx, dataset_id):
    dataset = ctx.object("dataset", dataset_id)
    matched = matches(dataset["atlas"])
    return dict(
        matched=matched,
        dataset_hash=dataset["dataset_hash"],
        current=dataset.get("coordinates"),
        presets=(
            [
                dict(id=r, label="官方 Schaefer400 · MNI " + r + " / RAS", **load(r)[0])
                for r in ["2mm", "1mm"]
            ]
            if matched
            else []
        ),
    )


def attach(ctx, dataset_id, data):
    ctx.require("dataset:write")
    old = ctx.object("dataset", dataset_id)
    if old["dataset_hash"] != data.expected_dataset_hash:
        raise DomainError("DATASET_CHANGED", "数据版本已变化，请刷新后选择坐标。", 409)
    xyz = coordinates(old["atlas"], data.preset_id).model_dump()
    if old.get("coordinates") == xyz:
        return {k: v for k, v in old.items() if k != "records"}
    value = {
        k: v
        for k, v in old.items()
        if k not in ["id", "created", "project_id", "dataset_hash"]
    }
    value.update(coordinates=xyz, parent_dataset_id=dataset_id)
    value["dataset_hash"] = digest(value)
    new = ctx.db.put("dataset", ctx.project_id, value)
    ctx.db.event(
        ctx,
        "dataset.coordinates",
        "finished",
        dict(
            dataset_id=new["id"],
            parent_dataset_id=dataset_id,
            preset_id=data.preset_id,
            source=xyz["provenance"],
        ),
    )
    result = {k: v for k, v in new.items() if k != "records"}
    return result
