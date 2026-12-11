import asyncio
import json
import os
from pathlib import Path
import time

from fastapi import FastAPI, Header, Request, Depends
from fastapi.security import HTTPBearer
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from pydantic import ValidationError
import numpy as np

from agent.react_agent import ReactAgent
from agent.tools.middleware import ToolGateway
from agent.tools.agent_tools import register_tools
from rag.vector_store import VectorStoreService
from schemas.contracts import (
    Coordinates,
    ProjectInput,
    DatasetInput,
    PlanInput,
    ConfirmInput,
    SubmitInput,
    ToolInput,
    SourceInput,
    SourceEdit,
    WikiInput,
    ChatInput,
    MembershipInput,
    ProjectSettings,
    ImportStart,
    MatrixRecord,
    ReportInput,
    ModelConnectionInput,
    TaskConfirmation,
)
from services import analysis
from services import ingestion, reports, model_settings
from services.security import Context, DomainError
from services.seeds import seed_knowledge
from storage.database import Database, uid


def create_app(data_dir=None):
    db = Database(data_dir or os.getenv("SFC_DATA_DIR", ".data"))
    from services.seeds import upgrade_builtin_knowledge

    upgrade_builtin_knowledge(db)
    knowledge = VectorStoreService(db)
    gateway = ToolGateway()
    register_tools(gateway, knowledge)
    agent = ReactAgent(db, gateway)
    app = FastAPI(
        title="SFC Agent",
        version="1.1.0",
        dependencies=[Depends(HTTPBearer(auto_error=False))],
    )
    app.state.db = db
    app.state.gateway = gateway
    app.state.agent = agent
    app.state.knowledge = knowledge
    app.state.background_requests = set()

    def launch_request(request_id, pid):
        from services.assistant_requests import process

        task = asyncio.create_task(asyncio.to_thread(process, db, request_id, pid))
        app.state.background_requests.add(task)
        task.add_done_callback(app.state.background_requests.discard)

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "trace_id": getattr(request.state, "trace_id", None),
            },
        )

    async def validation_error(request, exc):
        return JSONResponse(
            status_code=422,
            content={
                "code": "SCHEMA_INVALID",
                "errors": [
                    {"loc": list(x["loc"]), "type": x["type"], "message": x["msg"]}
                    for x in exc.errors()
                ],
                "trace_id": getattr(request.state, "trace_id", None),
            },
        )

    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(ValidationError, validation_error)

    @app.middleware("http")
    async def audit_request(request, call_next):
        request.state.trace_id = uid()
        if int(request.headers.get("content-length", "0")) > 20 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"code": "BODY_TOO_LARGE"})
        if request.method in ["POST", "PUT", "PATCH"]:
            body = await request.body()
            if len(body) > 20 * 1024 * 1024:
                return JSONResponse(status_code=413, content={"code": "BODY_TOO_LARGE"})
            if body and "application/json" in request.headers.get("content-type", ""):
                try:

                    def reject(value):
                        raise ValueError(value)

                    json.loads(body, parse_constant=reject)
                except (ValueError, UnicodeError):
                    return JSONResponse(
                        status_code=400,
                        content={
                            "code": "INVALID_JSON",
                            "message": "拒绝NaN/Infinity等非标准JSON。原始矩阵缺失可用字符串NaN/Inf传入以便QC定位。",
                        },
                    )
        start = time.monotonic()
        response = await call_next(request)
        response.headers["X-Trace-ID"] = request.state.trace_id
        ctx = getattr(request.state, "ctx", None)
        if ctx:
            db.event(
                ctx,
                "api.request",
                "finished",
                {
                    "method": request.method,
                    "route": (
                        request.scope.get("route").path
                        if request.scope.get("route")
                        else request.url.path
                    ),
                    "status": response.status_code,
                    "duration_ms": (time.monotonic() - start) * 1000,
                },
                span_id=ctx.trace_id[:16],
            )
        return response

    def principal(request):
        header = request.headers.get("authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        user = db.authenticate(token) if token else None
        if not user:
            raise DomainError("UNAUTHENTICATED", "需要有效Bearer token。", 401)
        return user

    def context(request, pid, scope="read"):
        ctx = Context(db, principal(request), pid, trace_id=request.state.trace_id)
        from services.identity import active

        session = active(ctx)
        ctx.session_id = session["id"] if session else None
        request.state.ctx = ctx
        db.event(
            ctx,
            "api.request",
            "started",
            {"method": request.method, "path": request.url.path},
            span_id=ctx.trace_id[:16],
        )
        ctx.require(scope)
        with db.connect() as c:
            count = c.execute(
                "SELECT count(*) FROM events WHERE actor_id=? AND stage='api.request' AND event='finished' AND created>?",
                (ctx.user_id, time.time() - 60),
            ).fetchone()[0]
        if count >= int(os.getenv("SFC_REQUESTS_PER_MINUTE", "600")):
            raise DomainError("RATE_LIMIT", "每主体每分钟请求额度已用尽。", 429)
        return ctx

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "1.1.0"}

    @app.get("/health/ready")
    def readiness():
        with db.connect() as c:
            c.execute("SELECT 1").fetchone()
        return {
            "api": "ready",
            "database": "ready",
            "native": __import__(
                "computation.fastdmf_native", fromlist=["status"]
            ).status()["available"],
            "deployment_scope": "single_host_sqlite",
        }

    @app.get("/capabilities")
    def capabilities():
        from computation.registry import capabilities as model_capabilities

        return {
            "models": model_capabilities(),
            "agent_count": 4,
            "rag": "BM25+local_hash256_vectors",
            "llm": "optional_configured_provider",
            "persistence": "SQLite_WAL+LangGraph_SQLite",
            "distributed_production": "not_certified",
            "agent_workflow": "persisted_plan_execute_observe_replan_with_human_confirmation",
        }

    @app.post("/projects")
    def create_project(data: ProjectInput, request: Request):
        user = principal(request)
        if not data.name.strip():
            raise DomainError("PROJECT_NAME_REQUIRED", "项目名称不能为空。", 422)
        pid = uid()
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            project = db.put(
                "project",
                pid,
                {"name": data.name.strip(), "allow_external_llm": False},
                pid,
                connection=c,
            )
            c.execute("INSERT INTO memberships VALUES(?,?,?)", (pid, user, "owner"))
            c.commit()
        ctx = Context(db, user, pid, trace_id=request.state.trace_id)
        request.state.ctx = ctx
        db.event(
            ctx,
            "api.request",
            "started",
            {"method": "POST", "path": "/projects"},
            span_id=ctx.trace_id[:16],
        )
        seed_knowledge(ctx, knowledge)
        return project

    @app.get("/projects")
    def projects(request: Request):
        from services.projects import listing

        return listing(db, principal(request))

    @app.get("/projects/trash")
    def project_trash(request: Request):
        from services.projects import listing

        return listing(db, principal(request), deleted=True)

    from schemas.contracts import ProjectRename, KnowledgeList, KnowledgeRead, WikiEdit

    @app.patch("/projects/{pid}")
    def rename_project(pid: str, data: ProjectRename, request: Request):
        from services.projects import rename

        return rename(context(request, pid, "project:manage"), data)

    @app.delete("/projects/{pid}")
    def delete_project(pid: str, request: Request):
        from services.projects import remove

        return remove(context(request, pid, "project:manage"))

    @app.post("/projects/{pid}/restore")
    def restore_project(pid: str, request: Request):
        from services.projects import restore

        return restore(db, principal(request), pid)

    @app.get("/projects/{pid}/knowledge/catalogue")
    def knowledge_catalogue(pid: str, request: Request):
        from services.knowledge_access import catalogue

        return catalogue(context(request, pid, "knowledge:read"))

    @app.post("/projects/{pid}/knowledge/read")
    async def knowledge_read(pid: str, data: KnowledgeRead, request: Request):
        return await gateway.call(
            context(request, pid, "knowledge:read"), "read_knowledge", data.model_dump()
        )

    @app.post("/projects/{pid}/knowledge/wiki-notes")
    def knowledge_note(pid: str, data: SourceInput, request: Request):
        from services.knowledge_access import create_note

        return create_note(context(request, pid, "wiki:draft"), knowledge, data)

    @app.patch("/projects/{pid}/wiki/{wid}")
    def edit_wiki(pid: str, wid: str, data: WikiEdit, request: Request):
        from services.knowledge_access import edit_wiki

        return edit_wiki(context(request, pid, "wiki:draft"), knowledge, wid, data)

    @app.delete("/projects/{pid}/wiki/{wid}")
    def delete_wiki(pid: str, wid: str, request: Request):
        from services.knowledge_access import delete_wiki

        return delete_wiki(context(request, pid, "wiki:draft"), knowledge, wid)

    @app.post("/projects/{pid}/wiki/{wid}/restore")
    def restore_wiki(pid: str, wid: str, request: Request):
        from services.knowledge_access import delete_wiki

        return delete_wiki(context(request, pid, "wiki:draft"), knowledge, wid, False)

    @app.post("/projects/{pid}/memberships")
    def membership(pid: str, data: MembershipInput, request: Request):
        ctx = context(request, pid, "project:manage")
        with db.connect() as c:
            if not c.execute(
                "SELECT 1 FROM users WHERE id=?", (data.user_id,)
            ).fetchone():
                raise DomainError("NOT_FOUND", "用户不存在。", 404)
            c.execute(
                "INSERT INTO memberships VALUES(?,?,?) ON CONFLICT(project_id,user_id) DO UPDATE SET role=excluded.role",
                (pid, data.user_id, data.role),
            )
        db.event(ctx, "membership", "changed", data.model_dump())
        return {"status": "updated"}

    @app.patch("/projects/{pid}/settings")
    def settings(pid: str, data: ProjectSettings, request: Request):
        ctx = context(request, pid, "project:manage")
        p = ctx.object("project", pid)
        p.update(data.model_dump())
        db.event(ctx, "project.settings", "changed", data.model_dump())
        return db.put("project", pid, p, pid)

    @app.post("/projects/{pid}/datasets")
    async def dataset(pid: str, data: DatasetInput, request: Request):
        ctx = context(request, pid, "dataset:write")
        return await asyncio.to_thread(analysis.create_dataset, ctx, data)

    @app.get("/projects/{pid}/datasets")
    def datasets(pid: str, request: Request):
        ctx = context(request, pid)
        return [
            {k: v for k, v in d.items() if k != "records"}
            for d in db.list("dataset", pid)
        ]

    @app.post("/projects/{pid}/imports")
    def begin_import(pid: str, data: ImportStart, request: Request):
        return ingestion.start(context(request, pid, "dataset:write"), data)

    @app.get("/projects/{pid}/access")
    def access(pid: str, request: Request):
        ctx = context(request, pid)
        return {"role": db.role(pid, ctx.user_id)}

    @app.get("/projects/{pid}/model/status")
    def model_status(pid: str, request: Request):
        return model_settings.status(context(request, pid))

    @app.put("/projects/{pid}/model/settings")
    def configure_model(pid: str, data: ModelConnectionInput, request: Request):
        return model_settings.save(context(request, pid, "project:manage"), data)

    @app.post("/projects/{pid}/model/test")
    async def test_model(pid: str, request: Request):
        ctx = context(request, pid, "project:manage")
        return await asyncio.to_thread(model_settings.test_connection, ctx)

    @app.get("/projects/{pid}/runs/{rid}/context")
    def run_context(pid: str, rid: str, request: Request):
        from services.presentation import task_context

        return task_context(context(request, pid), rid)

    @app.get("/projects/{pid}/runs/{rid}/analysis")
    async def describe_run(
        pid: str, rid: str, request: Request, subject_id: str | None = None
    ):
        return await gateway.call(
            context(request, pid),
            "analyze_results",
            {"run_id": rid, "subject_id": subject_id},
        )

    @app.get("/projects/{pid}/agent/profile")
    def agent_profile(pid: str, request: Request):
        ctx = context(request, pid)
        from utils.prompt_loader import (
            load_system_prompts,
            load_planner_prompts,
            load_report_prompts,
        )
        from storage.database import digest

        prompts = {
            "system": load_system_prompts(),
            "planner": load_planner_prompts(),
            "result_interpreter": (
                Path(__file__).resolve().parents[1] / "prompts/result_analysis.txt"
            ).read_text(encoding="utf-8"),
            "statistics_interpreter": (
                Path(__file__).resolve().parents[1] / "prompts/statistics_report.txt"
            ).read_text(encoding="utf-8"),
            "qc": agent.team.qc.prompt_path.read_text(encoding="utf-8"),
            "reviewer": agent.team.reviewer.prompt_path.read_text(encoding="utf-8"),
            "document_translation": (
                Path(__file__).resolve().parents[1] / "prompts/document_translation.txt"
            ).read_text(encoding="utf-8"),
        }
        prompt_map = {
            "system": {
                "role": "Reporter",
                "purpose": "基础约束与方法问答",
                "composition": ["system"],
            },
            "planner": {
                "role": "Planner",
                "purpose": "完整多步骤计划与观察驱动重规划",
                "composition": ["planner"],
            },
            "qc": {
                "role": "QC",
                "purpose": "解释全部被试的检查和缺失项",
                "composition": ["qc"],
            },
            "reviewer": {
                "role": "Reviewer",
                "purpose": "按需独立复核方案或结果",
                "composition": ["reviewer"],
            },
            "result_interpreter": {
                "role": "Reporter",
                "purpose": "解读已发布的各模型队列结果",
                "composition": ["system", "result_interpreter"],
            },
            "statistics_interpreter": {
                "role": "Reporter",
                "purpose": "解释实际统计报告",
                "composition": ["statistics_interpreter"],
            },
            "document_translation": {
                "role": "Reporter",
                "purpose": "将文献分段翻译为中文",
                "composition": ["document_translation"],
            },
        }
        return {
            "agent_count": 4,
            "prompt_count": len(prompts),
            "framework": [
                "LangGraph StateGraph",
                "LangChain create_agent",
                "ChatOpenAI",
            ],
            "strategy": "4个逻辑角色按需顺序协作，使用同一模型连接；提示词数量不代表Agent数量。Planner完整规划、执行观察与重规划，QC解释检查，Reviewer独立复核，Reporter按问答、结果、统计、翻译切换模板。数值计算和入库由Worker/服务执行。",
            "roles": [
                {
                    "name": "Planner",
                    "execution_style": "Plan-and-Execute：完整计划、逐步观察、受约束重规划",
                    "tools": ["AnalysisDecision", "ReplanDecision"],
                    "permission": "typed_workflow_actions",
                },
                {
                    "name": "QC",
                    "execution_style": "有限步只读 ReAct：读取检查证据，输出结构化建议",
                    "tools": list(agent.team.qc.allowed),
                    "permission": "read_only",
                },
                {
                    "name": "Reviewer",
                    "execution_style": "有限步只读 ReAct：独立核对方案、结果或统计",
                    "tools": list(agent.team.reviewer.allowed),
                    "permission": "read_only_advisory",
                },
                {
                    "name": "Reporter",
                    "execution_style": "方法问答用只读 ReAct；结果、统计、翻译用事实驱动单次生成",
                    "tools": [
                        "retrieve_evidence",
                        "list_knowledge",
                        "read_knowledge",
                        "get_results",
                    ],
                    "evidence_sources": [
                        "retrieve_evidence",
                        "analyze_results",
                        "get_statistical_report",
                    ],
                    "permission": "read_only_reporting",
                },
            ],
            "model": model_settings.status(ctx).get("model", ""),
            "tools": list(gateway.registry),
            "prompts": {
                k: {"text": v, "hash": digest(v), **prompt_map[k]}
                for k, v in prompts.items()
            },
        }

    @app.get("/projects/{pid}/runs/{rid}/overview")
    def run_overview(
        pid: str, rid: str, request: Request, subject_id: str | None = None
    ):
        from services.presentation import result_tables

        ctx = context(request, pid)
        job = analysis.get_run(ctx, rid)
        if job["kind"] != "analysis" or not job["result_ref"]:
            raise DomainError("NOT_READY", "尚未发布分析结果。")
        value = ctx.object("result", job["result_ref"])
        g, n, nodes = result_tables(
            value, subject_id=subject_id, include_nodes=subject_id is not None
        )
        plan = ctx.object("plan", job["plan_id"])
        dataset = ctx.object("dataset", plan["dataset_id"])
        return {
            "adapter_version": value.get("adapter_version", "旧版本未记录"),
            "display_id": job.get("display_id"),
            "completed_at": job.get("ended"),
            "dataset_id": dataset["id"],
            "dataset_name": dataset["name"],
            "sources": [
                {
                    "被试": r["subject_id"],
                    "SC文件": r.get("sc_filename") or "旧版未记录文件名",
                    "FC文件": r.get("fc_filename") or "旧版未记录文件名",
                }
                for r in dataset["records"]
            ],
            "global_rows": g,
            "network_rows": n,
            "node_rows": nodes,
            "subjects": list(dict.fromkeys(r["subject_id"] for r in value["results"])),
            "models": plan.get("models", ["statistical"]),
            "model_parameters": plan.get("model_parameters", {}),
            "biophysical_rows": [
                {
                    "被试": r["subject_id"],
                    "最优G": r["best_g"],
                    "拟合损失": r["best_loss"],
                    "有效候选": r["valid_candidates"],
                }
                for r in value.get("biophysical", [])
            ],
            "failures": value.get("failures", []),
            "files": list(value.get("files", {})),
        }

    @app.post("/projects/{pid}/datasets/{did}/coordinates")
    def attach_coordinates(pid: str, did: str, data: Coordinates, request: Request):
        ctx = context(request, pid, "dataset:write")
        from computation.registry import validate_coordinates
        from storage.database import digest

        old = ctx.object("dataset", did)
        validate_coordinates(data, old["atlas"])
        value = {
            k: v
            for k, v in old.items()
            if k not in ["id", "created", "project_id", "dataset_hash"]
        }
        value.update(
            coordinates=data.model_dump(),
            parent_dataset_id=did,
            name=old["name"] + " · XYZ",
        )
        value["dataset_hash"] = digest(value)
        new = ctx.db.put("dataset", pid, value)
        ctx.db.event(
            ctx,
            "dataset.coordinates",
            "finished",
            {"dataset_id": new["id"], "parent_dataset_id": did},
        )
        active = workspaces.activate_dataset(ctx, new["id"], parent_dataset_id=did)
        return {k: v for k, v in new.items() if k != "records"} | {"workspace": active}

    from services.atlas_catalog import PresetInput

    @app.get("/projects/{pid}/datasets/{did}/coordinate-options")
    def coordinate_options(pid: str, did: str, request: Request):
        from services.atlas_catalog import catalog

        return catalog(context(request, pid), did)

    @app.post("/projects/{pid}/datasets/{did}/coordinate-preset")
    def coordinate_preset(pid: str, did: str, data: PresetInput, request: Request):
        from services.atlas_catalog import attach

        ctx = context(request, pid, "dataset:write")
        result = attach(ctx, did, data)
        if result["id"] != did:
            result["workspace"] = workspaces.activate_dataset(
                ctx, result["id"], parent_dataset_id=did
            )
            if result["workspace"].get("metadata_id"):
                result["compatible_metadata_id"] = result["workspace"]["metadata_id"]
        return result

    @app.post("/projects/{pid}/imports/{iid}/pair")
    def import_pair(pid: str, iid: str, data: MatrixRecord, request: Request):
        return ingestion.pair(context(request, pid, "dataset:write"), iid, data)

    @app.post("/projects/{pid}/imports/{iid}/finalize")
    async def finish_import(pid: str, iid: str, request: Request):
        ctx = context(request, pid, "dataset:write")
        result = ingestion.finalize(ctx, iid)
        imported = ctx.object("import", iid)
        result["workspace"] = workspaces.activate_dataset(
            ctx, result["id"], inspect_data=not imported.get("start_agent")
        )
        if imported.get("start_agent"):
            from services.assistant_requests import enqueue

            queued = enqueue(
                ctx,
                ChatInput(
                    message="按当前模型设置生成完整分析方案，检查全部上传数据并逐步执行",
                    use_workspace=True,
                ),
                key="import:" + iid,
            )
            result["assistant_request"] = queued
            launch_request(queued["id"], pid)
        return result

    @app.post("/projects/{pid}/exports")
    def export_records(pid: str, data: ReportInput, request: Request):
        return reports.create(context(request, pid), data.kind, data.object_id)

    @app.get("/projects/{pid}/exports/{eid}/download")
    def export_download(pid: str, eid: str, request: Request):
        return FileResponse(
            reports.download(context(request, pid), eid),
            filename="SFC_records.zip",
            media_type="application/zip",
        )

    @app.get("/projects/{pid}/threads/{tid}/history")
    def thread_history(pid: str, tid: str, request: Request):
        return agent.history(context(request, pid), tid)

    @app.post("/projects/{pid}/datasets/{did}/inspect", status_code=202)
    async def inspect(pid: str, did: str, request: Request):
        return await gateway.call(
            context(request, pid, "dataset:write"),
            "inspect_dataset",
            {"dataset_id": did},
        )

    @app.get("/projects/{pid}/datasets/{did}/inspection")
    def inspection(pid: str, did: str, request: Request):
        ctx = context(request, pid)
        ctx.object("dataset", did)
        with db.connect() as c:
            job = c.execute(
                "SELECT * FROM jobs WHERE project_id=? AND dataset_id=? AND kind='inspection' ORDER BY created DESC LIMIT 1",
                (pid, did),
            ).fetchone()
        if not job:
            raise DomainError("NOT_INSPECTED", "尚未发起检查。", 404)
        return (
            ctx.object("inspection", job["result_ref"])
            if job["result_ref"]
            else analysis.public_job(job)
        )

    @app.post("/projects/{pid}/plans")
    def plan(pid: str, data: PlanInput, request: Request):
        return analysis.create_plan(context(request, pid, "plan:write"), data)

    @app.get("/projects/{pid}/plans")
    def plans(pid: str, request: Request):
        context(request, pid)
        return db.list("plan", pid)

    @app.post("/projects/{pid}/plans/{plan_id}/confirm")
    def confirm(pid: str, plan_id: str, data: ConfirmInput, request: Request):
        return analysis.confirm_plan(
            context(request, pid, "plan:write"), plan_id, data.expected_plan_hash
        )

    @app.post("/projects/{pid}/runs", status_code=202)
    async def submit(
        pid: str,
        data: SubmitInput,
        request: Request,
        idempotency_key: str = Header(alias="Idempotency-Key"),
    ):
        return await gateway.call(
            context(request, pid, "run:write"),
            "submit_run",
            dict(data.model_dump(), idempotency_key=idempotency_key),
        )

    @app.get("/projects/{pid}/runs")
    def runs(pid: str, request: Request):
        ctx = context(request, pid)
        from services.identity import decorate

        with db.connect() as c:
            return [
                decorate(ctx, analysis.public_job(r))
                for r in c.execute(
                    "SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC",
                    (pid,),
                )
            ]

    @app.get("/projects/{pid}/operations/by-key")
    def by_key(pid: str, key: str, request: Request):
        ctx = context(request, pid)
        if len(key) > 128:
            raise DomainError("INVALID_KEY", "幂等键过长。", 422)
        with db.connect() as c:
            row = c.execute(
                "SELECT job_id FROM idempotency_requests WHERE project_id=? AND actor_id=? AND key=?",
                (pid, ctx.user_id, key),
            ).fetchone()
        if not row:
            raise DomainError(
                "OPERATION_NOT_RECORDED",
                "尚未查到持久记录；这不证明原请求未执行，请按同键对账/重发。",
                404,
            )
        return analysis.get_run(ctx, row["job_id"])

    @app.get("/projects/{pid}/runs/{rid}")
    async def run(pid: str, rid: str, request: Request):
        return await gateway.call(
            context(request, pid), "get_operation_status", {"run_id": rid}
        )

    @app.get("/projects/{pid}/runs/{rid}/results")
    async def results(pid: str, rid: str, request: Request):
        return await gateway.call(context(request, pid), "get_results", {"run_id": rid})

    @app.post("/projects/{pid}/runs/{rid}/cancel")
    def cancel(pid: str, rid: str, request: Request):
        return analysis.cancel_run(context(request, pid, "run:write"), rid)

    @app.post("/projects/{pid}/runs/{rid}/retry")
    def retry(pid: str, rid: str, data: ConfirmInput, request: Request):
        return analysis.retry_run(
            context(request, pid, "run:write"), rid, data.expected_plan_hash
        )

    @app.get("/projects/{pid}/runs/{rid}/files/{name:path}")
    def download(pid: str, rid: str, name: str, request: Request):
        ctx = context(request, pid)
        job = analysis.get_run(ctx, rid)
        if not job["result_ref"]:
            raise DomainError("NOT_READY", "结果尚未发布。")
        result = ctx.object("result", job["result_ref"])
        if name not in result["files"]:
            raise DomainError("NOT_FOUND", "文件不存在。", 404)
        meta = result["files"][name]
        path = (db.root / meta["path"]).resolve()
        if (
            not path.is_relative_to(db.root / "artifacts" / pid)
            or analysis.file_hash(path) != meta["sha256"]
        ):
            raise DomainError("ARTIFACT_CHANGED", "产物路径或哈希校验失败。")
        return FileResponse(
            path,
            filename=Path(name).name,
            media_type={
                ".csv": "text/csv; charset=utf-8",
                ".json": "application/json",
                ".npy": "application/octet-stream",
            }.get(path.suffix, "application/octet-stream"),
        )

    @app.post("/projects/{pid}/tools")
    async def tool_call(pid: str, data: ToolInput, request: Request):
        return await gateway.call(context(request, pid), data.tool, data.arguments)

    from services.pdf_ingestion import PDFInput
    from services.knowledge_pipeline import KnowledgeUpload
    from rag.semantic import EmbeddingSettings

    @app.post("/projects/{pid}/knowledge/documents")
    async def knowledge_upload(pid: str, data: KnowledgeUpload, request: Request):
        from services.knowledge_pipeline import process

        return await asyncio.to_thread(
            process, context(request, pid, "wiki:draft"), knowledge, data
        )

    @app.get("/projects/{pid}/knowledge")
    def knowledge_overview(pid: str, request: Request):
        from services.knowledge_pipeline import overview

        return overview(context(request, pid, "knowledge:read"), knowledge)

    @app.post("/projects/{pid}/knowledge/documents/{did}/translation")
    def start_translation(pid: str, did: str, request: Request):
        from services.document_translation import request_translation

        return request_translation(context(request, pid, "wiki:draft"), did)

    @app.get("/projects/{pid}/knowledge/documents/{did}/translation")
    def translation_status(pid: str, did: str, request: Request):
        from services.document_translation import status

        ctx = context(request, pid, "knowledge:read")
        ctx.object("knowledge_document", did)
        return status(ctx, did)

    @app.get("/projects/{pid}/knowledge/documents/{did}/translation/download")
    def translation_download(pid: str, did: str, request: Request):
        from services.document_translation import identifier

        ctx = context(request, pid, "knowledge:read")
        ctx.object("knowledge_document", did)
        item = ctx.object("document_translation", identifier(ctx, did))
        if not item.get("markdown_path"):
            raise DomainError(
                "TRANSLATION_NOT_READY", "译文还未生成，请等待后台Worker。"
            )
        path = (db.root / item["markdown_path"]).resolve()
        if (
            not path.is_relative_to(db.root / "knowledge" / pid)
            or analysis.file_hash(path) != item["markdown_sha256"]
        ):
            raise DomainError("ARTIFACT_CHANGED", "译文文件校验失败。")
        return FileResponse(
            path,
            filename="translation_zh.md",
            media_type="text/markdown; charset=utf-8",
        )

    @app.post("/projects/{pid}/knowledge/entries/{entry_id}/retry")
    async def retry_knowledge_entry(pid: str, entry_id: str, request: Request):
        from services.knowledge_management import retry

        return await asyncio.to_thread(
            retry, context(request, pid, "wiki:draft"), knowledge, entry_id
        )

    @app.delete("/projects/{pid}/knowledge/entries/{entry_id}")
    def delete_knowledge_entry(pid: str, entry_id: str, request: Request):
        from services.knowledge_management import set_deleted

        return set_deleted(
            context(request, pid, "wiki:draft"), knowledge, entry_id, True
        )

    @app.post("/projects/{pid}/knowledge/entries/{entry_id}/restore")
    def restore_knowledge_entry(pid: str, entry_id: str, request: Request):
        from services.knowledge_management import set_deleted

        return set_deleted(
            context(request, pid, "wiki:draft"), knowledge, entry_id, False
        )

    @app.post("/projects/{pid}/knowledge/index")
    async def knowledge_reindex(pid: str, request: Request):
        from rag.local_index import build

        return await asyncio.to_thread(
            build, context(request, pid, "wiki:draft"), knowledge
        )

    @app.post("/projects/{pid}/sources/pdf")
    async def pdf_source(pid: str, data: PDFInput, request: Request):
        from services.pdf_ingestion import ingest

        return await asyncio.to_thread(
            ingest, context(request, pid, "wiki:draft"), knowledge, data
        )

    @app.post("/projects/{pid}/documents/{document_id}/wiki-draft")
    def document_wiki_draft(pid: str, document_id: str, request: Request):
        from services.pdf_ingestion import document_wiki

        return document_wiki(
            context(request, pid, "wiki:draft"), knowledge, document_id
        )

    @app.get("/projects/{pid}/embeddings")
    def embedding_status(pid: str, request: Request):
        from rag.semantic import get_settings

        return get_settings(context(request, pid, "knowledge:read"))

    @app.put("/projects/{pid}/embeddings")
    def embedding_settings(pid: str, data: EmbeddingSettings, request: Request):
        from rag.semantic import save

        return save(context(request, pid, "project:manage"), data)

    @app.post("/projects/{pid}/embeddings/rebuild")
    async def embedding_rebuild(pid: str, request: Request):
        from rag.semantic import build

        ctx = context(request, pid, "project:manage")
        ctx.deadline = time.monotonic() + 120
        return await asyncio.to_thread(build, ctx, knowledge)

    @app.post("/projects/{pid}/sources")
    def source(pid: str, data: SourceInput, request: Request):
        return knowledge.add_source(
            context(request, pid, "wiki:draft"), data.title, data.text, data.locator
        )

    @app.get("/projects/{pid}/sources")
    def sources(pid: str, request: Request):
        context(request, pid, "knowledge:read")
        return [s for s in db.list("source", pid) if not s.get("deleted")]

    @app.put("/projects/{pid}/sources/{sid}")
    def edit_source(pid: str, sid: str, data: SourceEdit, request: Request):
        return knowledge.replace_source(
            context(request, pid, "wiki:publish"), sid, data
        )

    @app.post("/projects/{pid}/wiki")
    def wiki(pid: str, data: WikiInput, request: Request):
        return knowledge.draft_wiki(context(request, pid, "wiki:draft"), data)

    @app.post("/projects/{pid}/sources/{sid}/wiki-draft")
    def suggest_wiki(pid: str, sid: str, request: Request):
        return knowledge.suggest_draft(context(request, pid, "wiki:draft"), sid)

    @app.get("/projects/{pid}/wiki")
    def wiki_pages(pid: str, request: Request):
        context(request, pid, "knowledge:read")
        from services.knowledge_access import wiki_hash

        return [
            dict(w, content_hash=wiki_hash(w))
            for w in db.list("wiki", pid)
            if not w.get("deleted")
            and not any(
                (db.get("source", sid, pid) or {}).get("deleted")
                for sid in w.get("evidence", {})
            )
        ]

    @app.get("/projects/{pid}/wiki/{wid}/evidence")
    def wiki_evidence(pid: str, wid: str, request: Request):
        ctx = context(request, pid, "knowledge:read")
        page = ctx.object("wiki", wid)
        versions = []
        for sid, h in page["evidence"].items():
            source = db.get(
                "source_version",
                __import__("storage.database", fromlist=["digest"]).digest([sid, h]),
                pid,
            )
            current = ctx.object("source", sid)
            if not source and current["hash"] == h:
                source = current
            versions.append(
                {
                    "source_id": sid,
                    "expected_hash": h,
                    "current_hash": current["hash"],
                    "stale": current["hash"] != h,
                    "source": source,
                }
            )
        return {"wiki": page, "evidence": versions}

    @app.post("/projects/{pid}/wiki/{wid}/publish")
    def publish(pid: str, wid: str, request: Request):
        return knowledge.publish_wiki(context(request, pid, "wiki:publish"), wid)

    from schemas.workspace import WorkspacePatch
    from schemas.statistics import MetadataInput, StatisticsInput
    from services import workspace as workspaces
    from services import statistics as statistical_service

    @app.get("/projects/{pid}/workspace")
    def workspace_get(pid: str, request: Request):
        return workspaces.summary(context(request, pid))

    @app.get("/projects/{pid}/activity")
    def activity(pid: str, request: Request, session_id: str | None = None):
        from services.activity import get

        return get(context(request, pid), session_id)

    @app.post("/projects/{pid}/assistant/messages", status_code=202)
    async def assistant_message(pid: str, data: ChatInput, request: Request):
        from services.assistant_requests import enqueue

        item = enqueue(
            context(request, pid), data, request.headers.get("Idempotency-Key")
        )
        launch_request(item["id"], pid)
        return item

    @app.get("/projects/{pid}/assistant/requests/{request_id}")
    def assistant_request(pid: str, request_id: str, request: Request):
        from services.assistant_requests import public

        ctx = context(request, pid)
        item = ctx.object("assistant_request", request_id)
        if item["actor_id"] != ctx.user_id:
            raise DomainError("FORBIDDEN", "无权查看该对话请求。", 403)
        return public(item)

    @app.post("/projects/{pid}/assistant/requests/{request_id}/retry")
    async def retry_assistant_request(pid: str, request_id: str, request: Request):
        from services.assistant_requests import public

        ctx = context(request, pid)
        item = ctx.object("assistant_request", request_id)
        if item["actor_id"] != ctx.user_id:
            raise DomainError("FORBIDDEN", "无权重试该请求。", 403)
        if item["status"] != "failed":
            raise DomainError("REQUEST_NOT_FAILED", "只有失败的对话请求可以重试。")
        item.update(status="queued", busy_until=0, error=None)
        db.put("assistant_request", pid, item, request_id)
        launch_request(request_id, pid)
        return public(item)

    @app.patch("/projects/{pid}/workspace")
    def workspace_patch(pid: str, data: WorkspacePatch, request: Request):
        return workspaces.update(context(request, pid), data)

    @app.post("/projects/{pid}/metadata")
    def metadata_upload(pid: str, data: MetadataInput, request: Request):
        return statistical_service.import_metadata(
            context(request, pid, "dataset:write"), data
        )

    @app.post("/projects/{pid}/statistics")
    async def compute_statistics(pid: str, data: StatisticsInput, request: Request):
        return await gateway.call(
            context(request, pid), "run_statistics", data.model_dump()
        )

    @app.get("/projects/{pid}/statistics/{report_id}")
    def statistics_report(pid: str, report_id: str, request: Request):
        return statistical_service.public_report(
            context(request, pid).object("statistical_report", report_id)
        )

    @app.get("/projects/{pid}/statistics/{report_id}/files/{name}")
    def statistics_file(pid: str, report_id: str, name: str, request: Request):
        ctx = context(request, pid)
        report = ctx.object("statistical_report", report_id)
        if name not in report["files"]:
            raise DomainError("NOT_FOUND", "文件不存在。", 404)
        meta = report["files"][name]
        path = (db.root / meta["path"]).resolve()
        if (
            not path.is_relative_to(db.root / "artifacts" / pid)
            or analysis.file_hash(path) != meta["sha256"]
        ):
            raise DomainError("ARTIFACT_CHANGED", "统计文件校验失败。")
        return FileResponse(path, filename=name)

    @app.post("/projects/{pid}/chat")
    async def chat(pid: str, data: ChatInput, request: Request):
        ctx = context(request, pid)
        origin = workspaces.get(ctx) if data.use_workspace else None
        if origin:
            fields = data.model_fields_set
            for field in ["thread_id", "run_id", "dataset_id", "metadata_id"]:
                if field not in fields:
                    setattr(data, field, origin.get(field))
            # Repair workspaces saved by older versions that still reference an
            # old task. A dataset switch starts a fresh task automatically.
            if data.thread_id and data.dataset_id:
                old_task = agent.workflow.load(ctx, data.thread_id)
                if old_task and old_task.get("dataset_id") not in [
                    None,
                    data.dataset_id,
                ]:
                    data.thread_id = None
                    data.run_id = None
        model_state = model_settings.status(ctx)
        ctx.model_timeout = model_state.get("timeout_seconds", 12)
        chat_timeout = min(180, max(30, 3 * ctx.model_timeout + 5))
        ctx.deadline = time.monotonic() + chat_timeout
        try:
            reply = await asyncio.wait_for(
                asyncio.to_thread(
                    agent.execute,
                    ctx,
                    data.message,
                    data.thread_id,
                    data.run_id,
                    data.dataset_id,
                    None,
                    False,
                    data.models,
                    (
                        data.model_parameters.model_dump(exclude_unset=True)
                        if data.model_parameters
                        else None
                    ),
                    data.metadata_id,
                    (
                        {
                            "models": origin["models"],
                            "model_parameters": origin["model_parameters"],
                            "parameters": origin["parameters"],
                        }
                        if origin
                        else None
                    ),
                    (
                        data.parameters.model_dump(exclude_none=True)
                        if data.parameters
                        else None
                    ),
                    (
                        data.statistics_request.model_dump()
                        if data.statistics_request
                        else None
                    ),
                    [r.model_dump() for r in data.knowledge_refs],
                ),
                chat_timeout,
            )
            if origin:
                reply["workspace"] = workspaces.bind_reply(ctx, reply, origin)
            return reply
        except asyncio.TimeoutError:
            raise DomainError(
                "CHAT_TIMEOUT",
                "对话达到总deadline。请刷新原会话核对持久状态；已有操作可能仍在完成，勿另建任务重复提交。",
                504,
            )

    def private_thread(ctx, thread_id):
        with db.connect() as c:
            row = c.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
        if (
            not row
            or row["project_id"] != ctx.project_id
            or row["actor_id"] != ctx.user_id
        ):
            raise DomainError("THREAD_FORBIDDEN", "会话不属于当前主体和项目。", 403)

    @app.get("/projects/{pid}/threads/{thread_id}/task")
    def agent_task(pid: str, thread_id: str, request: Request):
        ctx = context(request, pid)
        private_thread(ctx, thread_id)
        state = agent.workflow.public(agent.workflow.load(ctx, thread_id))
        if state:
            job_id = state.get("run_id") or state.get("inspection_job_id")
            if job_id:
                state["live_operation"] = analysis.get_run(ctx, job_id)
        return {"task": state}

    @app.post("/projects/{pid}/threads/{thread_id}/resume")
    async def resume_agent_task(pid: str, thread_id: str, request: Request):
        ctx = context(request, pid)
        private_thread(ctx, thread_id)
        if not agent.workflow.load(ctx, thread_id):
            raise DomainError("NO_AGENT_TASK", "此会话没有可恢复的分析任务。", 404)
        # Status refresh/checkpoint continuation is deterministic and never invokes
        # the LLM. A backend Worker handles long computation independently.
        ctx.deadline = time.monotonic() + 90
        current = workspaces.get(ctx)
        active = current.get("thread_id") == thread_id
        reply = await asyncio.to_thread(
            agent.execute,
            ctx,
            "继续当前任务",
            thread_id,
            None,
            current.get("dataset_id") if active else None,
            None,
            True,
            workspace_preferences=(
                {k: current[k] for k in ["models", "parameters", "model_parameters"]}
                if active
                else None
            ),
        )

        if current.get("thread_id") == thread_id:
            reply["workspace"] = workspaces.bind_reply(ctx, reply, current)
        return reply

    @app.post("/projects/{pid}/threads/{thread_id}/confirm")
    async def confirm_agent_task(
        pid: str, thread_id: str, data: TaskConfirmation, request: Request
    ):
        ctx = context(request, pid, "run:write")
        private_thread(ctx, thread_id)
        current = workspaces.get(ctx)
        if current.get("thread_id") == thread_id:
            task = agent.workflow.load(ctx, thread_id) or {}
            if any(
                task.get(k) != current.get(k)
                for k in ["dataset_id", "models", "parameters", "model_parameters"]
            ):
                raise DomainError(
                    "WORKSPACE_PLAN_CHANGED",
                    "数据或参数已更改，请先生成当前方案后再确认。",
                )
        ctx.deadline = time.monotonic() + 90
        reply = await asyncio.to_thread(
            agent.execute, ctx, "确认此方案并提交", thread_id, None, None, data
        )

        current = workspaces.get(ctx)
        if current.get("thread_id") == thread_id:
            reply["workspace"] = workspaces.bind_reply(ctx, reply, current)
        return reply

    @app.get("/projects/{pid}/threads")
    def threads(pid: str, request: Request):
        ctx = context(request, pid)
        with db.connect() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT id,busy_until FROM threads WHERE project_id=? AND actor_id=? ORDER BY rowid DESC",
                    (pid, ctx.user_id),
                )
            ]

    @app.get("/projects/{pid}/traces")
    def traces(pid: str, request: Request):
        ctx = context(request, pid)
        events = db.events(pid)
        if db.role(pid, ctx.user_id) != "owner":
            events = [e for e in events if e["actor_id"] == ctx.user_id]
        return events[-2000:]

    @app.get("/projects/{pid}/traces/{trace_id}/replay")
    def replay(pid: str, trace_id: str, request: Request):
        ctx = context(request, pid)
        events = db.events(pid, trace_id)
        if db.role(pid, ctx.user_id) != "owner" and any(
            e["actor_id"] != ctx.user_id for e in events
        ):
            raise DomainError("FORBIDDEN", "无权回放其他主体的会话。", 403)
        inputs = []
        for e in events:
            ref = e["data"].get("input_ref")
            if ref:
                data = db.get("model_input", ref, pid)
                if data:
                    inputs.append(data)
        return {
            "mode": "recorded_evidence_only",
            "external_calls_executed": False,
            "events": events,
            "model_input_snapshots": inputs,
        }

    @app.get("/projects/{pid}/metrics")
    def metrics(pid: str, request: Request):
        context(request, pid)
        with db.connect() as c:
            jobs = [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM jobs WHERE project_id=? AND kind='analysis'", (pid,)
                )
            ]
            costs = [
                dict(r)
                for r in c.execute("SELECT * FROM costs WHERE project_id=?", (pid,))
            ]
        events = db.events(pid)
        lat = [
            e["data"]["duration_ms"]
            for e in events
            if e["stage"] == "api.request" and e["event"] == "finished"
        ]
        routes = {}
        for e in events:
            if e["stage"] == "api.request" and e["event"] == "finished":
                routes.setdefault(e["data"]["route"], []).append(
                    e["data"]["duration_ms"]
                )
        terminal = [
            j for j in jobs if j["status"] in ["completed", "partial", "failed"]
        ]
        chat_traces = {
            e["trace_id"]
            for e in events
            if e["stage"] == "router.rules"
            and e["data"].get("request_kind", "chat") == "chat"
        }
        tool_starts = [
            e
            for e in events
            if e["stage"].startswith("tool.") and e["event"] == "started"
        ]
        tool_finished = [
            e
            for e in events
            if e["stage"].startswith("tool.") and e["event"] == "finished"
        ]
        chat_tool_calls = sum(e["trace_id"] in chat_traces for e in tool_starts)
        chat_model_calls = sum(
            e["trace_id"] in chat_traces
            and e["stage"] == "llm.call"
            and e["event"] == "started"
            for e in events
        )
        task_latencies = [
            (j["ended"] - j["started"]) * 1000
            for j in terminal
            if j["ended"] is not None and j["started"] is not None
        ]
        phases = {}
        model_ends = {
            e["span_id"]: e["event"]
            for e in events
            if e["stage"] == "llm.call" and e["event"] in ["finished", "failed"]
        }
        for e in events:
            if e["stage"] == "llm.call" and e["event"] == "started":
                phase = e["data"].get("phase", "answer")
                row = phases.setdefault(
                    phase, {"attempts": 0, "returned": 0, "failed": 0}
                )
                row["attempts"] += 1
                row["returned"] += model_ends.get(e["span_id"]) == "finished"
                row["failed"] += model_ends.get(e["span_id"]) == "failed"
        return {
            "analysis_runs": len(jobs),
            "terminal_runs": len(terminal),
            "full_success_rate": (
                sum(j["status"] == "completed" for j in terminal) / len(terminal)
                if terminal
                else None
            ),
            "partial_runs": sum(j["status"] == "partial" for j in jobs),
            "analysis_latency_samples": len(task_latencies),
            "analysis_execution_p95_ms": (
                float(np.percentile(task_latencies, 95)) if task_latencies else None
            ),
            "analysis_latency_scope": "first_start_to_terminal_end_including_attempt_recovery_excluding_queue",
            "chat_trace_count": len(chat_traces),
            "workflow_continuations": sum(
                e["stage"] == "router.rules"
                and e["data"].get("request_kind") == "continuation"
                for e in events
            ),
            "workflow_confirmation_requests": sum(
                e["stage"] == "router.rules"
                and e["data"].get("request_kind") == "confirmation"
                for e in events
            ),
            "human_approvals": sum(
                e["stage"] == "task.approval" and e["event"] == "confirmed"
                for e in events
            ),
            "avg_tool_calls_per_chat": (
                chat_tool_calls / len(chat_traces) if chat_traces else None
            ),
            "avg_model_calls_per_chat": (
                chat_model_calls / len(chat_traces) if chat_traces else None
            ),
            "avg_invocations_per_chat": (
                (chat_tool_calls + chat_model_calls) / len(chat_traces)
                if chat_traces
                else None
            ),
            "step_definition": "started_tool_and_model_invocations_per_routed_chat_including_failed_calls_not_hidden_reasoning_steps",
            "tool_calls_started": len(tool_starts),
            "tool_calls_finished": len(tool_finished),
            "tool_protocol_success_rate": (
                len(tool_finished) / len(tool_starts) if tool_starts else None
            ),
            "tool_attempt_failures": sum(
                e["stage"].startswith("tool.") and e["event"] == "attempt_failed"
                for e in events
            ),
            "api_latency_samples": len(lat),
            "api_latency_p95_ms": float(np.percentile(lat, 95)) if lat else None,
            "latency_by_route": {
                r: {"n": len(v), "p95_ms": float(np.percentile(v, 95))}
                for r, v in routes.items()
            },
            "latency_scope": "local_API_routes_mixed_for_diagnostics_not_an_interactive_SLO",
            "llm_calls": sum(c["provider"] != "embedding" for c in costs),
            "embedding_calls": sum(c["provider"] == "embedding" for c in costs),
            "external_calls": len(costs),
            "known_estimated_cost_cny": (
                sum(c["amount"] for c in costs if c["amount"] is not None)
                if any(c["amount"] is not None for c in costs)
                else None
            ),
            "calls_with_unknown_cost": sum(c["amount"] is None for c in costs),
            "cost_basis": "configured_CNY_rate_estimate_not_provider_invoice",
            "llm_by_phase": phases,
            "degraded_answers": sum(
                e["stage"] == "answer"
                and e["event"] == "finished"
                and e["data"].get("mode") == "degraded_extractive"
                for e in events
            ),
            "input_tokens_known": sum(c["input_tokens"] or 0 for c in costs),
            "calls_with_unknown_usage": sum(
                c["input_tokens"] is None or c["output_tokens"] is None for c in costs
            ),
            "output_tokens_known": sum(c["output_tokens"] or 0 for c in costs),
            "external_cost": (
                None
                if any(c["amount"] is None for c in costs)
                else sum(c["amount"] for c in costs)
            ),
            "external_cost_status": (
                "unknown"
                if any(c["amount"] is None for c in costs)
                else "no_external_calls" if not costs else "known"
            ),
            "tool_schema_errors": sum(
                e["event"] == "blocked"
                and e["stage"].startswith("tool.")
                and e["data"].get("code") == "INVALID_ARGUMENTS"
                for e in events
            ),
            "tool_semantic_accuracy": None,
            "note": "实测工程统计不等于科学正确率；语义准确率由标注评测runner产生。",
        }

    return app
