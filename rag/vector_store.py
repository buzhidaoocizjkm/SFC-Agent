"""Demo-compatible name; project-scoped BM25 + local hashed-vector retrieval.

The default vectors are deterministic token hash features, NOT learned semantic
embeddings. No cloud embedding calls or claims of semantic recall are made.
"""

import hashlib
import math
import re
from collections import Counter
import numpy as np

from services.security import DomainError
from storage.database import digest

SOURCE_LIMIT = 10000


def tokens(text):
    terms = re.findall(r"[a-zA-Z][a-zA-Z0-9_²√.-]*|[\u4e00-\u9fff]", text.lower())
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    terms += [chinese[i : i + 2] for i in range(len(chinese) - 1)]
    return terms


def vector(terms):
    v = np.zeros(256)
    for token, count in Counter(terms).items():
        v[int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % 256] += math.log1p(
            count
        )
    norm = np.linalg.norm(v)
    return v / norm if norm else v


class VectorStoreService:
    def __init__(self, db):
        self.db = db

    def add_source(self, ctx, title, text, locator, *, source_id=None, metadata=None):
        ctx.require("wiki:draft")
        if source_id:
            old = self.db.get("source", source_id, ctx.project_id)
            if old:
                return old
        if len(self.db.list("source", ctx.project_id)) >= SOURCE_LIMIT:
            raise DomainError(
                "SOURCE_LIMIT", f"每项目最多{SOURCE_LIMIT}个来源片段。", 429
            )
        result = self.db.put(
            "source",
            ctx.project_id,
            {
                "title": title,
                "text": text,
                "locator": locator,
                "hash": digest([title, text, locator]),
                **(metadata or {}),
            },
            source_id,
        )
        self.db.put(
            "source_version",
            ctx.project_id,
            result,
            digest([result["id"], result["hash"]]),
        )
        self.db.event(
            ctx,
            "knowledge.ingest",
            "finished",
            {"source_id": result["id"], "source_hash": result["hash"]},
        )
        return result

    def replace_source(self, ctx, source_id, data):
        ctx.require("wiki:publish")
        old = ctx.object("source", source_id)
        if old["hash"] != data.expected_hash:
            raise DomainError("SOURCE_CHANGED", "来源已被修改。")
        value = {
            "title": data.title,
            "text": data.text,
            "locator": data.locator,
            "hash": digest([data.title, data.text, data.locator]),
        }
        self.db.put(
            "source_version", ctx.project_id, old, digest([source_id, old["hash"]])
        )
        result = self.db.put("source", ctx.project_id, value, source_id)
        self.db.put(
            "source_version",
            ctx.project_id,
            result,
            digest([source_id, result["hash"]]),
        )
        for wiki in self.db.list("wiki", ctx.project_id):
            if source_id in wiki["evidence"]:
                wiki["status"] = "stale"
                self.db.put("wiki", ctx.project_id, wiki, wiki["id"])
        self.db.event(
            ctx,
            "knowledge.replace",
            "finished",
            {"source_id": source_id, "source_hash": result["hash"]},
        )
        return result

    def draft_wiki(self, ctx, data):
        ctx.require("wiki:draft")
        for source_id, version in data.evidence.items():
            source = ctx.object("source", source_id)
            if source["hash"] != version:
                raise DomainError("STALE_EVIDENCE", "Wiki证据版本已变化。")
        for claim in data.claims:
            source = ctx.object("source", claim.source_id)
            if (
                data.evidence.get(claim.source_id) != claim.source_hash
                or source["hash"] != claim.source_hash
                or claim.supporting_text not in source["text"]
            ):
                raise DomainError(
                    "CLAIM_EVIDENCE_MISMATCH",
                    "claim需指向已引用版本，supporting_text必须来自原文；发布前仍需人工语义审核。",
                    422,
                )
        value = data.model_dump()
        conflicts = []
        for existing in self.db.list("wiki", ctx.project_id):
            if existing.get("status") != "published":
                continue
            for old_claim in existing.get("claims", []):
                for claim in value.get("claims", []):
                    if (
                        claim["model_id"]
                        and (claim["model_id"], claim["metric"], claim["atlas"])
                        == (
                            old_claim.get("model_id"),
                            old_claim.get("metric"),
                            old_claim.get("atlas"),
                        )
                        and claim["text"] != old_claim["text"]
                    ):
                        conflicts.append(
                            {
                                "wiki_id": existing["id"],
                                "reason": "同范围存在不同表述，请审核是否冲突。",
                            }
                        )
        value["review_flags"] = conflicts
        value["status"] = "draft"
        result = self.db.put("wiki", ctx.project_id, value)
        self.db.event(
            ctx,
            "wiki.draft",
            "finished",
            {"wiki_id": result["id"], "evidence": value["evidence"]},
        )
        return result

    def suggest_draft(self, ctx, source_id):
        from schemas.contracts import WikiInput, WikiClaim

        source = ctx.object("source", source_id)
        data = WikiInput(
            title="来源摘录：" + source["title"][:170],
            body="自动摘录草稿，发布前需人工核对：\n" + source["text"][:6000],
            evidence={source_id: source["hash"]},
            claims=[
                WikiClaim(
                    text=source["text"][:1000],
                    source_id=source_id,
                    source_hash=source["hash"],
                    locator=source["locator"],
                    supporting_text=source["text"][:1000],
                )
            ],
        )
        return self.draft_wiki(ctx, data)

    def publish_wiki(self, ctx, wiki_id):
        ctx.require("wiki:publish")
        page = ctx.object("wiki", wiki_id)
        if page.get("deleted"):
            raise DomainError("NOT_FOUND", "Wiki已删除。", 404)
        for source_id, version in page["evidence"].items():
            if ctx.object("source", source_id)["hash"] != version:
                raise DomainError("STALE_EVIDENCE", "发布前证据已变化。")
        page.update(status="published", reviewed_by=ctx.user_id)
        self.db.put(
            "wiki_version",
            ctx.project_id,
            page,
            digest([page["id"], page["body"], page.get("claims", [])]),
        )
        self.db.event(ctx, "wiki.publish", "finished", {"wiki_id": wiki_id})
        return self.db.put("wiki", ctx.project_id, page, wiki_id)

    def documents(self, ctx):
        ctx.require("knowledge:read")
        sources = [
            s for s in self.db.list("source", ctx.project_id) if not s.get("deleted")
        ]
        current = {s["id"]: s for s in sources}
        docs = []
        for source in sources:
            if source.get("wiki_note_id"):
                continue
            if source.get("kind") == "machine_translation":
                original = current.get(source.get("original_source_id"))
                if not original or original["hash"] != source.get(
                    "original_source_hash"
                ):
                    continue
            from rag.chunking import chunks

            for i, chunk in enumerate(chunks(source["text"])):
                docs.append(
                    {
                        "id": source["id"] + ":" + str(i),
                        "source_id": source["id"],
                        "source_hash": source["hash"],
                        "title": source["title"],
                        "text": chunk["text"],
                        "index_text": chunk["index_text"],
                        "character_range": [chunk["start"], chunk["end"]],
                        "locator": source["locator"]
                        + f";chars:{chunk['start']+1}-{chunk['end']}",
                        "kind": source.get("kind", "raw"),
                        "original_source_id": source.get("original_source_id"),
                    }
                )
        for wiki in self.db.list("wiki", ctx.project_id):
            from services.knowledge_access import valid_wiki

            if not valid_wiki(ctx, wiki):
                continue
            from rag.chunking import chunks

            for i, chunk in enumerate(chunks(wiki["body"])):
                docs.append(
                    {
                        "id": wiki["id"] if i == 0 else wiki["id"] + ":" + str(i),
                        "source_id": wiki["id"],
                        "source_hash": digest(wiki["body"]),
                        "title": wiki["title"],
                        "text": chunk["text"],
                        "index_text": chunk["index_text"],
                        "character_range": [chunk["start"], chunk["end"]],
                        "locator": "wiki:"
                        + wiki["id"]
                        + f";chars:{chunk['start']+1}-{chunk['end']}",
                        "kind": (
                            "reviewed_wiki"
                            if wiki["status"] == "published"
                            else "draft_wiki"
                        ),
                        "review_status": wiki["status"],
                        "evidence": wiki["evidence"],
                    }
                )
        return docs

    def search(self, ctx, query, k=5, source_ids=None):
        ctx.require("knowledge:read")
        if not 1 <= k <= 10:
            raise DomainError("INVALID_K", "k应在1–10。", 422)
        # Filter ownership BEFORE scoring; stale Wiki is excluded again by source hash.
        docs = self.documents(ctx)
        if source_ids is not None:
            docs = [d for d in docs if d["source_id"] in source_ids]
        from rag.local_index import get as local_index

        persisted = local_index(ctx).get("chunks", {})
        from rag.chunking import expand_query, clean

        query_terms = tokens(expand_query(query))
        qv = vector(query_terms)
        corpus = [
            tokens(d["title"] + " " + d.get("index_text", d["text"])) for d in docs
        ]
        df = Counter(t for ts in corpus for t in set(ts))
        avg = sum(map(len, corpus)) / max(1, len(corpus))
        ranked = []
        for d, ts in zip(docs, corpus):
            counts = Counter(ts)
            score = 0
            overlap = set(query_terms) & set(ts)
            if not any(len(t) >= 2 or t in {"r", "z"} for t in overlap):
                continue
            for t in set(query_terms):
                f = counts[t]
                if f:
                    score += (
                        math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
                        * f
                        * 2.2
                        / (f + 1.2 * (0.25 + 0.75 * len(ts) / max(1, avg)))
                    )
            cached = persisted.get(d["id"], {})
            dv = (
                np.array(cached["vector"])
                if cached.get("text_hash")
                == digest([d["title"], d["text"], d.get("index_text", d["text"])])
                else vector(ts)
            )
            cosine = float(qv @ dv)
            exact = clean(query).lower() in clean(d["text"]).lower()
            title_hits = len(set(query_terms) & set(tokens(d["title"])))
            d = dict(
                d,
                lexical_score=score,
                vector_score=cosine,
                score=score + 0.25 * cosine + 2 * exact + min(2, title_hits * 0.15),
            )
            ranked.append(d)
        ranked.sort(key=lambda d: (-d["score"], d["id"]))
        from rag.semantic import fuse

        ranked, retriever_version = fuse(ctx, docs, ranked, query)
        # Prefer distinct source passages over overlapping copies of the same text.
        selected = []
        for item in ranked:
            if any(
                item["source_id"] == p["source_id"]
                and set(tokens(item["text"]))
                and len(set(tokens(item["text"])) & set(tokens(p["text"])))
                / max(1, len(set(tokens(item["text"]))))
                > 0.85
                for p in selected
            ):
                continue
            selected.append(dict(item, excerpt=clean(item["text"])))
            if len(selected) >= k:
                break
        self.db.event(
            ctx,
            "rag.retrieve",
            "finished",
            {
                "query": query,
                "retriever_version": retriever_version,
                "candidate_ids": [d["id"] for d in ranked[:20]],
                "selected_ids": [d["id"] for d in selected],
            },
        )
        return selected
