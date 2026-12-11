"""Retry original uploads and reversibly remove failed entries or whole documents."""

import base64, hashlib, time
from pathlib import Path
from services.security import DomainError
from storage.database import digest


def original_path(ctx, item):
    if item.get("raw_path"):
        p = (ctx.db.root / item["raw_path"]).resolve()
        if (
            p.is_relative_to(ctx.db.root / "knowledge" / ctx.project_id)
            and p.exists()
            and hashlib.sha256(p.read_bytes()).hexdigest() == item.get("sha256")
        ):
            return p
    for p in (ctx.db.root / "knowledge" / ctx.project_id).rglob("source.*"):
        if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == item.get(
            "sha256"
        ):
            return p
    raise DomainError(
        "ORIGINAL_UPLOAD_MISSING",
        "未找到旧记录的原始文件，请删除该失败记录后重新上传。",
        422,
    )


def retry(ctx, knowledge, entry_id):
    ctx.require("wiki:draft")
    item = ctx.object("knowledge_ingestion", entry_id)
    if item.get("deleted"):
        raise DomainError("ENTRY_DELETED", "请先恢复该记录。")
    if item.get("busy_until", 0) > time.time():
        raise DomainError("DOCUMENT_BUSY", "该文档仍在处理。")
    p = original_path(ctx, item)
    from services.knowledge_pipeline import process, KnowledgeUpload

    return process(
        ctx,
        knowledge,
        KnowledgeUpload(
            filename=item["filename"],
            content_base64=base64.b64encode(p.read_bytes()).decode(),
            translate_to_chinese=item.get("translate_to_chinese", True),
        ),
    )


def set_deleted(ctx, knowledge, entry_id, deleted=True):
    ctx.require("wiki:draft")
    item = ctx.db.get("knowledge_ingestion", entry_id, ctx.project_id)
    if not item:
        doc = ctx.object("knowledge_document", entry_id)
        legacy_id = digest(["legacy_ingestion", ctx.project_id, entry_id])
        item = ctx.db.get("knowledge_ingestion", legacy_id, ctx.project_id) or dict(
            id=legacy_id,
            document_id=entry_id,
            filename=doc["title"],
            status="ready",
            busy_until=0,
            actor_id=ctx.user_id,
            result={"document_id": entry_id, "source_count": len(doc["source_ids"])},
        )
    if item.get("busy_until", 0) > time.time():
        raise DomainError("DOCUMENT_BUSY", "文档仍在处理，请完成后再删除。")
    if (
        item.get("actor_id")
        and item["actor_id"] != ctx.user_id
        and ctx.db.role(ctx.project_id, ctx.user_id) != "owner"
    ):
        raise DomainError("FORBIDDEN", "只能管理本人上传的文档。", 403)
    item.update(deleted=deleted, updated=time.time())
    ctx.db.put("knowledge_ingestion", ctx.project_id, item, item["id"])
    did = item.get("document_id")
    if did:
        doc = ctx.object("knowledge_document", did)
        doc["deleted"] = deleted
        ctx.db.put("knowledge_document", ctx.project_id, doc, did)
        ids = set(doc["source_ids"])
        for source in ctx.db.list("source", ctx.project_id):
            if source["id"] in ids or source.get("original_source_id") in ids:
                source["deleted"] = deleted
                ctx.db.put("source", ctx.project_id, source, source["id"])
        if deleted:
            for tr in ctx.db.list("document_translation", ctx.project_id):
                if tr.get("document_id") == did and tr.get("job_id"):
                    with ctx.db.connect() as c:
                        c.execute(
                            "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancel_requested' END WHERE id=? AND status IN ('queued','running')",
                            (tr["job_id"],),
                        )
    from rag.local_index import build

    build(ctx, knowledge)
    ctx.db.event(
        ctx,
        "knowledge.document",
        "deleted" if deleted else "restored",
        {"entry_id": entry_id, "document_id": did},
    )
    return {"entry_id": entry_id, "deleted": deleted, "reversible": True}
