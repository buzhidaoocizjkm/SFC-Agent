from pydantic import Field
import asyncio
from schemas.contracts import StrictModel
from schemas.contracts import PreviewInput, PlanInput
from services import analysis
from services.security import DomainError


class DatasetRef(StrictModel):
    dataset_id: str


class ObjectRef(StrictModel):
    object_id: str


class RunRef(StrictModel):
    run_id: str


class ResultRef(RunRef):
    subject_id: str | None = Field(default=None, max_length=100)


class AnalysisRef(ResultRef):
    query: str | None = Field(default=None, max_length=2000)
    subject_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)


class Query(StrictModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=10)
    document_id: str | None = None


class Submit(StrictModel):
    plan_id: str
    expected_plan_hash: str
    idempotency_key: str


class SubmissionRef(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=128)


def register_tools(gateway, knowledge):
    from schemas.contracts import KnowledgeList, KnowledgeRead
    from services.knowledge_access import catalogue, read

    async def list_knowledge(ctx, p):
        return await asyncio.to_thread(catalogue, ctx, p.limit)

    async def read_knowledge(ctx, p):
        return await asyncio.to_thread(read, ctx, p)

    gateway.register("list_knowledge", KnowledgeList, list_knowledge, "knowledge:read")
    gateway.register("read_knowledge", KnowledgeRead, read_knowledge, "knowledge:read")

    async def dataset(ctx, p):
        d = ctx.object("dataset", p.dataset_id)
        return {
            "id": d["id"],
            "name": d["name"],
            "dataset_hash": d["dataset_hash"],
            "record_count": len(d["records"]),
            "subject_ids": list(dict.fromkeys(r["subject_id"] for r in d["records"])),
            "has_coordinates": bool(d.get("coordinates")),
            "coordinate_source": (d.get("coordinates") or {}).get("provenance"),
            "node_count": len(d["atlas"]),
            "network_ids": list(dict.fromkeys(a["network_id"] for a in d["atlas"])),
            "fc_representation": d["fc_representation"],
            "sc_structure": d.get("sc_structure", "undirected"),
            "sc_preprocessing": d.get("sc_preprocessing", "none"),
        }

    async def create_plan(ctx, p):
        return await asyncio.to_thread(analysis.create_plan, ctx, p)

    async def submission_status(ctx, p):
        ctx.require("read")
        with ctx.db.connect() as c:
            row = c.execute(
                "SELECT job_id FROM idempotency_requests WHERE project_id=? AND actor_id=? AND key=?",
                (ctx.project_id, ctx.user_id, p.idempotency_key),
            ).fetchone()
        return {
            "recorded": bool(row),
            "job": analysis.get_run(ctx, row["job_id"]) if row else None,
        }

    async def inspect(ctx, p):
        return await asyncio.to_thread(analysis.queue_inspection, ctx, p.dataset_id)

    async def inspection(ctx, p):
        value = ctx.db.get("inspection", p.object_id, ctx.project_id)
        if value:
            return value
        job = analysis.get_run(ctx, p.object_id)
        return ctx.object("inspection", job["result_ref"]) if job["result_ref"] else job

    async def plan(ctx, p):
        return await asyncio.to_thread(ctx.object, "plan", p.object_id)

    async def retrieve(ctx, p):
        sources = None
        if p.document_id:
            document = ctx.object("knowledge_document", p.document_id)
            if document.get("deleted"):
                raise DomainError("NOT_FOUND", "文档已删除。", 404)
            sources = set(document["source_ids"])
            sources.update(
                s["id"]
                for s in ctx.db.list("source", ctx.project_id)
                if s.get("original_source_id") in sources
            )
        return {
            "evidence": await asyncio.to_thread(
                knowledge.search, ctx, p.query, p.k, sources
            ),
            "mode": "paragraph_bilingual_bm25+local_hash_vectors",
        }

    async def submit(ctx, p):
        return await asyncio.to_thread(
            analysis.submit_run, ctx, p.plan_id, p.expected_plan_hash, p.idempotency_key
        )

    async def preview(ctx, p):
        return await asyncio.to_thread(
            analysis.preview_parameters, ctx, p.dataset_id, p.parameters.model_dump()
        )

    async def operation(ctx, p):
        return await asyncio.to_thread(analysis.get_run, ctx, p.run_id)

    async def results(ctx, p):
        job = analysis.get_run(ctx, p.run_id)
        if job["kind"] != "analysis":
            raise DomainError("WRONG_OPERATION_KIND", "这不是分析任务。", 422)
        value = ctx.object("result", job["result_ref"]) if job["result_ref"] else job
        if p.subject_id and "results" in value:
            records = [r for r in value["results"] if r["subject_id"] == p.subject_id]
            bio = [
                r
                for r in value.get("biophysical", [])
                if r["subject_id"] == p.subject_id
            ]
            if not records and not bio:
                raise DomainError("NOT_FOUND", "该任务没有此被试结果。", 404)
            value = dict(
                value,
                results=records,
                biophysical=bio,
                filtered_subject=p.subject_id,
                total_record_count=len(value["results"]),
            )
        return value

    async def diagnostics(ctx, p):
        job = analysis.get_run(ctx, p.run_id)
        return {"run": job, "events": ctx.db.events(ctx.project_id, job["trace_id"])}

    async def describe(ctx, p):
        from services.result_analysis import describe_results

        return await asyncio.to_thread(
            describe_results, ctx, p.run_id, p.subject_id, p.subject_ids, p.query
        )

    from schemas.statistics import StatisticsInput

    async def run_statistics(ctx, p):
        from services.statistics import compute

        return await asyncio.to_thread(compute, ctx, p)

    gateway.register("run_statistics", StatisticsInput, run_statistics, "read", True)

    async def export_results(ctx, p):
        from services.reports import create

        return await asyncio.to_thread(create, ctx, "run", p.run_id)

    gateway.register("export_results", RunRef, export_results, "read", True)

    async def get_statistical_report(ctx, p):
        from services.statistics import public_report

        return public_report(ctx.object("statistical_report", p.object_id))

    gateway.register("get_statistical_report", ObjectRef, get_statistical_report)

    gateway.register("inspect_dataset", DatasetRef, inspect, "dataset:write", True)
    gateway.register("get_dataset", DatasetRef, dataset)
    gateway.register("create_plan", PlanInput, create_plan, "plan:write", True)
    gateway.register("get_submission_status", SubmissionRef, submission_status)
    gateway.register("get_inspection", ObjectRef, inspection)
    gateway.register("get_plan", ObjectRef, plan)
    gateway.register("retrieve_evidence", Query, retrieve, "knowledge:read")
    gateway.register("submit_run", Submit, submit, "run:write", True)
    gateway.register("preview_parameters", PreviewInput, preview, "plan:write")
    gateway.register("get_operation_status", RunRef, operation)
    gateway.register("get_results", ResultRef, results)
    gateway.register("get_diagnostics", RunRef, diagnostics)
    gateway.register("analyze_results", AnalysisRef, describe)
