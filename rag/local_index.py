"""Persistent local hash vectors; separate from optional learned embeddings."""

import time
from storage.database import digest
from rag.vector_store import tokens, vector

VERSION = "bm25-paragraph-bilingual-hash256-v2"


def identifier(ctx):
    return digest(["local-retrieval-index", ctx.project_id])


def get(ctx):
    return ctx.db.get("local_index", identifier(ctx), ctx.project_id) or {"chunks": {}}


def build(ctx, knowledge):
    ctx.require("wiki:draft")
    docs = knowledge.documents(ctx)
    previous = get(ctx).get("chunks", {})
    chunks = {}
    for doc in docs:
        text_hash = digest(
            [doc["title"], doc["text"], doc.get("index_text", doc["text"])]
        )
        old = previous.get(doc["id"], {})
        chunks[doc["id"]] = dict(
            text_hash=text_hash,
            source_hash=doc["source_hash"],
            vector=(
                old["vector"]
                if old.get("text_hash") == text_hash
                else vector(
                    tokens(doc["title"] + " " + doc.get("index_text", doc["text"]))
                ).tolist()
            ),
        )
    value = ctx.db.put(
        "local_index",
        ctx.project_id,
        dict(version=VERSION, dimensions=256, chunks=chunks, updated=time.time()),
        identifier(ctx),
    )
    ctx.db.event(
        ctx,
        "rag.index",
        "finished",
        dict(chunks=len(chunks), dimensions=256, version=VERSION),
    )
    return dict(chunks=len(chunks), version=value["version"], dimensions=256)
