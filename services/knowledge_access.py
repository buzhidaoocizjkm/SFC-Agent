"""One project-scoped catalogue and paged reader for papers, Wiki and notes."""

import re
from storage.database import digest
from services.security import DomainError


def valid_wiki(ctx, wiki):
    return bool(
        not wiki.get("deleted")
        and wiki.get("status") in ["draft", "published"]
        and all(
            (s := ctx.db.get("source", sid, ctx.project_id))
            and not s.get("deleted")
            and s["hash"] == h
            for sid, h in wiki.get("evidence", {}).items()
        )
    )


def catalogue(ctx, limit=50):
    ctx.require("knowledge:read")
    documents = [
        d
        for d in ctx.db.list("knowledge_document", ctx.project_id)
        if not d.get("deleted")
    ]
    entries = [
        dict(
            kind="document",
            object_id=d["id"],
            title=d["title"],
            status="ready",
            source_count=len(d["source_ids"]),
        )
        for d in reversed(documents)
    ]
    entries.extend(
        dict(kind="wiki", object_id=w["id"], title=w["title"], status=w["status"])
        for w in reversed(ctx.db.list("wiki", ctx.project_id))
        if valid_wiki(ctx, w)
    )
    doc_sources = {s for d in documents for s in d["source_ids"]}
    entries.extend(
        dict(kind="source", object_id=s["id"], title=s["title"], status="source")
        for s in reversed(ctx.db.list("source", ctx.project_id))
        if s["id"] not in doc_sources
        and not s.get("deleted")
        and s.get("kind") != "machine_translation"
        and not s.get("wiki_note_id")
    )
    return {
        "entries": entries[:limit],
        "total": len(entries),
        "truncated": len(entries) > limit,
    }


def read(ctx, request):
    ctx.require("knowledge:read")
    ref = request.reference
    obj = ctx.object(
        "knowledge_document" if ref.kind == "document" else ref.kind, ref.object_id
    )
    if obj.get("deleted"):
        raise DomainError("NOT_FOUND", "资料已删除。", 404)
    if ref.kind == "wiki":
        if not valid_wiki(ctx, obj):
            raise DomainError("STALE_EVIDENCE", "Wiki来源已变化，请更新后读取。")
        sources = [
            dict(
                id=obj["id"],
                title=obj["title"],
                text=obj["body"],
                hash=digest(obj["body"]),
                locator="wiki:" + obj["id"],
                kind="reviewed_wiki" if obj["status"] == "published" else "draft_wiki",
                review_status=obj["status"],
                evidence=obj.get("evidence", {}),
            )
        ]
    elif ref.kind == "document":
        sources = [
            s
            for sid in obj["source_ids"]
            if (s := ctx.db.get("source", sid, ctx.project_id)) and not s.get("deleted")
        ]
    else:
        if obj.get("wiki_note_id"):
            raise DomainError(
                "USE_WIKI_REFERENCE", "请通过对应 Wiki 读取笔记最新内容。", 422
            )
        if obj.get("kind") == "machine_translation":
            original = ctx.db.get(
                "source", obj.get("original_source_id"), ctx.project_id
            )
            if (
                not original
                or original.get("deleted")
                or original["hash"] != obj.get("original_source_hash")
            ):
                raise DomainError("STALE_EVIDENCE", "译文来源已变化，请重新翻译。")
        sources = [obj]
    offset = request.offset
    budget = request.max_chars
    cursor = 0
    used = 0
    out = []
    total = sum(len(s["text"]) for s in sources)
    for source in sources:
        end = cursor + len(source["text"])
        if end <= offset:
            cursor = end
            continue
        local = max(0, offset - cursor)
        value = source["text"][local : local + budget - used]
        if value:
            out.append(
                dict(
                    source_id=source["id"],
                    source_hash=source["hash"],
                    title=source["title"],
                    text=value,
                    excerpt=value,
                    locator=source["locator"] + f";chars:{local+1}-{local+len(value)}",
                    kind=source.get("kind", "raw"),
                    review_status=source.get("review_status", "original"),
                )
            )
            used += len(value)
        cursor = end
        if used >= budget or len(out) >= 10:
            break
    position = offset + used
    return {
        "reference": ref.model_dump(),
        "title": obj.get("title", ""),
        "evidence": out,
        "total_characters": total,
        "next_offset": position if position < total else None,
        "truncated": position < total,
    }


def explicit_request(message):
    return bool(
        re.search(
            r"知识库|wiki|维基|资料库|(?:这篇|这份|上传的|保存的|添加的).{0,20}(?:论文|文献|文档|资料|pdf)|《[^》]+》",
            message,
            re.I,
        )
    )


