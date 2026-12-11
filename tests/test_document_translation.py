"""Actual SDK protocol with scripted model responses; no live translation claims."""

import base64, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from tests import test_project as f
from tests.test_pdf_extraction import make_pdf
from tests import test_team_knowledge_ops as tko
from workers.runner import Worker
from services.security import Context
from storage.database import Database
from services import model_settings
from schemas.contracts import ModelConnectionInput
from rag.vector_store import VectorStoreService


class TranslationTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get
    response = tko.TeamKnowledgeOps.response

    def upload(self, raw=None, filename="English_method.md"):
        raw = (
            raw
            or b"Structure function coupling uses Spearman rank correlation. Preserve negative coupling values."
        )
        result = self.post(
            "/knowledge/documents",
            dict(filename=filename, content_base64=base64.b64encode(raw).decode()),
        )
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def enable(self):
        model_settings.save(
            Context(self.db, self.owner["user_id"], self.pid),
            ModelConnectionInput(
                mode="openai_compatible",
                base_url="https://unit.invalid/v1",
                model="scripted-only",
                api_key="test-only",
            ),
        )

    def tr(self, did):
        return self.get("/knowledge/documents/" + did + "/translation").json()

    def sdk(self, handler):
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key="test-only",
            base_url="https://unit.invalid/v1",
            model="scripted-only",
            max_retries=0,
            http_client=httpx.Client(
                transport=httpx.MockTransport(handler), trust_env=False
            ),
        )

    def test_english_original_persists_without_model_and_chinese_is_not_retranslated(
        self,
    ):
        result = self.upload()
        self.assertEqual(result["translation"]["status"], "awaiting_model")
        self.assertGreater(result["local_index"]["chunks"], 0)
        self.assertEqual(
            self.get("/knowledge").json()["documents"][0]["status"], "ready"
        )
        self.assertFalse(Worker(self.db).run_one())
        zh = self.upload(
            "结构功能耦合采用秩相关，保留有符号数值。".encode(), "chinese.md"
        )
        self.assertEqual(self.tr(zh["document_id"])["status"], "not_needed")

    def test_real_english_pdf_translates_persists_indexes_and_downloads_bilingual(self):
        pdf = Path(self.tmp.name) / "english.pdf"
        make_pdf(
            pdf,
            text="SFC uses Spearman correlation, N=42, threshold=0.05.",
            page_count=2,
        )
        self.enable()
        result = self.upload(pdf.read_bytes(), "English_paper.pdf")
        did = result["document_id"]
        doc = self.db.get("knowledge_document", did, self.pid)
        hashes = [
            self.db.get("source", sid, self.pid)["hash"] for sid in doc["source_ids"]
        ]
        requests = []

        def handler(req):
            requests.append(json.loads(req.content))
            return self.response("SFC采用Spearman相关，N=42，阈值=0.05。")

        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=lambda *a, **k: self.sdk(handler),
        ):
            self.assertTrue(Worker(self.db).run_one())
        status = self.tr(did)
        self.assertEqual(status["status"], "completed", status)
        self.assertEqual(status["completed_parts"], 2)
        self.assertEqual(len(requests), 2)
        self.assertEqual(
            hashes,
            [self.db.get("source", sid, self.pid)["hash"] for sid in doc["source_ids"]],
        )
        translated = [
            s
            for s in self.db.list("source", self.pid)
            if s.get("kind") == "machine_translation"
        ]
        self.assertEqual(len(translated), 2)
        self.assertTrue(
            all(s["original_source_id"] in doc["source_ids"] for s in translated)
        )
        download = self.get("/knowledge/documents/" + did + "/translation/download")
        self.assertEqual(download.status_code, 200, download.text)
        self.assertIn("N=42", download.text)
        self.assertIn("阈值=0.05", download.text)
        self.assertIn("page:2", download.text)
        self.assertTrue(status["wiki_ids"])
        self.assertTrue(
            all(
                self.db.get("wiki", w, self.pid)["status"] == "draft"
                for w in status["wiki_ids"]
            )
        )
        fresh = Context(Database(self.tmp.name), self.owner["user_id"], self.pid)
        evidence = VectorStoreService(fresh.db).search(
            fresh, "采用Spearman相关 阈值", 10
        )
        self.assertTrue(any(e["kind"] == "machine_translation" for e in evidence))
        count = len(self.db.list("source", self.pid))
        self.assertEqual(
            self.post("/knowledge/documents/" + did + "/translation").json()["status"],
            "completed",
        )
        self.assertFalse(Worker(self.db).run_one())
        self.assertEqual(len(self.db.list("source", self.pid)), count)

    def test_interrupted_translation_resumes_without_repeating_saved_chunks(self):
        self.enable()
        result = self.upload((b"Neural communication and ranked connectivity. " * 70))
        did = result["document_id"]
        calls = []

        def fail_second(req):
            calls.append(json.loads(req.content))
            return (
                self.response("神经通信与连接排序。")
                if len(calls) == 1
                else httpx.Response(429, json={"error": {"message": "test-limit"}})
            )

        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=lambda *a, **k: self.sdk(fail_second),
        ):
            Worker(self.db).run_one()
        failed = self.tr(did)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["completed_parts"], 1)
        self.assertEqual(
            self.get("/knowledge").json()["documents"][0]["status"], "ready"
        )
        retry = self.post("/knowledge/documents/" + did + "/translation")
        self.assertEqual(retry.status_code, 200, retry.text)
        resumed = []

        def success(req):
            resumed.append(json.loads(req.content))
            return self.response("神经通信与连接排序。")

        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=lambda *a, **k: self.sdk(success),
        ):
            while self.tr(did)["status"] in ["queued", "running"]:
                self.assertTrue(Worker(self.db).run_one())
        done = self.tr(did)
        self.assertEqual(done["status"], "completed")
        self.assertEqual(len(resumed), done["total_parts"] - 1)
        self.assertEqual(
            len(
                [
                    s
                    for s in self.db.list("source", self.pid)
                    if s.get("kind") == "machine_translation"
                ]
            ),
            done["total_parts"],
        )

    def test_truncated_model_output_cannot_be_saved_as_complete_translation(self):
        self.enable()
        result = self.upload()

        def handler(req):
            response = self.response("结构功能耦合")
            payload = json.loads(response.content)
            payload["choices"][0]["finish_reason"] = "length"
            return httpx.Response(200, json=payload)

        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=lambda *a, **k: self.sdk(handler),
        ):
            Worker(self.db).run_one()
        status = self.tr(result["document_id"])
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["error"]["code"], "TRANSLATION_INCOMPLETE")
        self.assertEqual(status["completed_parts"], 0)

    def test_viewer_cannot_trigger_translation(self):
        result = self.upload()
        response = self.post(
            "/knowledge/documents/" + result["document_id"] + "/translation",
            None,
            {"Authorization": "Bearer " + self.viewer["token"]},
        )
        self.assertEqual(response.status_code, 403)

    def test_long_document_yields_between_batches_and_finishes_on_another_worker(self):
        self.enable()
        result = self.upload(b"Structure function coupling and communication. " * 200)
        did = result["document_id"]

        def handler(req):
            return self.response("结构功能耦合与通信。")

        with patch(
            "model.factory.ChatModelFactory.generator",
            side_effect=lambda *a, **k: self.sdk(handler),
        ):
            Worker(self.db).run_one()
            first = self.tr(did)
            self.assertEqual(first["status"], "queued")
            self.assertEqual(first["completed_parts"], 4)
            while self.tr(did)["status"] == "queued":
                Worker(self.db).run_one()
        self.assertEqual(self.tr(did)["status"], "completed")

    def test_original_source_limit_no_longer_fails_at_200_fragments(self):
        for i in range(200):
            self.db.put(
                "source",
                self.pid,
                dict(
                    title=str(i), text="synthetic source", locator="test", hash="a" * 64
                ),
            )
        result = self.upload()
        self.assertEqual(
            self.get("/knowledge").json()["documents"][0]["status"], "ready"
        )
        self.assertGreater(len(self.db.list("source", self.pid)), 200)
