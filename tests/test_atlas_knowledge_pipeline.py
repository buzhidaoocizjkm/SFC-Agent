"""Official centroid identity, atomic references and actual automatic knowledge builds."""

import base64, copy, io, json, unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from tests import test_project as f
from services.security import Context, DomainError
from services.atlas_catalog import matches, coordinates, load
from ui.parsing import parse_atlas, parse_coordinates
from rag.vector_store import VectorStoreService
from rag.local_index import get as get_index
from rag.semantic import save, EmbeddingSettings, embed
from schemas.contracts import ModelConnectionInput
from services import model_settings
from storage.database import Database, digest


class AtlasKnowledgeTests(unittest.TestCase):
    setUp = f.ProjectTests.setUp
    post = f.ProjectTests.post
    get = f.ProjectTests.get

    def atlas(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "examples/real_pair/Schaefer2018_400Parcels_7Networks_order.txt"
        )
        return parse_atlas(path.read_bytes())

    def catalog_dataset(self):
        return self.db.put(
            "dataset",
            self.pid,
            dict(
                name="atlas_catalog_fixture_no_computation",
                dataset_hash="catalog-reference",
                atlas=self.atlas(),
                records=[dict(subject_id="synthetic_xyz")],
            ),
        )

    def upload(
        self,
        raw=b"Spearman SFC uses ranked connectivity profiles.",
        name="method.md",
        headers=None,
    ):
        return self.post(
            "/knowledge/documents",
            dict(filename=name, content_base64=base64.b64encode(raw).decode()),
            headers,
        )

    def enable_embeddings(self):
        ctx = Context(self.db, self.owner["user_id"], self.pid)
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
        return ctx

    def test_official_centroids_match_all_names_and_are_not_rgb(self):
        atlas = self.atlas()
        self.assertTrue(matches(atlas))
        xyz = coordinates(atlas, "2mm")
        self.assertEqual(len(xyz.rows), 400)
        self.assertEqual([xyz.rows[0].x, xyz.rows[0].y, xyz.rows[0].z], [-32, -42, -20])
        self.assertIn("sha256:", xyz.provenance)
        one = coordinates(atlas, "1mm")
        self.assertEqual([one.rows[0].x, one.rows[0].y, one.rows[0].z], [-33, -42, -21])
        reversed_xyz = coordinates(list(reversed(atlas)), "2mm")
        self.assertEqual(reversed_xyz.rows[-1], xyz.rows[0])
        with self.assertRaises(ValueError):
            parse_coordinates(
                (
                    Path(__file__).resolve().parents[1]
                    / "examples/real_pair/Schaefer2018_400Parcels_7Networks_order.txt"
                ).read_bytes(),
                "MNI",
                "test",
                True,
            )

    def test_no_coordinate_guess_from_node_count_or_wrong_label(self):
        atlas = self.atlas()
        bad = copy.deepcopy(atlas)
        bad[0]["roi_name"] = "a different atlas"
        self.assertFalse(matches(bad))
        with self.assertRaises(DomainError):
            coordinates(bad, "2mm")
        for n in atlas:
            n.pop("roi_name")
        self.assertFalse(matches(atlas))

    def test_preset_new_dataset_keeps_old_result_refs_and_selected_metadata(self):
        d = self.catalog_dataset()
        m = self.post(
            "/metadata",
            dict(dataset_id=d["id"], csv_text="subject_id,group\nsynthetic_xyz,A\n"),
        ).json()
        self.client.patch(
            self.base + "/workspace",
            headers=self.headers,
            json=dict(dataset_id=d["id"], metadata_id=m["id"]),
        )
        option = self.get("/datasets/" + d["id"] + "/coordinate-options").json()
        self.assertTrue(option["matched"])
        r = self.post(
            "/datasets/" + d["id"] + "/coordinate-preset",
            dict(preset_id="2mm", expected_dataset_hash=d["dataset_hash"]),
        )
        self.assertEqual(r.status_code, 200, r.text)
        new = r.json()
        self.assertNotEqual(new["id"], d["id"])
        self.assertEqual(new["parent_dataset_id"], d["id"])
        copied = self.db.get(
            "participant_metadata", new["compatible_metadata_id"], self.pid
        )
        self.assertEqual(copied["dataset_id"], new["id"])
        self.assertEqual(copied["content_hash"], m["content_hash"])
        self.assertNotIn("coordinates", self.db.get("dataset", d["id"], self.pid))
        stale = self.post(
            "/datasets/" + d["id"] + "/coordinate-preset",
            dict(preset_id="2mm", expected_dataset_hash="stale"),
        )
        self.assertEqual(stale.status_code, 409)

    def test_text_upload_builds_persistent_index_wiki_and_reuses_content(self):
        first = self.upload()
        self.assertEqual(first.status_code, 200, first.text)
        result = first.json()
        self.assertGreater(result["local_index"]["chunks"], 0)
        self.assertTrue(result["wiki_draft_ids"])
        count = len(self.db.list("source", self.pid))
        wikis = len(self.db.list("wiki", self.pid))
        again = self.upload().json()
        self.assertTrue(again["deduplicated"])
        self.assertEqual(again["document_id"], result["document_id"])
        self.assertEqual(len(self.db.list("source", self.pid)), count)
        self.assertEqual(len(self.db.list("wiki", self.pid)), wikis)
        fresh = Context(Database(self.tmp.name), self.owner["user_id"], self.pid)
        index = get_index(fresh)
        self.assertTrue(index["chunks"])
        self.assertEqual(len(next(iter(index["chunks"].values()))["vector"]), 256)
        evidence = VectorStoreService(fresh.db).search(
            fresh, "ranked connectivity profiles", 3
        )
        self.assertTrue(
            any(
                e["source_id"]
                in self.db.get("knowledge_document", result["document_id"], self.pid)[
                    "source_ids"
                ]
                for e in evidence
            )
        )
        self.assertTrue(
            all(
                self.db.get("wiki", wid, self.pid)["status"] == "draft"
                for wid in result["wiki_draft_ids"]
            )
        )

    def test_pdf_upload_all_pages_indexed_and_locatable(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject

        writer = PdfWriter()
        for i in range(2):
            page = writer.add_blank_page(width=300, height=200)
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
                f"BT /F1 12 Tf 20 100 Td (SFC page {i+1}: Spearman correlation.) Tj ET".encode()
            )
            page[NameObject("/Contents")] = writer._add_object(stream)
        raw = io.BytesIO()
        writer.write(raw)
        r = self.upload(raw.getvalue(), "paper.pdf")
        self.assertEqual(r.status_code, 200, r.text)
        doc = self.db.get("knowledge_document", r.json()["document_id"], self.pid)
        self.assertEqual(doc["text_pages"], 2)
        refs = [
            self.db.get("source", sid, self.pid)["locator"] for sid in doc["source_ids"]
        ]
        self.assertTrue(refs[0].endswith("page:1"))
        self.assertTrue(refs[1].endswith("page:2"))

    def test_partial_index_failure_retries_without_duplicate_sources(self):
        with patch(
            "rag.local_index.build",
            side_effect=DomainError("INDEX_TEST", "test-index-failure", 503),
        ):
            self.assertEqual(self.upload().status_code, 503)
        before = len(self.db.list("source", self.pid))
        drafts = len(self.db.list("wiki", self.pid))
        retry = self.upload()
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(len(self.db.list("source", self.pid)), before)
        self.assertEqual(len(self.db.list("wiki", self.pid)), drafts)

    def test_embedding_batch_cache_and_response_order_are_checked(self):
        ctx = self.enable_embeddings()
        calls = []

        def handler(request):
            body = json.loads(request.content)
            calls.append(body)
            return httpx.Response(
                200,
                json=dict(
                    object="list",
                    data=[
                        dict(
                            object="embedding",
                            index=i,
                            embedding=[float(i + 1), 1, 2, 3, 4, 5, 6, 7],
                        )
                        for i in reversed(range(len(body["input"])))
                    ],
                    model="embedding-test",
                    usage=dict(prompt_tokens=20, total_tokens=20),
                ),
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(transport=httpx.MockTransport(handler)),
        ):
            texts = [f"text-{i}" for i in range(35)]
            values = embed(ctx, texts + [texts[0]])
            self.assertEqual(len(calls), 2)
            self.assertEqual(values[0], values[-1])
            self.assertNotEqual(values[0], values[1])
            self.assertEqual(embed(ctx, texts), values[:-1])
            self.assertEqual(len(calls), 2)

    def test_bad_semantic_contract_keeps_local_index_and_drafts(self):
        self.enable_embeddings()

        def handler(request):
            return httpx.Response(
                200,
                json=dict(
                    object="list",
                    data=[],
                    model="embedding-test",
                    usage=dict(prompt_tokens=0, total_tokens=0),
                ),
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(transport=httpx.MockTransport(handler)),
        ):
            r = self.upload()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["semantic"]["status"], "degraded")
        self.assertTrue(r.json()["wiki_draft_ids"])
        self.assertGreater(r.json()["local_index"]["chunks"], 0)

    def test_upload_and_preset_permissions_and_invalid_documents(self):
        viewer = {"Authorization": "Bearer " + self.viewer["token"]}
        self.assertEqual(self.upload(headers=viewer).status_code, 403)
        self.assertEqual(self.upload(b"not a pdf", "broken.pdf").status_code, 422)
        self.assertEqual(self.upload(b"bad", "binary.exe").status_code, 422)
        d = self.catalog_dataset()
        r = self.post(
            "/datasets/" + d["id"] + "/coordinate-preset",
            dict(preset_id="2mm", expected_dataset_hash=d["dataset_hash"]),
            viewer,
        )
        self.assertEqual(r.status_code, 403)

    def test_legacy_documents_remain_visible(self):
        self.db.put(
            "knowledge_document",
            self.pid,
            dict(title="legacy.pdf", source_ids=[], sha256="old"),
        )
        overview = self.get("/knowledge").json()
        self.assertTrue(
            any(d["filename"] == "legacy.pdf" for d in overview["documents"])
        )

    def test_repeat_after_publication_reuses_reviewed_wiki(self):
        first = self.upload().json()
        wid = first["wiki_draft_ids"][0]
        self.assertEqual(self.post("/wiki/" + wid + "/publish").status_code, 200)
        again = self.upload().json()
        self.assertEqual(again["wiki_draft_ids"], [])
        self.assertEqual(again["wiki_entry_ids"], [wid])
        self.assertEqual(len(self.db.list("wiki", self.pid)), 1)
        overview = self.get("/knowledge").json()
        self.assertEqual(overview["wiki_published"], 1)
        self.assertEqual(overview["wiki_drafts"], 0)

    def test_old_coordinate_instructions_upgrade_without_replacing_user_edits(self):
        from services.seeds import upgrade_builtin_knowledge
        from storage.database import digest

        prior = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "services/previous_builtin_sources.json"
            ).read_text(encoding="utf-8")
        )[-1]
        ctx = Context(self.db, self.owner["user_id"], self.pid)
        store = VectorStoreService(self.db)
        original = store.add_source(ctx, *prior)
        custom = store.add_source(
            ctx, prior[0], "My laboratory reviewed instructions", prior[2]
        )
        upgrade_builtin_knowledge(self.db)
        changed = self.db.get("source", original["id"], self.pid)
        self.assertIn("RGB颜色", changed["text"])
        self.assertIn("官方Schaefer400", changed["text"])
        self.assertEqual(
            self.db.get("source", custom["id"], self.pid)["text"],
            "My laboratory reviewed instructions",
        )
        self.assertEqual(
            self.db.get(
                "source_version", digest([original["id"], original["hash"]]), self.pid
            )["text"],
            prior[1],
        )

    def test_semantic_rebuild_advances_beyond_first_200_chunks(self):
        from rag.semantic import build

        ctx = self.enable_embeddings()
        knowledge = VectorStoreService(self.db)
        for i in range(70):
            text = " ".join(
                f"document-{i} unique-block-{j} describes neural methods."
                for j in range(110)
            )
            knowledge.add_source(ctx, f"synthetic-long-{i}", text, f"synthetic:{i}")
        calls = []

        def handler(request):
            body = json.loads(request.content)
            calls.append(body)
            return httpx.Response(
                200,
                json=dict(
                    object="list",
                    data=[
                        dict(
                            object="embedding",
                            index=i,
                            embedding=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
                        )
                        for i in range(len(body["input"]))
                    ],
                    model="embedding-test",
                    usage=dict(prompt_tokens=20, total_tokens=20),
                ),
            )

        with patch(
            "model.factory.create_http_client",
            side_effect=lambda _: httpx.Client(transport=httpx.MockTransport(handler)),
        ):
            a = build(ctx, knowledge)
            self.assertGreater(a["total_chunks"], 200)
            self.assertEqual(a["chunks"], 200)
            self.assertFalse(a["complete"])
            while not a["complete"]:
                a = build(ctx, knowledge)
            self.assertEqual(a["chunks"], a["total_chunks"])
            count = len(calls)
            self.assertTrue(build(ctx, knowledge)["complete"])
            self.assertEqual(len(calls), count)
