"""Private durable active context: one dataset/thread/run, no three selectors."""

import json
from schemas.workspace import WorkspacePatch
from schemas.model_parameters import ModelParameters
from services.security import DomainError
from services.analysis import public_job
from storage.database import digest


def identifier(ctx):
    return digest(["workspace-v07", ctx.project_id, ctx.user_id])


def get(ctx):
    ctx.require("read")
    value = ctx.db.get("workspace", identifier(ctx), ctx.project_id)
    if value:
        if "parameters" not in value:
            from agent.task_workflow import DEFAULT_PARAMETERS

            value["parameters"] = dict(DEFAULT_PARAMETERS)
        return value
    datasets = ctx.db.list("dataset", ctx.project_id)
    dataset = datasets[-1] if datasets else None
    run = None
    with ctx.db.connect() as c:
        jobs = c.execute(
            "SELECT * FROM jobs WHERE project_id=? AND kind='analysis' AND status IN ('completed','partial') ORDER BY COALESCE(ended,created) DESC,created DESC",
            (ctx.project_id,),
        ).fetchall()
    for job in jobs:
        plan = ctx.db.get("plan", job["plan_id"], ctx.project_id)
        if plan and (not dataset or plan["dataset_id"] == dataset["id"]):
            run = job
            break
    from agent.task_workflow import DEFAULT_PARAMETERS

    return {
        "parameters": dict(DEFAULT_PARAMETERS),
        "revision": 0,
        "actor_id": ctx.user_id,
        "dataset_id": dataset["id"] if dataset else None,
        "run_id": run["id"] if run else None,
        "thread_id": None,
        "metadata_id": None,
        "models": ["statistical"],
        "model_parameters": ModelParameters().model_dump(),
    }


def update(ctx, data: WorkspacePatch):
    ctx.require("read")
    old = get(ctx)
    patch = data.model_dump(exclude_unset=True)
    expected = patch.pop("expected_revision", None)
    if expected is not None and expected != old["revision"]:
        raise DomainError("WORKSPACE_CHANGED", "工作台状态已更新，请刷新后重试。", 409)
    if patch.get("parameters") is None:
        patch.pop("parameters", None)
    if patch.get("models") is None:
        patch.pop("models", None)
    if patch.get("model_parameters") is None:
        patch.pop("model_parameters", None)
    for name, kind in [
        ("dataset_id", "dataset"),
        ("metadata_id", "participant_metadata"),
    ]:
        if patch.get(name):
            ctx.object(kind, patch[name])
    if patch.get("thread_id"):
        with ctx.db.connect() as c:
            thread = c.execute(
                "SELECT * FROM threads WHERE id=?", (patch["thread_id"],)
            ).fetchone()
        if (
            not thread
            or thread["project_id"] != ctx.project_id
            or thread["actor_id"] != ctx.user_id
        ):
            raise DomainError("THREAD_FORBIDDEN", "会话不属于当前用户和项目。", 403)
    if patch.get("run_id"):
        from services.analysis import get_run

        job = get_run(ctx, patch["run_id"])
        if job["kind"] != "analysis":
            raise DomainError("WRONG_OPERATION_KIND", "只能关联分析任务。", 422)
        plan = ctx.object("plan", job["plan_id"])
        from services.identity import for_run

        session = for_run(ctx, job)
        if session:
            patch["analysis_session_id"] = session["id"]
        patch.setdefault("dataset_id", plan["dataset_id"])
        if patch["dataset_id"] != plan["dataset_id"]:
            raise DomainError("WORKSPACE_RUN_DATASET", "任务与当前数据集不一致。", 422)
    if "dataset_id" in patch and patch["dataset_id"] != old["dataset_id"]:
        patch.setdefault("run_id", None)
        patch.setdefault("thread_id", None)
        patch.setdefault("metadata_id", None)
    if patch.get("metadata_id"):
        metadata = ctx.object("participant_metadata", patch["metadata_id"])
        if metadata["dataset_id"] != patch.get("dataset_id", old["dataset_id"]):
            raise DomainError(
                "WORKSPACE_METADATA_DATASET", "附加表必须属于当前数据版本。", 422
            )
    if patch.get("model_parameters"):
        merged = ModelParameters.model_validate(old["model_parameters"]).model_dump()
        for model, values in patch["model_parameters"].items():
            merged[model].update(values)
        patch["model_parameters"] = ModelParameters.model_validate(merged).model_dump()
    value = dict(old, **patch)
    if all(value.get(k) == old.get(k) for k in patch):
        return old
    value["revision"] = old["revision"] + 1
    # Optimistic concurrency is rechecked while holding the write transaction.
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE kind='workspace' AND id=? AND project_id=?",
            (identifier(ctx), ctx.project_id),
        ).fetchone()
        if row and json.loads(row["data"])["revision"] != old["revision"]:
            raise DomainError(
                "WORKSPACE_CHANGED", "另一请求已更新工作台，请刷新。", 409
            )
        out = ctx.db.put(
            "workspace", ctx.project_id, value, identifier(ctx), connection=c
        )
        c.commit()
    return out


