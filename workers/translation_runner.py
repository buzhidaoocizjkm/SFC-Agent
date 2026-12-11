"""Four chunks per lease cycle; resumable and fair to queued SFC jobs."""

import json, time
from agent.agents.reporter import ReporterAgent
from rag.vector_store import VectorStoreService
from services.security import DomainError
from storage.database import digest
from services.document_translation import render_markdown


def run(worker, job, ctx):
    ctx.require("wiki:draft")
    key = json.loads(job["checkpoint"])["translation_id"]
    item = ctx.object("document_translation", key)
    knowledge = VectorStoreService(ctx.db)
    from services.model_settings import status as model_status

    if not ctx.object("project", ctx.project_id).get(
        "allow_external_llm"
    ) or not model_status(ctx).get("enabled"):
        raise DomainError("TRANSLATION_MODEL_REQUIRED", "请启用模型连接后继续翻译。")

    def check():
        ctx.require("wiki:draft")
        worker.check_lease(job["id"], job["attempt"])

    def save():
        check()
        item["updated"] = time.time()
        with ctx.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            live = c.execute(
                "SELECT worker_id,attempt,status FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()
            if (
                live["worker_id"] != worker.worker_id
                or live["attempt"] != job["attempt"]
                or live["status"] != "running"
            ):
                raise DomainError("LEASE_LOST", "翻译保存时租约发生变化。")
            ctx.db.put("document_translation", ctx.project_id, item, key, connection=c)
            c.commit()

    for part in [p for p in item["parts"] if not p.get("translated_source_id")][:4]:
        check()
        source = ctx.object("source", part["source_id"])
        if source["hash"] != part["source_hash"]:
            raise DomainError("STALE_EVIDENCE", "原文已更新，请重新导入文档后翻译。")
        tid = digest(
            ["translation-part", key, part["source_id"], part["start"], part["end"]]
        )
        translated = ctx.db.get("source", tid, ctx.project_id)
        if not translated:
            text = ReporterAgent().translate_chunk(
                ctx, source["text"][part["start"] : part["end"]], source["locator"]
            )
            check()
            translated = knowledge.add_source(
                ctx,
                source["title"] + " · 中文译文",
                text,
                source["locator"]
                + f";chars:{part['start']+1}-{part['end']};translation:zh-CN",
                source_id=tid,
                metadata=dict(
                    kind="machine_translation",
                    language="zh-CN",
                    original_source_id=source["id"],
                    original_source_hash=source["hash"],
                    translation_id=key,
                ),
            )
        part["translated_source_id"] = translated["id"]
        save()
    check()
    from rag.local_index import build

    build(ctx, knowledge)
    done = all(p.get("translated_source_id") for p in item["parts"])
    if done:
        from schemas.contracts import WikiInput, WikiClaim

        wiki_ids = []
        for start in range(0, len(item["parts"]), 20):
            link_id = digest(["translation-wiki", key, start])
            link = ctx.db.get("translation_wiki_link", link_id, ctx.project_id)
            if link:
                wiki_ids.append(link["wiki_id"])
                continue
            rows = [
                (
                    p,
                    ctx.object("source", p["source_id"]),
                    ctx.object("source", p["translated_source_id"]),
                )
                for p in item["parts"][start : start + 20]
            ]
            draft = knowledge.draft_wiki(
                ctx,
                WikiInput(
                    title=item["title"][:130] + f" · 中文译文摘录 {start+1}",
                    body="机器译文摘录，非全文综述；发布前需结合原文审核。\n\n"
                    + "\n\n".join(
                        t["text"][:300] + "\n来源：" + t["locator"] for p, s, t in rows
                    ),
                    evidence={s["id"]: s["hash"] for p, s, t in rows},
                    claims=[
                        WikiClaim(
                            text=t["text"][:300],
                            source_id=s["id"],
                            source_hash=s["hash"],
                            locator=t["locator"],
                            supporting_text=s["text"][
                                p["start"] : min(p["end"], p["start"] + 1000)
                            ],
                        )
                        for p, s, t in rows
                    ],
                ),
            )
            ctx.db.put(
                "translation_wiki_link",
                ctx.project_id,
                {"wiki_id": draft["id"]},
                link_id,
            )
            wiki_ids.append(draft["id"])
        item["wiki_ids"] = wiki_ids
    item["markdown_path"], item["markdown_sha256"] = render_markdown(ctx, item)
    item.update(status="completed" if done else "queued", error=None)
    save()
    with ctx.db.connect() as c:
        c.execute(
            "UPDATE jobs SET status=?,ended=?,created=?,attempt=0 WHERE id=? AND worker_id=? AND attempt=? AND status='running'",
            (
                item["status"],
                time.time() if done else None,
                time.time(),
                job["id"],
                worker.worker_id,
                job["attempt"],
            ),
        )
    ctx.db.event(
        ctx,
        "knowledge.translation",
        "finished" if done else "progress",
        {
            "document_id": item["document_id"],
            "completed_parts": sum(
                bool(p.get("translated_source_id")) for p in item["parts"]
            ),
            "total_parts": len(item["parts"]),
        },
    )
