"""Real project access, current knowledge provenance and model request wiring."""

import asyncio
import base64
import json
import time
import unittest
from unittest.mock import patch
from tests import test_project as f
from tests import test_result_agent as result_f
from services.security import Context, DomainError


class KnowledgeProjectsTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get
    sdk = result_f.ResultAgentTests.sdk
    response = result_f.ResultAgentTests.response
    activate = result_f.ResultAgentTests.activate
    plan = f.ProjectTests.plan
    inspected = f.ProjectTests.inspected
    dataset = f.ProjectTests.dataset
    submit = f.ProjectTests.submit

    def note(self, text="UniqueWikiMarker 采用固定的神经网络方法。"):
        r = self.post(
            "/knowledge/wiki-notes",
            dict(title="项目方法笔记", text=text, locator="手动笔记"),
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def search(self, query):
        r = self.post(
            "/tools", dict(tool="retrieve_evidence", arguments=dict(query=query, k=5))
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["evidence"]

    def test_draft_wiki_is_readable_and_used_in_actual_model_request(self):
        wiki = self.note()
        self.activate()
        bodies = []

        def handler(request):
            body = json.loads(request.content)
            bodies.append(body)
            return self.response(
                "依据《项目方法笔记》（Wiki草稿，未审核），其中采用固定的神经网络方法。"
            )

        with patch(
            "agent.react_agent.ChatModelFactory.generator",
            side_effect=lambda *a, **kw: self.sdk(handler),
        ):
            r = self.post(
                "/chat",
                dict(
                    message="请依据知识库解释我的方法",
                    knowledge_refs=[dict(kind="wiki", object_id=wiki["id"])],
                ),
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mode"], "configured_model")
        self.assertTrue(bodies)
        self.assertIn("UniqueWikiMarker", json.dumps(bodies, ensure_ascii=False))
        tools = {t["function"]["name"] for t in bodies[0]["tools"]}
        self.assertTrue({"list_knowledge", "read_knowledge"} <= tools)
        sources = r.json()["answer_meta"]["knowledge_sources"]
        self.assertEqual(sources[0]["source_id"], wiki["id"])
        self.assertEqual(sources[0]["review_status"], "draft")

    def test_knowledge_catalogue_and_paged_paper_reader(self):
        text = "FirstPageMarker " + "通信方法的适用条件。" * 300
        paper = self.post(
            "/knowledge/documents",
            dict(
                filename="完整方法.md",
                content_base64=base64.b64encode(text.encode()).decode(),
                translate_to_chinese=False,
            ),
        ).json()
        ref = dict(kind="document", object_id=paper["document_id"])
        first = self.post("/knowledge/read", dict(reference=ref, max_chars=500)).json()
        second = self.post(
            "/knowledge/read",
            dict(reference=ref, offset=first["next_offset"], max_chars=500),
        ).json()
        self.assertTrue(first["truncated"])
        self.assertTrue(second["evidence"])
        self.assertNotEqual(
            first["evidence"][0]["locator"], second["evidence"][0]["locator"]
        )
        r = self.post("/chat", dict(message="知识库里有哪些资料可以读取？"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("完整方法.md", r.json()["answer"])
        self.assertTrue(
            any(e["stage"] == "tool.read_knowledge" for e in self.db.events(self.pid))
        )

    def test_ordinary_chat_retrieves_wiki_without_explicit_reference(self):
        wiki = self.note()
        r = self.post("/chat", dict(message="UniqueWikiMarker 是什么意思？"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("固定的神经网络方法", r.json()["answer"])
        self.assertIn("未审核", r.json()["answer"])
        self.assertTrue(
            any(
                e["source_id"] == wiki["id"]
                for e in r.json()["answer_meta"]["knowledge_sources"]
            )
        )

    def test_note_edit_delete_and_restore_do_not_leave_old_retrievable_body(self):
        wiki = self.note()
        self.assertTrue(self.search("UniqueWikiMarker"))
        value = next(w for w in self.get("/wiki").json() if w["id"] == wiki["id"])
        edit = dict(
            title=wiki["title"],
            body="NewMarker 样本采用新的处理方法。",
            expected_hash=value["content_hash"],
        )
        r = self.client.patch(
            self.base + "/wiki/" + wiki["id"], headers=self.headers, json=edit
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(self.search("UniqueWikiMarker"))
        self.assertTrue(self.search("NewMarker"))
        stale = self.client.patch(
            self.base + "/wiki/" + wiki["id"], headers=self.headers, json=edit
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(
            self.client.delete(
                self.base + "/wiki/" + wiki["id"], headers=self.headers
            ).status_code,
            200,
        )
        self.assertFalse(self.search("NewMarker"))
        self.assertEqual(
            self.post(
                "/knowledge/read",
                dict(reference=dict(kind="wiki", object_id=wiki["id"])),
            ).status_code,
            404,
        )
        self.assertEqual(self.post("/wiki/" + wiki["id"] + "/restore").status_code, 200)
        self.assertTrue(self.search("NewMarker"))

    def test_wiki_reference_cannot_cross_project_or_read_deleted_content(self):
        other = self.client.post(
            "/projects", headers=self.headers, json={"name": "Other"}
        ).json()["id"]
        wiki = self.note()
        r = self.client.post(
            "/projects/" + other + "/chat",
            headers=self.headers,
            json=dict(
                message="读取知识库",
                knowledge_refs=[dict(kind="wiki", object_id=wiki["id"])],
            ),
        )
        self.assertEqual(r.status_code, 404)
        self.client.delete(self.base + "/wiki/" + wiki["id"], headers=self.headers)
        self.assertEqual(
            self.post(
                "/assistant/messages",
                dict(
                    message="读取笔记",
                    knowledge_refs=[dict(kind="wiki", object_id=wiki["id"])],
                ),
            ).status_code,
            404,
        )

    def test_gateway_rejects_invented_text_even_with_valid_source_hash(self):
        s = self.post(
            "/sources",
            dict(title="Evidence", text="Actual source words", locator="page1"),
        ).json()
        gateway = self.app.state.gateway
        schema = gateway.registry["retrieve_evidence"][0]

        async def bad(ctx, args):
            return {
                "evidence": [
                    dict(
                        source_id=s["id"],
                        source_hash=s["hash"],
                        locator="page1",
                        text="Invented content",
                        kind="raw",
                    )
                ]
            }

        gateway.register("retrieve_evidence", schema, bad, "knowledge:read")
        with self.assertRaises(DomainError) as failure:
            asyncio.run(
                gateway.call(
                    Context(self.db, self.owner["user_id"], self.pid),
                    "retrieve_evidence",
                    {"query": "Evidence"},
                )
            )
        self.assertEqual(failure.exception.code, "STALE_OR_UNAUTHORIZED_EVIDENCE")

    def test_legacy_document_can_be_deleted_and_restored_without_upload_record(self):
        paper = self.post(
            "/knowledge/documents",
            dict(
                filename="legacy.md",
                content_base64=base64.b64encode(b"LegacyMarker study methods").decode(),
                translate_to_chinese=False,
            ),
        ).json()
        with self.db.connect() as c:
            c.execute(
                "DELETE FROM objects WHERE kind='knowledge_ingestion' AND project_id=?",
                (self.pid,),
            )
        did = paper["document_id"]
        self.assertEqual(
            self.get("/knowledge").json()["documents"][0]["status"], "legacy"
        )
        self.assertEqual(
            self.client.delete(
                self.base + "/knowledge/entries/" + did, headers=self.headers
            ).status_code,
            200,
        )
        self.assertFalse(self.search("LegacyMarker"))
        self.assertEqual(
            self.post("/knowledge/entries/" + did + "/restore").status_code, 200
        )
        self.assertTrue(self.search("LegacyMarker"))

    def test_project_rename_trash_restore_preserves_knowledge(self):
        wiki = self.note()
        r = self.client.patch(
            self.base,
            headers=self.headers,
            json=dict(name="新项目名称", expected_name="synthetic_project"),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["name"], "新项目名称")
        self.assertEqual(
            self.client.delete(self.base, headers=self.headers).status_code, 200
        )
        self.assertFalse(self.client.get("/projects", headers=self.headers).json())
        self.assertEqual(self.get("/wiki").status_code, 410)
        self.assertEqual(
            self.client.get("/projects/trash", headers=self.headers).json()[0]["id"],
            self.pid,
        )
        self.assertEqual(self.post("/restore").status_code, 200)
        self.assertEqual(self.get("/wiki").json()[0]["id"], wiki["id"])

    def test_project_controls_require_owner_and_nonempty_name(self):
        h = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(self.client.delete(self.base, headers=h).status_code, 403)
        self.assertEqual(self.post("/restore", headers=h).status_code, 403)
        self.assertEqual(
            self.client.patch(
                self.base, headers=self.headers, json={"name": "  "}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/projects", headers=self.headers, json={"name": "  "}
            ).status_code,
            422,
        )

    def test_delete_project_cancels_queued_jobs_but_blocks_active_job(self):
        _, plan = self.plan()
        job = self.submit(plan).json()
        with self.db.connect() as c:
            c.execute(
                "UPDATE jobs SET status='running',lease_until=? WHERE id=?",
                (time.time() + 60, job["id"]),
            )
        self.assertEqual(
            self.client.delete(self.base, headers=self.headers).status_code, 409
        )
        with self.db.connect() as c:
            c.execute(
                "UPDATE jobs SET status='queued',lease_until=NULL WHERE id=?",
                (job["id"],),
            )
        self.assertEqual(
            self.client.delete(self.base, headers=self.headers).status_code, 200
        )
        with self.db.connect() as c:
            status = c.execute(
                "SELECT status FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()[0]
        self.assertEqual(status, "cancelled")


if __name__ == "__main__":
    unittest.main()
