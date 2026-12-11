"""Structured chunks, bilingual retrieval, durable retry, delete and restore."""

import base64, hashlib, unittest
from pathlib import Path
from unittest.mock import patch
from tests import test_project as f
from tests.test_pdf_extraction import make_pdf
from services.security import DomainError, Context
from rag.chunking import chunks, clean
from rag.vector_store import VectorStoreService


class KnowledgeV10Tests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get

    def upload(self, raw, name="method.md"):
        return self.post(
            "/knowledge/documents",
            dict(
                filename=name,
                content_base64=base64.b64encode(raw).decode(),
                translate_to_chinese=False,
            ),
        )

    def search(self, query, did=None):
        r = self.post(
            "/tools",
            dict(
                tool="retrieve_evidence",
                arguments=dict(query=query, k=5, document_id=did),
            ),
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["evidence"]

    def test_chunks_preserve_exact_original_ranges_and_clean_wrapped_words(self):
        text = "# Navigation\n\n" + (
            "Structure-function communication uses spatial coordinates. Functional coupling is measured separately.\n\n"
            * 45
        )
        rows = chunks(text)
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(r["text"] == text[r["start"] : r["end"]] for r in rows))
        self.assertTrue(all(len(r["text"]) <= 1400 for r in rows))
        self.assertEqual(rows[0]["start"], 0)
        self.assertEqual(rows[-1]["end"], len(text))
        self.assertEqual(
            clean("communi-\ncation\nuses distance\n\n42\n\nMethods"),
            "communication uses distance\n\nMethods",
        )

    def test_chinese_domain_query_retrieves_english_passage_and_respects_document_filter(
        self,
    ):
        raw = b"# Network communication\n\nNavigation communication requires spatial coordinates and shortest path routing. Search information quantifies path accessibility.\n\n# Other analysis\n\nPrincipal component analysis PCA integrates communication features."
        first = self.upload(raw).json()
        other = self.upload(
            b"Navigation in a user interface is unrelated to brain matrices.",
            "other.md",
        ).json()
        hits = self.search("通信模型为什么需要坐标", first["document_id"])
        self.assertTrue(hits)
        self.assertTrue(all("spatial coordinates" in h["text"] for h in hits))
        self.assertTrue(all("chars:" in h["locator"] for h in hits))
        self.assertTrue(self.search("主成分分析", first["document_id"]))
        self.assertFalse(self.search("zxqvnotpresent", first["document_id"]))

    def test_deleted_document_disappears_from_retrieval_and_can_be_restored(self):
        r = self.upload(
            b"UniqueSpectralMarker communication uses spatial coordinates."
        ).json()
        did = r["document_id"]
        entry = self.get("/knowledge").json()["documents"][0]["entry_id"]
        self.assertTrue(self.search("UniqueSpectralMarker"))
        deleted = self.client.delete(
            self.base + "/knowledge/entries/" + entry, headers=self.headers
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse(self.get("/knowledge").json()["documents"])
        self.assertFalse(self.search("UniqueSpectralMarker"))
        hidden = self.post(
            "/tools",
            dict(
                tool="retrieve_evidence",
                arguments=dict(query="UniqueSpectralMarker", document_id=did),
            ),
        )
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(
            self.post("/knowledge/entries/" + entry + "/restore").status_code, 200
        )
        self.assertTrue(self.search("UniqueSpectralMarker"))

    def test_failed_pdf_retries_from_saved_original_without_new_upload(self):
        path = Path(self.tmp.name) / "original.pdf"
        make_pdf(path, text="Communication requires spatial coordinates.")
        with patch(
            "services.pdf_extraction.run_extraction",
            side_effect=DomainError("PDF_TIMEOUT", "synthetic timeout", 422),
        ):
            failed = self.upload(path.read_bytes(), "communication.pdf")
        self.assertEqual(failed.status_code, 422)
        entry = self.get("/knowledge").json()["documents"][0]["entry_id"]
        item = self.db.get("knowledge_ingestion", entry, self.pid)
        self.assertTrue((self.db.root / item["raw_path"]).exists())
        retried = self.post("/knowledge/entries/" + entry + "/retry")
        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(
            self.get("/knowledge").json()["documents"][0]["status"], "ready"
        )
        self.assertTrue(self.search("通信坐标"))

    def test_old_failed_record_can_be_deleted_even_if_original_is_missing(self):
        value = self.db.put(
            "knowledge_ingestion",
            self.pid,
            dict(
                filename="old_communication.pdf",
                sha256="a" * 64,
                status="failed",
                busy_until=0,
                error={"code": "OLD_FAILURE", "message": "old failure"},
            ),
        )
        r = self.post("/knowledge/entries/" + value["id"] + "/retry")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["code"], "ORIGINAL_UPLOAD_MISSING")
        self.assertEqual(
            self.client.delete(
                self.base + "/knowledge/entries/" + value["id"], headers=self.headers
            ).status_code,
            200,
        )
        self.assertFalse(self.get("/knowledge").json()["documents"])

    def test_interrupted_entry_is_not_permanently_disabled_in_management(self):
        self.db.put(
            "knowledge_ingestion",
            self.pid,
            dict(
                filename="interrupted.md",
                sha256="b" * 64,
                status="processing",
                busy_until=0,
            ),
        )
        d = self.get("/knowledge").json()["documents"][0]
        self.assertEqual(d["status"], "interrupted")
        self.assertTrue(d["can_retry"])

    def test_viewer_cannot_delete_or_retry_documents(self):
        self.upload(b"Communication paper with neural data.")
        entry = self.get("/knowledge").json()["documents"][0]["entry_id"]
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(
            self.post("/knowledge/entries/" + entry + "/retry", None, h).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                self.base + "/knowledge/entries/" + entry, headers=h
            ).status_code,
            403,
        )
