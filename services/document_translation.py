"""Durable original-linked Chinese translation, independent of raw ingestion."""

import json, re, time
from pathlib import Path
from storage.database import digest, uid, canonical
from services.security import DomainError

PROMPT = Path(__file__).resolve().parents[1] / "prompts/document_translation.txt"


def identifier(ctx, document_id):
    return digest(
        [
            "document-translation-v09",
            ctx.project_id,
            document_id,
            "zh-CN",
            digest(PROMPT.read_text(encoding="utf-8")),
        ]
    )


def create_once(ctx, key, value):
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE id=? AND kind='document_translation' AND project_id=?",
            (key, ctx.project_id),
        ).fetchone()
        result = (
            json.loads(row["data"])
            if row
            else ctx.db.put(
                "document_translation", ctx.project_id, value, key, connection=c
            )
        )
        c.commit()
    return result


def status(ctx, document_id):
    ctx.require("knowledge:read")
    item = ctx.db.get(
        "document_translation", identifier(ctx, document_id), ctx.project_id
    )
    if not item:
        return {"status": "not_requested", "completed_parts": 0, "total_parts": 0}
    value = {
        k: item.get(k)
        for k in [
            "id",
            "document_id",
            "status",
            "job_id",
            "error",
            "updated",
            "wiki_ids",
            "markdown_path",
        ]
    }
    value.update(
        completed_parts=sum(bool(p.get("translated_source_id")) for p in item["parts"]),
        total_parts=len(item["parts"]),
    )
    if item.get("job_id"):
        with ctx.db.connect() as c:
            job = c.execute(
                "SELECT status,error FROM jobs WHERE id=? AND project_id=?",
                (item["job_id"], ctx.project_id),
            ).fetchone()
        if job and job["status"] in ["queued", "running", "failed", "cancelled"]:
            value["status"] = job["status"]
            if job["error"]:
                value["error"] = json.loads(job["error"])
    value["download_available"] = bool(item.get("markdown_path"))
    return value


def request_translation(ctx, document_id):
    ctx.require("wiki:draft")
    document = ctx.object("knowledge_document", document_id)
    key = identifier(ctx, document_id)
    existing = ctx.db.get("document_translation", key, ctx.project_id)
    if not existing:
        sources = [ctx.object("source", sid) for sid in document["source_ids"]]
        sample = " ".join(s["text"][:1500] for s in sources[:3])
        if len(re.findall(r"[A-Za-z]", sample)) <= len(
            re.findall(r"[\u4e00-\u9fff]", sample)
        ):
            create_once(
                ctx,
                key,
                dict(
                    document_id=document_id,
                    parts=[],
                    status="not_needed",
                    updated=time.time(),
                ),
            )
            return status(ctx, document_id)
        from rag.chunking import chunks

        parts = [
            dict(
                source_id=s["id"], source_hash=s["hash"], start=p["start"], end=p["end"]
            )
            for s in sources
            for p in chunks(s["text"], max_chars=1200, overlap=0)
        ]
        existing = dict(
            document_id=document_id,
            title=document["title"],
            target_language="zh-CN",
            parts=parts,
            status="awaiting_model",
            error=None,
            updated=time.time(),
        )
        existing = create_once(ctx, key, existing)
    if existing["status"] in ["completed", "not_needed"]:
        return status(ctx, document_id)
    from services.model_settings import status as model_status

    config = model_status(ctx)
    if (
        not ctx.object("project", ctx.project_id).get("allow_external_llm")
        or not config.get("enabled")
        or not config.get("configured")
    ):
        return status(ctx, document_id)
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE id=? AND kind='document_translation' AND project_id=?",
            (key, ctx.project_id),
        ).fetchone()
        item = json.loads(row["data"])
        if item["status"] in ["completed", "not_needed"]:
            c.commit()
            return status(ctx, document_id)
        job = c.execute(
            "SELECT * FROM jobs WHERE task_key=?", ("translation:" + key,)
        ).fetchone()
        if job and job["status"] in ["queued", "running"]:
            c.commit()
            return status(ctx, document_id)
        if job:
            jid = job["id"]
            c.execute(
                "UPDATE jobs SET status='queued',error=NULL,ended=NULL,attempt=0,created=?,actor_id=?,trace_id=? WHERE id=?",
                (time.time(), ctx.user_id, ctx.trace_id, jid),
            )
        else:
            jid = uid()
            c.execute(
                "INSERT INTO jobs(id,project_id,actor_id,task_key,payload_hash,status,created,trace_id,kind,checkpoint) VALUES(?,?,?,?,?,'queued',?,?,'translation',?)",
                (
                    jid,
                    ctx.project_id,
                    ctx.user_id,
                    "translation:" + key,
                    digest(item["parts"]),
                    time.time(),
                    ctx.trace_id,
                    canonical({"translation_id": key}),
                ),
            )
        item.update(status="queued", job_id=jid, error=None, updated=time.time())
        ctx.db.put("document_translation", ctx.project_id, item, key, connection=c)
        c.commit()
    return status(ctx, document_id)


def render_markdown(ctx, item):
    lines = [
        "# " + item["title"] + " · 中英对照",
        "机器译文，需结合原文核对；原文与页码均保留。",
    ]
    for part in item["parts"]:
        source = ctx.object("source", part["source_id"])
        lines += [
            "## " + source["title"] + f" · 字符 {part['start']+1}–{part['end']}",
            source["locator"],
            "### 原文",
            source["text"][part["start"] : part["end"]],
            "### 中文译文",
        ]
        if part.get("translated_source_id"):
            lines.append(ctx.object("source", part["translated_source_id"])["text"])
        else:
            lines.append("（待翻译）")
    folder = ctx.db.root / "knowledge" / ctx.project_id / item["id"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "translation_zh.md"
    temp = folder / "translation_zh.tmp"
    temp.write_text("\n\n".join(lines), encoding="utf-8")
    temp.replace(path)
    from services.analysis import file_hash

    return str(path.relative_to(ctx.db.root)), file_hash(path)