def named_refs(ctx, message):
    quoted = re.findall(r"《([^》]+)》", message)
    items = catalogue(ctx, 100)["entries"]
    result = []
    for entry in items:
        title = entry["title"]
        stem = re.sub(r"\.(pdf|txt|md)$", "", title, flags=re.I)
        if (
            any(q.casefold() in title.casefold() for q in quoted)
            or len(stem) >= 4
            and stem.casefold() in message.casefold()
        ):
            result.append({k: entry[k] for k in ["kind", "object_id"]})
    # A named paper wins over the automatic per-page Wiki excerpts.
    docs = [r for r in result if r["kind"] == "document"]
    return (docs or result)[:3]


def relevant(ctx, gateway, message, refs=None, models=None):
    import asyncio

    refs = refs or named_refs(ctx, message)
    explicit = bool(refs or explicit_request(message))
    library = catalogue(ctx, 50)
    if not explicit and not any(
        e["kind"] in ["document", "wiki"] for e in library["entries"]
    ):
        return {}
    evidence = []
    reads = []
    if refs:
        for ref in refs[:3]:
            value = asyncio.run(
                gateway.call(ctx, "read_knowledge", dict(reference=ref, max_chars=1200))
            )
            evidence.extend(value["evidence"])
            reads.append(
                {
                    k: value[k]
                    for k in [
                        "reference",
                        "total_characters",
                        "next_offset",
                        "truncated",
                    ]
                }
            )
    else:
        query = message[:1600]
        if models:
            query += " " + " ".join(models)
        value = asyncio.run(
            gateway.call(ctx, "retrieve_evidence", dict(query=query[:2000], k=5))
        )
        evidence = value["evidence"]
    result = {
        "explicit": explicit,
        "reads": reads,
        "catalogue": (
            library["entries"]
            if explicit and re.search(r"有哪些|有什么|列出|清单|能读", message)
            else []
        ),
        "evidence": [
            dict(e, text=e["text"][:1200], excerpt=e.get("excerpt", e["text"])[:1200])
            for e in evidence[:5]
        ],
    }
    ctx.db.event(
        ctx,
        "knowledge.context",
        "finished",
        {"sources": [e["source_id"] for e in result["evidence"]], "explicit": explicit},
    )
    return result


def wiki_hash(value):
    return digest(
        [value["title"], value["body"], value.get("evidence", {}), value.get("status")]
    )


def edit_wiki(ctx, knowledge, wid, data):
    ctx.require("wiki:draft")
    page = ctx.object("wiki", wid)
    if page.get("deleted"):
        raise DomainError("NOT_FOUND", "Wiki已删除。", 404)
    if data.expected_hash != wiki_hash(page):
        raise DomainError("WIKI_CHANGED", "Wiki已被更新，请重新载入后修改。")
    if not data.title.strip() or not data.body.strip():
        raise DomainError("WIKI_CONTENT_REQUIRED", "标题和内容不能为空。", 422)
    ctx.db.put("wiki_version", ctx.project_id, page, digest([wid, wiki_hash(page)]))
    page.update(
        title=data.title.strip(),
        body=data.body,
        status="draft",
        claims=[],
        updated_by=ctx.user_id,
    )
    value = ctx.db.put("wiki", ctx.project_id, page, wid)
    from rag.local_index import build

    build(ctx, knowledge)
    return dict(value, content_hash=wiki_hash(value))


def delete_wiki(ctx, knowledge, wid, deleted=True):
    ctx.require("wiki:draft")
    value = ctx.object("wiki", wid)
    value["deleted"] = deleted
    ctx.db.put("wiki", ctx.project_id, value, wid)
    for sid in value.get("evidence", {}):
        source = ctx.db.get("source", sid, ctx.project_id)
        if source and source.get("wiki_note_id") == wid:
            source["deleted"] = deleted
            ctx.db.put("source", ctx.project_id, source, sid)
    from rag.local_index import build

    build(ctx, knowledge)
    return {"id": wid, "deleted": deleted, "reversible": True}


def create_note(ctx, knowledge, data):
    from schemas.contracts import WikiInput

    if not data.title.strip() or not data.text.strip() or len(data.text) > 10000:
        raise DomainError("INVALID_NOTE", "请填写标题和内容，笔记最多10000字。", 422)
    source = knowledge.add_source(
        ctx,
        data.title,
        data.text,
        data.locator,
        metadata={"kind": "project_note", "actor_id": ctx.user_id},
    )
    page = knowledge.draft_wiki(
        ctx,
        WikiInput(
            title=data.title, body=data.text, evidence={source["id"]: source["hash"]}
        ),
    )
    source["wiki_note_id"] = page["id"]
    ctx.db.put("source", ctx.project_id, source, source["id"])
    return page
