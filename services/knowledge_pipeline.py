"""One upload: local parse→persistent index→auditable Wiki→optional embeddings."""

import base64
import hashlib
import time
import json
from pathlib import Path
from pydantic import Field
from schemas.contracts import StrictModel
from services.security import DomainError, Context
from storage.database import digest, uid
from services.pdf_ingestion import PDFInput, ingest, document_wiki


class KnowledgeUpload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    content_base64: str = Field(min_length=4, max_length=14000000)
    translate_to_chinese: bool = True


def process(ctx, knowledge, data):
    ctx.require("wiki:draft")
    filename = Path(data.filename.replace("\\", "/")).name
    suffix = Path(filename).suffix.lower()
    if suffix not in [".pdf", ".txt", ".md"]:
        raise DomainError("DOCUMENT_TYPE", "支持 PDF、TXT、Markdown。", 422)
    try:
        raw = base64.b64decode(data.content_base64, validate=True)
    except ValueError:
        raise DomainError("DOCUMENT_ENCODING", "文件编码无效。", 422)
    if not raw or len(raw) > (10 * 1024 * 1024 if suffix == ".pdf" else 1024 * 1024):
        raise DomainError("DOCUMENT_SIZE", "PDF最多10MB，文本最多1MB。", 422)
    sha = hashlib.sha256(raw).hexdigest()
    key = digest(["knowledge-upload-v08", ctx.project_id, sha])
    owner = uid()
    raw_folder = ctx.db.root / "knowledge" / ctx.project_id / "uploads" / sha
    raw_folder.mkdir(parents=True, exist_ok=True)
    raw_path = raw_folder / ("original" + suffix)
    if not raw_path.exists():
        raw_path.write_bytes(raw)
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE id=? AND kind='knowledge_ingestion' AND project_id=?",
            (key, ctx.project_id),
        ).fetchone()
        prior = json.loads(row["data"]) if row else {}
        if prior.get("busy_until", 0) > time.time():
            raise DomainError(
                "DOCUMENT_BUSY", "这份文档正在入库，请稍后查看文档列表。", 409
            )
        state = dict(
            prior,
            filename=filename,
            sha256=sha,
            status="processing",
            busy_until=time.time() + 180,
            owner=owner,
            raw_path=str(raw_path.relative_to(ctx.db.root)),
            translate_to_chinese=data.translate_to_chinese,
            deleted=False,
            actor_id=prior.get("actor_id", ctx.user_id),
        )
        ctx.db.put("knowledge_ingestion", ctx.project_id, state, key, connection=c)
        c.commit()
    started = time.monotonic()
    span = ctx.db.event(
        ctx, "knowledge.pipeline", "started", dict(filename=filename, sha256=sha)
    )
    try:
        document = next(
            (
                d
                for d in ctx.db.list("knowledge_document", ctx.project_id)
                if d.get("sha256") == sha
            ),
            None,
        )
        reused = document is not None
        if not document:
            if suffix == ".pdf":
                result = ingest(
                    ctx,
                    knowledge,
                    PDFInput(title=filename, content_base64=data.content_base64),
                )
                document = ctx.object("knowledge_document", result["document_id"])
            else:
                from utils.text_io import decode_text

                try:
                    text = decode_text(raw).strip()
                except ValueError:
                    raise DomainError(
                        "DOCUMENT_TEXT_ENCODING", "文本请保存为UTF-8。", 422
                    )
                if not text or "\x00" in text:
                    raise DomainError("DOCUMENT_NO_TEXT", "未读取到有效文字。", 422)
                from rag.chunking import chunks

                parts = chunks(text, max_chars=18000, overlap=0)
                blocks = [p["text"] for p in parts]
                from rag.vector_store import SOURCE_LIMIT

                if (
                    len(ctx.db.list("source", ctx.project_id)) + len(blocks)
                    > SOURCE_LIMIT
                ):
                    raise DomainError("SOURCE_LIMIT", "文档超过当前项目来源上限。", 422)
                folder = ctx.db.root / "knowledge" / ctx.project_id / uid()
                folder.mkdir(parents=True)
                path = folder / ("source" + suffix)
                path.write_bytes(raw)
                ids = [
                    knowledge.add_source(
                        ctx,
                        filename + f" · 片段{i+1}",
                        block,
                        f"text-sha256:{sha};part:{i+1};chars:{parts[i]['start']+1}-{parts[i]['end']}",
                    )["id"]
                    for i, block in enumerate(blocks)
                ]
                document = ctx.db.put(
                    "knowledge_document",
                    ctx.project_id,
                    dict(
                        title=filename,
                        sha256=sha,
                        raw_path=str(path.relative_to(ctx.db.root)),
                        source_ids=ids,
                        text_pages=len(ids),
                        format=suffix[1:],
                    ),
                )
        state.update(document_id=document["id"])
        if document.get("deleted"):
            document["deleted"] = False
            ctx.db.put("knowledge_document", ctx.project_id, document, document["id"])
            for source in ctx.db.list("source", ctx.project_id):
                if (
                    source["id"] in document["source_ids"]
                    or source.get("original_source_id") in document["source_ids"]
                ):
                    source["deleted"] = False
                    ctx.db.put("source", ctx.project_id, source, source["id"])
        ctx.db.put("knowledge_ingestion", ctx.project_id, state, key)
        wiki = document_wiki(ctx, knowledge, document["id"])
        from rag.local_index import build as build_local

        index = build_local(ctx, knowledge)
        semantic = {"status": "disabled", "chunks": 0}
        from rag.semantic import get_settings, build as build_semantic

        if get_settings(ctx).get("enabled"):
            if ctx.db.role(ctx.project_id, ctx.user_id) == "owner":
                semantic_ctx = Context(
                    ctx.db,
                    ctx.user_id,
                    ctx.project_id,
                    trace_id=ctx.trace_id,
                    deadline=time.monotonic() + 60,
                    max_calls=30,
                )
                try:
                    value = build_semantic(semantic_ctx, knowledge, deadline_seconds=60)
                    semantic = dict(
                        value, status="ready" if value["complete"] else "partial"
                    )
                except DomainError as exc:
                    semantic = dict(
                        status="degraded",
                        code=exc.code,
                        message="本地索引和Wiki已保存，语义索引未完成，可稍后重试。",
                    )
            else:
                semantic = dict(
                    status="owner_required",
                    message="本地已可检索，语义索引由负责人构建。",
                )
        draft_ids = [
            wid
            for wid in wiki["draft_ids"]
            if ctx.object("wiki", wid)["status"] == "draft"
        ]
        result = dict(
            document_id=document["id"],
            filename=document["title"],
            sha256=sha,
            source_count=len(document["source_ids"]),
            local_index=index,
            wiki_draft_ids=draft_ids,
            wiki_entry_ids=wiki["wiki_ids"],
            semantic=semantic,
            extraction=document.get("extraction"),
            deduplicated=reused,
        )
        if data.translate_to_chinese:
            from services.document_translation import request_translation

            try:
                result["translation"] = request_translation(ctx, document["id"])
            except DomainError as exc:
                result["translation"] = dict(
                    status="failed", error={"code": exc.code, "message": exc.message}
                )
        else:
            result["translation"] = dict(status="not_requested")
        state.update(status="ready", result=result, error=None, updated=time.time())
        ctx.db.event(
            ctx,
            "knowledge.pipeline",
            "finished",
            dict(
                document_id=document["id"],
                source_count=result["source_count"],
                local_chunks=index["chunks"],
                wiki_drafts=len(wiki["draft_ids"]),
                semantic_status=semantic["status"],
                duration_ms=(time.monotonic() - started) * 1000,
            ),
            span,
        )
        return result
    except Exception as exc:
        state.update(
            status="failed",
            error=dict(
                code=getattr(exc, "code", "INGESTION_FAILED"),
                message=str(exc)[:300],
                details=getattr(exc, "details", {}),
            ),
            updated=time.time(),
        )
        ctx.db.event(
            ctx,
            "knowledge.pipeline",
            "failed",
            dict(
                code=state["error"]["code"],
                duration_ms=(time.monotonic() - started) * 1000,
            ),
            span,
        )
        raise
    finally:
        state.update(busy_until=0, owner=None)
        ctx.db.put("knowledge_ingestion", ctx.project_id, state, key)


