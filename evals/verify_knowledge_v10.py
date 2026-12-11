"""Real English PDF ingestion and scoped Chinese term retrieval. No LLM quality claim."""

import argparse
import base64
import hashlib
import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from api.main import create_app


def main(path, output):
    path = Path(path)
    raw = path.read_bytes()
    with tempfile.TemporaryDirectory(prefix="sfc-knowledge-v10-") as temp:
        app = create_app(temp)
        user = app.state.db.issue_user("real_pdf_retrieval_check")
        headers = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as c:

            def post(url, body):
                response = c.post(url, json=body, headers=headers)
                response.raise_for_status()
                return response.json()

            pid = post("/projects", {"name": "English PDF Chinese search"})["id"]
            base = "/projects/" + pid
            result = post(
                base + "/knowledge/documents",
                {
                    "filename": path.name,
                    "content_base64": base64.b64encode(raw).decode(),
                    "translate_to_chinese": False,
                },
            )
            queries = []
            for query, terms in [
                ("导航通信", ["navigation"]),
                ("搜索信息", ["search information"]),
                ("随机游走", ["random walk", "diffusion"]),
            ]:
                hits = post(
                    base + "/tools",
                    {
                        "tool": "retrieve_evidence",
                        "arguments": {
                            "query": query,
                            "k": 5,
                            "document_id": result["document_id"],
                        },
                    },
                )["evidence"]
                found = any(
                    any(t in h.get("excerpt", h["text"]).lower() for t in terms)
                    for h in hits
                )
                assert found, (query, [h["locator"] for h in hits])
                assert all("chars:" in h["locator"] for h in hits)
                queries.append(
                    {
                        "query": query,
                        "term_hit_at_5": found,
                        "locators": [h["locator"] for h in hits],
                    }
                )
            report = {
                "scope": "actual_English_PDF_and_three_scoped_Chinese_term_queries",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "source_pages": result["source_count"],
                "extraction": result["extraction"],
                "queries": queries,
                "external_model_calls": 0,
                "semantic_answer_correctness_evaluated": False,
                "translation_quality_evaluated": False,
            }
    Path(output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--output", default="evals/v1_0_real_pdf_retrieval.json")
    args = parser.parse_args()
    main(args.file, args.output)