def bind_reply(ctx, reply, origin):
    current = get(ctx)
    if current["revision"] != origin["revision"]:
        ctx.db.event(
            ctx,
            "workspace.bind",
            "skipped",
            {"reason": "context_changed_while_chat_running"},
        )
        return current
    task = reply.get("task") or {}
    if task.get("dataset_id") and task["dataset_id"] != origin.get("dataset_id"):
        ctx.db.event(
            ctx, "workspace.bind", "skipped", {"reason": "reply_dataset_mismatch"}
        )
        return current
    patch = {"thread_id": reply["thread_id"], "expected_revision": current["revision"]}
    if task.get("dataset_id"):
        patch["dataset_id"] = task["dataset_id"]
    if task or reply.get("run_id"):
        patch["run_id"] = reply.get("run_id")
    # Read-only questions must not reset the user's next-analysis controls to
    # the older task's settings. Only a deliberate plan edit synchronizes them.
    if task.get("models") and reply.get("intent") in ["configure", "inspect"]:
        patch["models"] = task["models"]
        patch["model_parameters"] = task.get(
            "model_parameters", current["model_parameters"]
        )
        patch["parameters"] = task["parameters"]
    return update(ctx, WorkspacePatch.model_validate(patch))


def activate_dataset(ctx, dataset_id, *, parent_dataset_id=None, inspect_data=True):
    """Bind a completed upload at the server, independent of UI reruns."""
    current = get(ctx)
    metadata_id = None
    if (
        parent_dataset_id
        and current.get("dataset_id") == parent_dataset_id
        and current.get("metadata_id")
    ):
        old = ctx.object("participant_metadata", current["metadata_id"])
        new = ctx.object("dataset", dataset_id)
        copied = ctx.db.put(
            "participant_metadata",
            ctx.project_id,
            dict(
                old,
                dataset_id=dataset_id,
                dataset_hash=new["dataset_hash"],
                parent_metadata_id=old["id"],
            ),
        )
        metadata_id = copied["id"]
    result = update(
        ctx,
        WorkspacePatch(
            expected_revision=current["revision"],
            dataset_id=dataset_id,
            thread_id=None,
            run_id=None,
            metadata_id=metadata_id,
        ),
    )
    from services.identity import create

    session = create(ctx, ctx.object("dataset", dataset_id))
    result["analysis_session_id"] = session["id"]
    ctx.db.put("workspace", ctx.project_id, result, identifier(ctx))
    from services.analysis import queue_inspection

    if inspect_data:
        queue_inspection(ctx, dataset_id)
    return result


def summary(ctx):
    value = get(ctx)
    d = ctx.object("dataset", value["dataset_id"]) if value["dataset_id"] else None
    value = dict(
        value,
        dataset_summary=(
            {
                "id": d["id"],
                "name": d["name"],
                "records": len(d["records"]),
                "nodes": len(d["atlas"]),
                "has_coordinates": bool(d.get("coordinates")),
            }
            if d
            else None
        ),
    )
    if value["metadata_id"]:
        m = ctx.object("participant_metadata", value["metadata_id"])
        value["metadata_summary"] = dict(
            m["summary"],
            id=m["id"],
            filename=m["filename"],
            columns=m.get("columns", []),
        )
    else:
        value["metadata_summary"] = None
    from services.identity import active, create

    session = active(ctx)
    if d and (not session or session["dataset_id"] != d["id"]):
        session = create(ctx, d)
        stored = get(ctx)
        stored["analysis_session_id"] = session["id"]
        ctx.db.put("workspace", ctx.project_id, stored, identifier(ctx))
    value["analysis_session_id"] = session["id"] if session else None
    value["display_id"] = session["display_id"] if session else None
    return value
