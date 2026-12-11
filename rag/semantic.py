"""Optional learned embeddings, using the explicitly enabled project connection.

Only source text/query go to the provider. Vectors are cached by source/model
configuration hash; no matrices, keys or arbitrary endpoint URLs in tools.
"""

import time
import numpy as np
from schemas.contracts import StrictModel
from pydantic import Field
from services.security import DomainError
from services.model_settings import read_connection
from storage.database import digest, uid


class EmbeddingSettings(StrictModel):
    enabled: bool
    model: str = Field(min_length=1, max_length=150)
    consent_to_send_sources: bool = False


def get_settings(ctx):
    return ctx.db.get(
        "embedding_settings",
        digest(["embedding_settings", ctx.project_id]),
        ctx.project_id,
    ) or {"enabled": False}


def save(ctx, data):
    ctx.require("project:manage")
    if data.enabled and (
        not data.consent_to_send_sources
        or not ctx.object("project", ctx.project_id).get("allow_external_llm")
        or not read_connection(ctx)
    ):
        raise DomainError(
            "EMBEDDING_CONSENT_REQUIRED",
            "先启用项目模型连接，并确认将方法资料发送给该服务。",
            422,
        )
    return ctx.db.put(
        "embedding_settings",
        ctx.project_id,
        data.model_dump(),
        digest(["embedding_settings", ctx.project_id]),
    )


def embed(ctx, texts):
    settings = get_settings(ctx)
    connection = read_connection(ctx)
    if (
        not settings.get("enabled")
        or not connection
        or not ctx.object("project", ctx.project_id).get("allow_external_llm")
    ):
        raise DomainError("EMBEDDING_DISABLED", "语义向量未启用。", 422)
    from openai import OpenAI
    from model.factory import create_http_client

    key = digest(["embedding-v1", settings["model"], connection["configuration_id"]])
    result = [None] * len(texts)
    pending = {}
    for i, text in enumerate(texts):
        cache_id = digest([key, text])
        cache = ctx.db.get("embedding", cache_id, ctx.project_id)
        if cache:
            result[i] = cache["vector"]
        else:
            pending.setdefault(cache_id, dict(text=text, indices=[]))["indices"].append(
                i
            )
    items = list(pending.items())
    for offset in range(0, len(items), 32):
        ctx.consume()
        batch = items[offset : offset + 32]
        span = ctx.db.event(
            ctx,
            "embedding.call",
            "started",
            dict(
                model=settings["model"],
                text_hashes=[digest(v["text"]) for _, v in batch],
                characters=sum(len(v["text"]) for _, v in batch),
                chunks=len(batch),
            ),
        )
        call = uid()
        with ctx.db.connect() as c:
            c.execute(
                "INSERT INTO costs VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    call,
                    ctx.project_id,
                    ctx.trace_id,
                    "embedding",
                    None,
                    0,
                    None,
                    "unknown",
                    time.time(),
                ),
            )
        try:
            remaining = min(
                20, connection["timeout_seconds"], ctx.deadline - time.monotonic()
            )
            if remaining <= 0:
                raise DomainError("BUDGET_EXCEEDED", "向量构建超过本次时间预算。", 429)
            with OpenAI(
                api_key=connection["api_key"],
                base_url=connection["base_url"],
                http_client=create_http_client(remaining),
                max_retries=0,
            ) as client:
                reply = client.embeddings.create(
                    model=settings["model"], input=[v["text"] for _, v in batch]
                )
            indexed = {entry.index: entry.embedding for entry in reply.data}
            if set(indexed) != set(range(len(batch))) or len(reply.data) != len(batch):
                raise ValueError("EMBEDDING_BATCH_CONTRACT")
            dimensions = None
            records = []
            for i, (cache_id, value) in enumerate(batch):
                v = np.array(indexed[i], dtype=float)
                if (
                    v.ndim != 1
                    or not 8 <= len(v) <= 8192
                    or not np.isfinite(v).all()
                    or np.linalg.norm(v) == 0
                    or dimensions not in [None, len(v)]
                ):
                    raise ValueError("INVALID_EMBEDDING")
                dimensions = len(v)
                v = (v / np.linalg.norm(v)).tolist()
                records.append(
                    (
                        cache_id,
                        dict(
                            vector=v,
                            text_hash=digest(value["text"]),
                            embedding_version=key,
                        ),
                    )
                )
                for j in value["indices"]:
                    result[j] = v
            with ctx.db.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                for cache_id, record in records:
                    ctx.db.put(
                        "embedding", ctx.project_id, record, cache_id, connection=c
                    )
                c.execute(
                    "UPDATE costs SET input_tokens=?,status='returned' WHERE id=?",
                    (getattr(reply.usage, "prompt_tokens", None), call),
                )
                c.commit()
            ctx.db.event(
                ctx,
                "embedding.call",
                "finished",
                dict(
                    cache_ids=[k for k, _ in records],
                    dimensions=dimensions,
                    chunks=len(records),
                ),
                span,
            )
        except Exception as exc:
            ctx.db.event(
                ctx,
                "embedding.call",
                "failed",
                dict(code=getattr(exc, "code", "EMBEDDING_UNAVAILABLE")),
                span,
            )
            raise DomainError(
                "EMBEDDING_UNAVAILABLE",
                "向量服务不可用，本地关键词与哈希向量仍可检索。",
                503,
            )
    return result