def overview(ctx, knowledge):
    ctx.require("knowledge:read")
    from rag.local_index import get as local_index

    index = local_index(ctx)
    docs = []
    for state in ctx.db.list("knowledge_ingestion", ctx.project_id):
        if state.get("deleted"):
            continue
        result = state.get("result") or {}
        docs.append(
            dict(
                entry_id=state["id"],
                filename=state["filename"],
                status=(
                    "interrupted"
                    if state["status"] == "processing"
                    and state.get("busy_until", 0) <= time.time()
                    else state["status"]
                ),
                document_id=state.get("document_id"),
                sources=result.get("source_count", 0),
                wiki_drafts=len(result.get("wiki_draft_ids", [])),
                wiki_entries=len(
                    result.get("wiki_entry_ids", result.get("wiki_draft_ids", []))
                ),
                semantic=(result.get("semantic") or {}).get("status", "pending"),
                error=state.get("error"),
                updated=state.get("updated"),
                can_retry=True,
            )
        )
    seen = {d["document_id"] for d in docs}
    for document in ctx.db.list("knowledge_document", ctx.project_id):
        if document.get("deleted"):
            continue
        if document["id"] not in seen:
            docs.append(
                dict(
                    filename=document["title"],
                    status="legacy",
                    document_id=document["id"],
                    sources=len(document["source_ids"]),
                    wiki_drafts=0,
                    semantic="pending",
                    error=None,
                    updated=None,
                )
            )
    from services.document_translation import status as translation_status

    for doc in docs:
        doc["translation"] = (
            translation_status(ctx, doc["document_id"])
            if doc.get("document_id")
            else {"status": "not_requested"}
        )
    wiki = [
        w
        for w in ctx.db.list("wiki", ctx.project_id)
        if not w.get("deleted")
        and not any(
            (ctx.db.get("source", sid, ctx.project_id) or {}).get("deleted")
            for sid in w.get("evidence", {})
        )
    ]
    return dict(
        documents=docs,
        sources=len(ctx.db.list("source", ctx.project_id)),
        local_chunks=len(index.get("chunks", {})),
        local_index_version=index.get("version"),
        wiki_published=sum(w["status"] == "published" for w in wiki),
        wiki_drafts=sum(w["status"] == "draft" for w in wiki),
    )
