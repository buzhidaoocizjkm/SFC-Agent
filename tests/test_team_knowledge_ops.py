"""Role/tool isolation, real PDF parsing, embedding protocol, Wiki and backup."""

import base64, io, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from langchain_openai import ChatOpenAI
from tests import test_project as fixtures
from workers.runner import Worker
from storage.database import digest
from services.security import Context, DomainError
from schemas.contracts import ModelConnectionInput, WikiInput, WikiClaim
from services import model_settings
from scripts.backup import backup, restore
from rag.vector_store import VectorStoreService
from rag.semantic import EmbeddingSettings, save, build


class TeamKnowledgeOps(unittest.TestCase):
    setUp = fixtures.ProjectTests.setUp
    post = fixtures.ProjectTests.post
    get = fixtures.ProjectTests.get
    dataset = fixtures.ProjectTests.dataset

    def response(self, content=None, calls=None):
        return httpx.Response(
            200,
            json={
                "id": "scripted-sdk-not-live",
                "object": "chat.completion",
                "created": 1,
                "model": "scripted-only",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls" if calls else "stop",
                        "message": {
                            "role": "assistant",
                            "content": content,
                            "tool_calls": calls or [],
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 40,
                    "total_tokens": 160,
                },
            },
        )

    def call(self, name, args):
        return [
            {
                "id": "call_" + name,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ]

    def test_four_roles_execute_real_sdk_tool_loops_and_read_actual_results(self):
        d = self.dataset()
        model_settings.save(
            Context(self.db, self.owner["user_id"], self.pid),
            ModelConnectionInput(
                mode="openai_compatible",
                base_url="https://unit.invalid/v1",
                model="scripted-only",
                api_key="test-only",
                input_price_cny_per_million=2.0,
                output_price_cny_per_million=6.0,
            ),
        )
        self.client.patch(
            self.base + "/settings",
            headers=self.headers,
            json={"allow_external_llm": True},
        )
        requests = []

        def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            system = str(body["messages"][0]["content"])
            tools = [m for m in body["messages"] if m["role"] == "tool"]
            if "Planner Agent" in system:
                return self.response(
                    calls=self.call("AnalysisDecision", {"action": "prepare"})
                )
            if "独立的QC Agent" in system:
                if not tools:
                    facts = json.loads(
                        body["messages"][-1]["content"].split("：", 1)[1]
                    )
                    return self.response(
                        calls=self.call(
                            "get_inspection",
                            {"object_id": facts["references"]["inspection_id"]},
                        )
                    )
                return self.response(
                    json.dumps(
                        {
                            "summary": "原始矩阵通过数值检查，ROI身份仍依赖顺序声明。",
                            "observations": ["未填补NaN"],
                            "questions": [],
                            "recommendation": "ready_to_confirm",
                        },
                        ensure_ascii=False,
                    )
                )
            if "独立的Reviewer Agent" in system:
                if not tools:
                    facts = json.loads(
                        body["messages"][-1]["content"].split("：", 1)[1]
                    )
                    refs = facts["references"]
                    return self.response(
                        calls=(
                            self.call("get_plan", {"object_id": refs["plan_id"]})
                            if "plan_id" in refs
                            else self.call(
                                "analyze_results", {"run_id": refs["run_id"]}
                            )
                        )
                    )
                return self.response(
                    json.dumps(
                        {
                            "summary": "已复核指标和来源；仍需用户确认。",
                            "observations": [],
                            "questions": [],
                            "recommendation": "informational",
                        },
                        ensure_ascii=False,
                    )
                )
            return self.response(
                "本次synthetic_01的全脑SFC为-0.250000，属于当前规则下的有符号Spearman相关；不能据此推断健康优劣。"
            )

        def factory(*args, **kwargs):
            return ChatOpenAI(
                api_key="test-only",
                base_url="https://unit.invalid/v1",
                model="scripted-only",
                max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            )

        with patch("agent.react_agent.ChatModelFactory.generator", side_effect=factory):
            a = self.post(
                "/chat", {"message": "帮我生成方案", "dataset_id": d["id"]}
            ).json()
            Worker(self.db).run_one()
            b = self.post("/threads/" + a["thread_id"] + "/resume").json()
            self.assertEqual(b["task"]["stage"], "awaiting_approval", b)
            self.assertEqual({n["agent"] for n in b["agent_notes"]}, {"qc", "reviewer"})
            self.assertTrue(
                all(n["source"] == "configured_model" for n in b["agent_notes"]), b
            )
            self.assertFalse([r for r in self.db.list("agent_approval", self.pid)])
            confirmed = self.post(
                "/threads/" + a["thread_id"] + "/confirm",
                {
                    "plan_id": b["task"]["plan_id"],
                    "expected_plan_hash": b["task"]["plan_hash"],
                },
            ).json()
            Worker(self.db).run_one()
            c = self.post(
                "/chat",
                {
                    "message": "简要分析这次结果",
                    "thread_id": a["thread_id"],
                    "run_id": confirmed["run_id"],
                },
            ).json()
        self.assertEqual(c["mode"], "configured_model", c)
        self.assertIn("-0.250000", c["answer"])
        events = self.db.events(self.pid)
        phases = {
            e["data"].get("phase")
            for e in events
            if e["stage"] == "llm.call" and e["event"] == "started"
        }
        self.assertTrue(
            {"task_planner", "qc_agent", "reviewer_agent", "result_interpreter"}
            <= phases,
            phases,
        )
        self.assertTrue(
            any(
                e["stage"] == "tool.get_inspection" and e["event"] == "finished"
                for e in events
            )
        )
        self.assertTrue(
            any(
                e["stage"] == "tool.get_plan" and e["event"] == "finished"
                for e in events
            )
        )
        self.assertTrue(
            any(
                e["stage"] == "tool.analyze_results" and e["event"] == "finished"
                for e in events
            )
        )
        self.assertEqual(
            len(
                [
                    e
                    for e in events
                    if e["stage"] == "run.submit" and e["event"] == "finished"
                ]
            ),
            1,
        )
        replay = self.get("/traces/" + c["trace_id"] + "/replay").json()
        self.assertFalse(replay["external_calls_executed"])
        self.assertTrue(replay["model_input_snapshots"])
        self.assertNotIn("test-only", json.dumps(events))
        metrics = self.get("/metrics").json()
        self.assertAlmostEqual(
            metrics["known_estimated_cost_cny"], len(requests) * 0.00048, places=9
        )
        self.assertEqual(metrics["calls_with_unknown_cost"], 0)

    def test_readonly_agents_cannot_see_submit_or_approve_tools(self):
        team = self.client.app.state.agent.team
        for role in [team.qc, team.reviewer]:
            self.assertNotIn("submit_run", role.allowed)
            self.assertNotIn("confirm_plan", role.allowed)
        self.assertEqual(self.get("/agent/profile").json()["agent_count"], 4)

    def test_pdf_pages_have_real_locators_and_ocr_missing_is_reported(self):
        from pypdf import PdfWriter

        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        # A small actual text stream; no fake mocked parser result.
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): writer._add_object(font)}
                )
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(
            b"BT /F1 12 Tf 20 100 Td (Spearman structure function coupling.) Tj ET"
        )
        page[NameObject("/Contents")] = writer._add_object(stream)
        raw = io.BytesIO()
        writer.write(raw)
        response = self.post(
            "/sources/pdf",
            {
                "title": "synthetic_test_pdf",
                "content_base64": base64.b64encode(raw.getvalue()).decode(),
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        source = self.db.get("source", response.json()["source_ids"][0], self.pid)
        self.assertIn("Spearman", source["text"])
        self.assertIn(";page:1", source["locator"])
        bad = self.post(
            "/sources/pdf",
            {"title": "bad", "content_base64": base64.b64encode(b"not PDF").decode()},
        )
        self.assertEqual(bad.status_code, 422)

    def test_semantic_index_protocol_and_fallback_are_explicit(self):
        ctx = Context(self.db, self.owner["user_id"], self.pid)
        knowledge = VectorStoreService(self.db)
        model_settings.save(
            ctx,
            ModelConnectionInput(
                mode="openai_compatible",
                base_url="https://unit.invalid/v1",
                model="test-model",
                api_key="test-secret",
            ),
        )
        save(
            ctx,
            EmbeddingSettings(
                enabled=True, model="embedding-test", consent_to_send_sources=True
            ),
        )
        calls = []

        def handler(request):
            body = json.loads(request.content)
            calls.append(body)
            # Nonzero actual SDK embedding response; this checks protocol, not semantic quality.
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "model": "embedding-test",
                    "data": [
                        {
                            "object": "embedding",
                            "index": i,
                            "embedding": [1.0, 0.2, 0.1, 0.3, 0.5, 0.2, 0.3, 0.1],
                        }
                        for i in range(len(body["input"]))
                    ],
                    "usage": {"prompt_tokens": 20, "total_tokens": 20},
                },
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda timeout: httpx.Client(
                transport=httpx.MockTransport(handler)
            ),
        ):
            indexed = build(ctx, knowledge)
            self.assertGreater(indexed["chunks"], 0)
            results = knowledge.search(ctx, "a query absent from literal sources", 3)
            self.assertTrue(results)
            self.assertTrue(any("semantic_cosine" in r for r in results))
        self.assertTrue(calls)
        self.assertFalse(any("sc" in r or "fc" in r for r in calls))
        events = self.db.events(self.pid, ctx.trace_id)
        self.assertTrue(
            any(
                e["data"].get("retriever_version") == "bm25-embedding-rrf-v1"
                for e in events
            )
        )
        # A fresh uncached query when provider is down must still return lexical matches.
        with patch(
            "rag.semantic.embed",
            side_effect=DomainError("EMBEDDING_UNAVAILABLE", "test", 503),
        ):
            self.assertTrue(knowledge.search(ctx, "Spearman统计模型", 3))
        self.assertTrue(
            any(
                e["data"].get("retriever_version", "").endswith("embedding-fallback")
                for e in self.db.events(self.pid, ctx.trace_id)
            )
        )

    def test_wiki_claim_exact_support_and_version_staleness(self):
        ctx = Context(self.db, self.owner["user_id"], self.pid)
        knowledge = VectorStoreService(self.db)
        source = knowledge.add_source(
            ctx,
            "fixture",
            "Signed Spearman coupling retains negative values.",
            "test:line1",
        )
        claim = WikiClaim(
            text="保留负SFC",
            source_id=source["id"],
            source_hash=source["hash"],
            locator=source["locator"],
            supporting_text=source["text"],
            model_id="statistical",
            metric="signed_spearman_rho",
        )
        draft = knowledge.draft_wiki(
            ctx,
            WikiInput(
                title="fixture wiki",
                body="保留负SFC",
                evidence={source["id"]: source["hash"]},
                claims=[claim],
            ),
        )
        knowledge.publish_wiki(ctx, draft["id"])
        claim.supporting_text = "fabricated quote"
        with self.assertRaises(DomainError):
            knowledge.draft_wiki(
                ctx,
                WikiInput(
                    title="bad",
                    body="bad",
                    evidence={source["id"]: source["hash"]},
                    claims=[claim],
                ),
            )
        from schemas.contracts import SourceEdit

        knowledge.replace_source(
            ctx,
            source["id"],
            SourceEdit(
                title=source["title"],
                text="New version.",
                locator="test:line2",
                expected_hash=source["hash"],
            ),
        )
        self.assertEqual(self.db.get("wiki", draft["id"], self.pid)["status"], "stale")
        self.assertEqual(
            self.db.get(
                "source_version", digest([source["id"], source["hash"]]), self.pid
            )["text"],
            source["text"],
        )
        evidence = self.get("/wiki/" + draft["id"] + "/evidence").json()
        self.assertTrue(evidence["evidence"][0]["stale"])

    def test_builtin_upgrade_preserves_custom_sources_and_old_versions(self):
        old = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "services/previous_builtin_sources.json"
            ).read_text(encoding="utf-8")
        )[1]
        ctx = Context(self.db, self.owner["user_id"], self.pid)
        knowledge = VectorStoreService(self.db)
        source = knowledge.add_source(ctx, *old)
        custom = knowledge.add_source(
            ctx, old[0], "My customized source must remain.", old[2]
        )
        from api.main import create_app

        create_app(self.db.root)
        current = self.db.get("source", source["id"], self.pid)
        self.assertNotIn("尚未接入", current["text"])
        self.assertNotEqual(current["hash"], source["hash"])
        self.assertEqual(
            self.db.get(
                "source_version", digest([source["id"], source["hash"]]), self.pid
            )["text"],
            old[1],
        )
        self.assertEqual(
            self.db.get("source", custom["id"], self.pid)["text"],
            "My customized source must remain.",
        )

    def test_checksummed_backup_restore_refuses_overwrite(self):
        self.dataset()
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "backup.zip"
            target = Path(directory) / "restored"
            manifest = backup(self.db.root, archive)
            self.assertIn("sfc.sqlite3", manifest["files"])
            restore(archive, target)
            import sqlite3

            with sqlite3.connect(target / "sfc.sqlite3") as c:
                self.assertGreater(
                    c.execute("select count(*) from objects").fetchone()[0], 0
                )
            with self.assertRaises(ValueError):
                restore(archive, target)