def fuse(ctx, docs, ranked, query):
    """RRF; embed only previously indexed documents. Search never bulk-uploads a corpus."""
    settings = get_settings(ctx)
    if not settings.get("enabled"):
        return ranked, "bm25-hash256-v1"
    connection = read_connection(ctx)
    key = (
        digest(["embedding-v1", settings["model"], connection["configuration_id"]])
        if connection
        else ""
    )
    indexed = []
    for doc in docs:
        cache = ctx.db.get("embedding", digest([key, doc["text"]]), ctx.project_id)
        if cache:
            indexed.append((doc, cache["vector"]))
    if not indexed:
        return ranked, "bm25-hash256-v1-no-semantic-index"
    try:
        q = np.array(embed(ctx, [query])[0])
    except DomainError:
        return ranked, "bm25-hash256-v1-embedding-fallback"
    scores = []
    for doc, v in indexed:
        if len(v) == len(q):
            scores.append((float(q @ np.array(v)), doc))
    scores.sort(key=lambda t: (-t[0], t[1]["id"]))
    combined = {}
    for rank, doc in enumerate(ranked):
        combined[doc["id"]] = dict(doc, score=1 / (61 + rank))
    for rank, (cosine, doc) in enumerate(scores[:20]):
        if cosine <= 0:
            continue
        old = combined.get(
            doc["id"], dict(doc, score=0, lexical_score=0, vector_score=0)
        )
        combined[doc["id"]] = dict(
            old, score=old["score"] + 1 / (61 + rank), semantic_cosine=cosine
        )
    return (
        sorted(combined.values(), key=lambda d: (-d["score"], d["id"])),
        "bm25-embedding-rrf-v1",
    )


def build(ctx, knowledge, deadline_seconds=120):
    ctx.require("project:manage")
    docs = knowledge.documents(ctx)
    # Bounded calls per explicit rebuild; repeated requests reuse the vector cache.
    ctx.max_calls = 200
    ctx.deadline = min(ctx.deadline, time.monotonic() + deadline_seconds)
    settings = get_settings(ctx)
    connection = read_connection(ctx)
    key = (
        digest(["embedding-v1", settings.get("model"), connection["configuration_id"]])
        if connection
        else ""
    )

    def indexed(doc):
        return bool(ctx.db.get("embedding", digest([key, doc["text"]]), ctx.project_id))

    missing = [doc for doc in docs if not indexed(doc)]
    # Rebuild advances through missing chunks; repeated uploads do not get
    # stuck reusing only the first 200 entries in a larger corpus.
    embed(ctx, [d["text"] for d in missing[:200]])
    count = sum(indexed(doc) for doc in docs)
    return {
        "chunks": count,
        "built_this_request": min(len(missing), 200),
        "total_chunks": len(docs),
        "complete": count == len(docs),
    }
