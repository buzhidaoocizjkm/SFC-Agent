"""User-selected local PDF→full ingestion→index→Wiki→retrieval, temporary project."""

import argparse, base64, hashlib, json, tempfile, time
from pathlib import Path
from fastapi.testclient import TestClient
from api.main import create_app


def run(path, output):
    path = Path(path).resolve()
    raw = path.read_bytes()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="sfc-pdf-eval-") as tmp:
        app = create_app(tmp)
        user = app.state.db.issue_user("pdf-local-verification")
        headers = {"Authorization": "Bearer " + user["token"]}
        with TestClient(app) as c:
            p = c.post(
                "/projects",
                headers=headers,
                json={"name": "temporary PDF verification"},
            )
            p.raise_for_status()
            pid = p.json()["id"]
            base = "/projects/" + pid
            r = c.post(
                base + "/knowledge/documents",
                headers=headers,
                json=dict(
                    filename=path.name, content_base64=base64.b64encode(raw).decode()
                ),
            )
            r.raise_for_status()
            result = r.json()
            q = c.post(
                base + "/tools",
                headers=headers,
                json=dict(
                    tool="retrieve_evidence",
                    arguments=dict(query="network communication", k=5),
                ),
            )
            q.raise_for_status()
            document = app.state.db.get(
                "knowledge_document", result["document_id"], pid
            )
            hit = any(
                e["source_id"] in document["source_ids"] for e in q.json()["evidence"]
            )
            assert hit, "No original PDF evidence retrieved"
            summary = c.get(base + "/knowledge", headers=headers).json()
            report = dict(
                scope="local_real_document_full_ingestion_no_external_models",
                filename=path.name,
                sha256=hashlib.sha256(raw).hexdigest(),
                bytes=len(raw),
                extraction=result["extraction"],
                source_pages=result["source_count"],
                project_sources=summary["sources"],
                local_index_chunks=summary["local_chunks"],
                wiki_drafts=summary["wiki_drafts"],
                pdf_evidence_retrieved=hit,
                external_llm_calls=0,
                elapsed_seconds=time.monotonic() - started,
            )
    Path(output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--file", required=True)
    p.add_argument("--output", default="evals/pdf_ingestion_report.json")
    a = p.parse_args()
    run(a.file, a.output)
