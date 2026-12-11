"""Resume persisted domain plans after a worker finishes; no browser polling dependency."""

import json, time
from services.security import Context
from storage.database import uid


def resume(db):
    with db.connect() as c:
        rows = c.execute(
            "SELECT * FROM agent_tasks WHERE json_extract(state,'$.execution') IS NOT NULL AND json_extract(state,'$.stage') IN ('inspecting','queued','running','outcome_unknown')"
        ).fetchall()
    for row in rows:
        owner = uid()
        with db.connect() as c:
            changed = c.execute(
                "UPDATE threads SET busy_until=?,busy_owner=? WHERE id=? AND busy_until<?",
                (time.time() + 120, owner, row["thread_id"], time.time()),
            ).rowcount
        if not changed:
            continue
        ctx = Context(
            db,
            row["actor_id"],
            row["project_id"],
            deadline=time.monotonic() + 90,
            max_calls=35,
        )
        try:
            from agent.tools.middleware import ToolGateway
            from agent.tools.agent_tools import register_tools
            from agent.task_workflow import TaskWorkflow
            from rag.vector_store import VectorStoreService
            from services.identity import active
            from services import workspace
            from schemas.workspace import WorkspacePatch

            task_state = json.loads(row["state"])
            session = active(ctx)
            ctx.session_id = task_state.get("analysis_session_id") or (
                session["id"] if session else None
            )
            gateway = ToolGateway()
            register_tools(gateway, VectorStoreService(db))
            workflow = TaskWorkflow(db, gateway)
            task = workflow.advance(ctx, row["thread_id"], {"action": "status"})
            ws = workspace.get(ctx)
            if (
                ws.get("thread_id") == row["thread_id"]
                and task.get("run_id")
                and ws.get("run_id") != task["run_id"]
            ):
                workspace.update(
                    ctx,
                    WorkspacePatch(
                        expected_revision=ws["revision"], run_id=task["run_id"]
                    ),
                )
        except Exception as exc:
            db.event(
                ctx,
                "execution.resume",
                "failed",
                {"exception": type(exc).__name__, "thread_id": row["thread_id"]},
            )
        finally:
            with db.connect() as c:
                c.execute(
                    "UPDATE threads SET busy_until=0,busy_owner=NULL WHERE id=? AND busy_owner=?",
                    (row["thread_id"], owner),
                )
