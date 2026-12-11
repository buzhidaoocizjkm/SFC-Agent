"""Per-subject import. Incomplete cohorts are never published as datasets."""

import json
import numpy as np
from schemas.contracts import ImportStart, MatrixRecord
from services.security import DomainError
from storage.database import digest, uid
from services.analysis import file_hash


def start(ctx, data: ImportStart):
    ctx.require("dataset:write")
    if len(set(data.subject_ids)) != len(data.subject_ids) or any(
        not s or len(s) > 100 for s in data.subject_ids
    ):
        raise DomainError("SUBJECTS_INVALID", "编号为空、重复或过长。", 422)
    if len({a.roi_id for a in data.atlas}) != len(data.atlas):
        raise DomainError("DUPLICATE_ROI", "ROI编号重复。", 422)
    from computation.registry import validate_coordinates

    validate_coordinates(data.coordinates, [a.model_dump() for a in data.atlas])
    value = data.model_dump()
    # Reuse a previously confirmed coordinate source only when the complete ROI
    # table and order match. Never infer coordinates from matrix dimensions.
    if not value.get("coordinates"):
        from services.workspace import get as active_workspace

        ws = active_workspace(ctx)
        old = (
            ctx.db.get("dataset", ws.get("dataset_id"), ctx.project_id)
            if ws.get("dataset_id")
            else None
        )
        if old and old.get("coordinates") and old["atlas"] == value["atlas"]:
            from schemas.contracts import Coordinates

            confirmed = Coordinates.model_validate(old["coordinates"])
            validate_coordinates(confirmed, value["atlas"])
            value["coordinates"] = confirmed.model_dump()
            value["coordinate_inherited_from"] = old["id"]
    value.update(actor_id=ctx.user_id, records={}, status="uploading")
    result = ctx.db.put("import", ctx.project_id, value)
    return {"id": result["id"], "status": "uploading", "uploaded": 0}


def owned(ctx, value):
    ctx.require("dataset:write")
    if value["actor_id"] != ctx.user_id:
        raise DomainError("IMPORT_OWNER", "只有创建导入的主体可以继续上传。", 403)


def pair(ctx, import_id, data: MatrixRecord):
    ctx.require("dataset:write")
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE kind='import' AND id=? AND project_id=?",
            (import_id, ctx.project_id),
        ).fetchone()
        if not row:
            raise DomainError("NOT_FOUND", "导入不存在。", 404)
        value = json.loads(row["data"])
        owned(ctx, value)
        sid = data.subject_id
        if sid not in value["subject_ids"] or data.session_id or data.run_label:
            raise DomainError("SUBJECT_NOT_DECLARED", "只接受清单内的单次记录。", 422)
        order = [a["roi_id"] for a in value["atlas"]]
        if data.sc_roi_ids != order or data.fc_roi_ids != order:
            raise DomainError("ROI_ORDER_MISMATCH", "ROI顺序声明不一致。", 422)
        h = digest(data.model_dump())
        previous = value["records"].get(sid)
        if previous:
            if previous["payload_hash"] != h:
                raise DomainError(
                    "IMPORT_PAIR_CONFLICT", "该被试已有不同数据，请新建导入。"
                )
            return {
                "subject_id": sid,
                "uploaded": len(value["records"]),
                "deduplicated": True,
            }
        if value["status"] != "uploading":
            raise DomainError("IMPORT_CLOSED", "导入已完成。")
        folder = ctx.db.root / "artifacts" / ctx.project_id / import_id / uid()
        folder.mkdir(parents=True)
        record = {
            "subject_id": sid,
            "session_id": "",
            "run_label": "",
            "sc_roi_ids": order,
            "fc_roi_ids": order,
            "sc_filename": data.sc_filename,
            "fc_filename": data.fc_filename,
            "payload_hash": h,
        }
        for kind in ("sc", "fc"):
            try:
                a = np.asarray(getattr(data, kind), dtype=float)
            except ValueError:
                raise DomainError("MATRIX_PARSE", "矩阵行长度不一致。", 422)
            path = folder / (kind + ".npy")
            np.save(path, a, allow_pickle=False)
            record[kind + "_path"] = str(path.relative_to(ctx.db.root))
            record[kind + "_hash"] = file_hash(path)
        value["records"][sid] = record
        ctx.db.put("import", ctx.project_id, value, import_id, connection=c)
        c.commit()
    ctx.db.event(
        ctx, "import.pair", "finished", {"import_id": import_id, "subject_id": sid}
    )
    return {"subject_id": sid, "uploaded": len(value["records"]), "deduplicated": False}


def finalize(ctx, import_id):
    ctx.require("dataset:write")
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE kind='import' AND id=? AND project_id=?",
            (import_id, ctx.project_id),
        ).fetchone()
        if not row:
            raise DomainError("NOT_FOUND", "导入不存在。", 404)
        value = json.loads(row["data"])
        owned(ctx, value)
        if value.get("dataset_id"):
            data = ctx.db.get("dataset", value["dataset_id"], ctx.project_id)
            return {k: v for k, v in data.items() if k != "records"}
        missing = [s for s in value["subject_ids"] if s not in value["records"]]
        if missing:
            raise DomainError(
                "IMPORT_INCOMPLETE",
                "仍有被试未上传，禁止静默跳过。",
                409,
                {"missing": missing},
            )
        records = [
            {k: v for k, v in value["records"][s].items() if k != "payload_hash"}
            for s in value["subject_ids"]
        ]
        content = {
            k: value[k]
            for k in (
                "name",
                "fc_representation",
                "atlas",
                "sc_structure",
                "sc_preprocessing",
                "coordinates",
            )
        }
        content.update(
            records=records,
            record_count=len(records),
            order_evidence="uploader_explicit_per_matrix_roi_declaration",
        )
        if value.get("coordinate_inherited_from"):
            content["coordinate_inherited_from"] = value["coordinate_inherited_from"]
        content["dataset_hash"] = digest(content)
        dataset = ctx.db.put("dataset", ctx.project_id, content, connection=c)
        value.update(dataset_id=dataset["id"], status="completed")
        ctx.db.put("import", ctx.project_id, value, import_id, connection=c)
        c.commit()
    ctx.db.event(
        ctx,
        "dataset.register",
        "finished",
        {"dataset_id": dataset["id"], "records": len(records)},
    )
    return {k: v for k, v in dataset.items() if k != "records"}
