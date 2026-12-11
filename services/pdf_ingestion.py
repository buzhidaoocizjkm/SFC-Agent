"""Bounded, local PDF text extraction; no OCR and no external fetches."""

import base64, hashlib
from pathlib import Path
from schemas.contracts import StrictModel
from pydantic import Field
from services.security import DomainError
from storage.database import uid


class PDFInput(StrictModel):
    title: str = Field(min_length=1, max_length=180)
    content_base64: str = Field(min_length=8, max_length=14000000)


def ingest(ctx, knowledge, data):
    ctx.require("wiki:draft")
    try:
        raw = base64.b64decode(data.content_base64, validate=True)
    except ValueError:
        raise DomainError("PDF_INVALID", "PDF编码无效。", 422)
    if len(raw) > 10 * 1024 * 1024 or not raw.startswith(b"%PDF-"):
        raise DomainError("PDF_INVALID", "仅支持10MB以内的PDF。", 422)
    folder = ctx.db.root / "knowledge" / ctx.project_id / uid()
    folder.mkdir(parents=True)
    path = folder / "source.pdf"
    path.write_bytes(raw)
    from services.pdf_extraction import run_extraction

    try:
        pages, extraction = run_extraction(path, folder)
    except DomainError as exc:
        ctx.db.event(ctx, "knowledge.pdf", "failed", dict(code=exc.code, **exc.details))
        raise
    from rag.vector_store import SOURCE_LIMIT

    if len(ctx.db.list("source", ctx.project_id)) + len(pages) > SOURCE_LIMIT:
        raise DomainError(
            "SOURCE_LIMIT", f"PDF页数会超过当前项目{SOURCE_LIMIT}条来源片段上限。", 422
        )
    digest = hashlib.sha256(raw).hexdigest()
    refs = []
    for page in pages:
        from storage.database import digest as object_digest

        item = knowledge.add_source(
            ctx,
            data.title + f" · 第{page['page']}页",
            page["text"],
            f"pdf-sha256:{digest};page:{page['page']}",
            source_id=object_digest(
                ["raw-pdf-page", ctx.project_id, digest, page["page"]]
            ),
        )
        refs.append(item["id"])
    doc = ctx.db.put(
        "knowledge_document",
        ctx.project_id,
        {
            "title": data.title,
            "sha256": digest,
            "raw_path": str(path.relative_to(ctx.db.root)),
            "source_ids": refs,
            "text_pages": len(refs),
            "extraction": extraction,
        },
    )
    ctx.db.event(
        ctx,
        "knowledge.pdf",
        "finished",
        {"document_id": doc["id"], "pages": len(refs), "sha256": digest},
    )
    return {
        "document_id": doc["id"],
        "pages": len(refs),
        "source_ids": refs,
        "extraction": extraction,
    }


def document_wiki(ctx, knowledge, document_id):
    """Source-linked excerpts spanning all text pages; never auto-published claims."""
    from schemas.contracts import WikiInput, WikiClaim

    ctx.require("wiki:draft")
    document = ctx.object("knowledge_document", document_id)
    drafts = []
    for start in range(0, len(document["source_ids"]), 20):
        sources = [
            ctx.object("source", sid)
            for sid in document["source_ids"][start : start + 20]
        ]
        from storage.database import digest

        link_id = digest(
            ["document-wiki", document_id, start, [s["hash"] for s in sources]]
        )
        existing = ctx.db.get("document_wiki_link", link_id, ctx.project_id)
        if existing and ctx.db.get("wiki", existing["wiki_id"], ctx.project_id):
            drafts.append(existing["wiki_id"])
            continue
        data = WikiInput(
            title=document["title"][:140]
            + f" · 证据摘录 {start+1}–{start+len(sources)}",
            body="自动原文摘录，非全文综述；发布前需审核。\n\n"
            + "\n\n".join(
                "### " + s["title"][:60] + "\n" + s["text"][:300] for s in sources
            ),
            evidence={s["id"]: s["hash"] for s in sources},
            claims=[
                WikiClaim(
                    text=s["text"][:300],
                    source_id=s["id"],
                    source_hash=s["hash"],
                    locator=s["locator"],
                    supporting_text=s["text"][:300],
                )
                for s in sources
            ],
        )
        draft = knowledge.draft_wiki(ctx, data)
        ctx.db.put(
            "document_wiki_link",
            ctx.project_id,
            dict(document_id=document_id, wiki_id=draft["id"]),
            link_id,
        )
        drafts.append(draft["id"])
    statuses = {wid: ctx.object("wiki", wid)["status"] for wid in drafts}
    return {
        "document_id": document_id,
        "wiki_ids": drafts,
        "draft_ids": [wid for wid in drafts if statuses[wid] == "draft"],
        "status": (
            next(iter(set(statuses.values())))
            if len(set(statuses.values())) == 1
            else "mixed"
        ),
        "published": bool(drafts) and all(s == "published" for s in statuses.values()),
    }
