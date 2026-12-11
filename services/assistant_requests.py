"""Durable chat requests with immediate UI acknowledgement and background execution."""

import json, time
from storage.database import uid, digest
from services.security import Context, DomainError
from schemas.contracts import ChatInput


def enqueue(ctx, data, key=None):
    from services import workspace

    ctx.require("read")
    ws = workspace.summary(ctx)
    if data.knowledge_refs:
        from schemas.contracts import KnowledgeRead
        from services.knowledge_access import read

        for ref in data.knowledge_refs:
            read(ctx, KnowledgeRead(reference=ref, max_chars=500))
    if data.dataset_id is not None and data.dataset_id != ws.get("dataset_id"):
        raise DomainError("WORKSPACE_CHANGED", "当前数据已更新，请刷新后继续。")
    key = key or uid()
    request_id = digest(["assistant-request", ctx.project_id, ctx.user_id, key])
    old = ctx.db.get("assistant_request", request_id, ctx.project_id)
    if old:
        if old["payload_hash"] != digest(data.model_dump()):
            raise DomainError("REQUEST_CONFLICT", "同一请求编号对应了不同内容。")
        return public(old)
    tid = ws.get("thread_id") or uid()
    with ctx.db.connect() as c:
        c.execute(
            "INSERT OR IGNORE INTO threads(id,project_id,actor_id) VALUES(?,?,?)",
            (tid, ctx.project_id, ctx.user_id),
        )
    if not ws.get("thread_id"):
        from schemas.workspace import WorkspacePatch

        workspace.update(
            ctx, WorkspacePatch(expected_revision=ws["revision"], thread_id=tid)
        )
    origin = workspace.get(ctx)
    obj = ctx.db.put(
        "assistant_request",
        ctx.project_id,
        dict(
            status="queued",
            actor_id=ctx.user_id,
            thread_id=tid,
            session_id=ws.get("analysis_session_id"),
            display_id=ws.get("display_id"),
            trace_id=ctx.trace_id,
            created=time.time(),
            updated=time.time(),
            busy_until=0,
            origin=origin,
            payload=data.model_dump(),
            payload_hash=digest(data.model_dump()),
            reply=None,
            error=None,
        ),
        request_id,
    )
    ctx.db.event(
        ctx, "assistant.request", "queued", {"request_id": request_id, "thread_id": tid}
    )
    return public(obj)


def public(obj):
    return {
        k: obj.get(k)
        for k in [
            "id",
            "status",
            "thread_id",
            "display_id",
            "created",
            "updated",
            "reply",
            "error",
        ]
    }


def process(db, request_id, project_id):
    owner = uid()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE id=? AND kind='assistant_request' AND project_id=?",
            (request_id, project_id),
        ).fetchone()
        if not row:
            return False
        item = json.loads(row["data"])
        if (
            item["status"] not in ["queued", "running"]
            or item.get("busy_until", 0) > time.time()
        ):
            return False
        item.update(
            status="running",
            owner=owner,
            busy_until=time.time() + 210,
            updated=time.time(),
        )
        db.put("assistant_request", project_id, item, request_id, connection=c)
        c.commit()
    ctx = Context(
        db,
        item["actor_id"],
        project_id,
        trace_id=item["trace_id"],
        deadline=time.monotonic() + 180,
        max_calls=35,
        session_id=item.get("session_id"),
    )
    try:
        from agent.tools.middleware import ToolGateway
        from agent.tools.agent_tools import register_tools
        from agent.react_agent import ReactAgent
        from rag.vector_store import VectorStoreService
        from services import workspace

        gateway = ToolGateway()
        register_tools(gateway, VectorStoreService(db))
        agent = ReactAgent(db, gateway)
        data = ChatInput.model_validate(item["payload"])
        origin = item["origin"]
        model_params = (
            data.model_parameters.model_dump(exclude_unset=True)
            if data.model_parameters
            else None
        )
        reply = agent.execute(
            ctx,
            data.message,
            item["thread_id"],
            origin.get("run_id"),
            origin.get("dataset_id"),
            models=data.models,
            model_parameters=model_params,
            metadata_id=origin.get("metadata_id"),
            workspace_preferences={
                k: origin[k] for k in ["models", "model_parameters", "parameters"]
            },
            parameters=(
                data.parameters.model_dump(exclude_none=True)
                if data.parameters
                else None
            ),
            statistics_request=(
                data.statistics_request.model_dump()
                if data.statistics_request
                else None
            ),
            knowledge_refs=[r.model_dump() for r in data.knowledge_refs],
        )
        reply["workspace"] = workspace.bind_reply(ctx, reply, origin)
        item.update(status="completed", reply=reply, error=None)
    except DomainError as exc:
        if exc.code == "CONVERSATION_BUSY":
            item.update(status="queued", error=None)
        else:
            item.update(
                status="failed", error={"code": exc.code, "message": exc.message}
            )
    except Exception as exc:
        item.update(
            status="failed",
            error={
                "code": "ASSISTANT_REQUEST_FAILED",
                "message": "本次任务未完成，可重试；已保存的计算与结果保留。",
            },
        )
        db.event(
            ctx,
            "assistant.request",
            "failed",
            {"request_id": request_id, "exception": type(exc).__name__},
        )
    item.update(updated=time.time(), busy_until=0, owner=None)
    db.put("assistant_request", project_id, item, request_id)
    return True


def run_pending(db):
    with db.connect() as c:
        rows = c.execute(
            "SELECT id,project_id FROM objects WHERE kind='assistant_request' AND json_extract(data,'$.status') IN ('queued','running') AND COALESCE(json_extract(data,'$.busy_until'),0)<? ORDER BY created LIMIT 1",
            (time.time(),),
        ).fetchall()
    return process(db, rows[0]["id"], rows[0]["project_id"]) if rows else False
