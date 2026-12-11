"""One user-facing analysis code, with original immutable IDs retained internally."""

import json, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
from storage.database import digest, uid


def create(ctx, dataset, *, new=False):
    key = digest(
        [
            "analysis-session-v10",
            ctx.project_id,
            ctx.user_id,
            dataset["id"],
            uid() if new else "initial",
        ]
    )
    old = ctx.db.get("analysis_session", key, ctx.project_id)
    if old:
        ctx.session_id = key
        return old
    stamp = time.time()
    title = (
        re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", "_", dataset["name"]).strip()[:60] or "SC-FC"
    )
    code = (
        title
        + "_"
        + datetime.fromtimestamp(stamp, ZoneInfo("Asia/Shanghai")).strftime(
            "%Y%m%d-%H%M%S"
        )
        + "_"
        + key[:4]
    )
    out = ctx.db.put(
        "analysis_session",
        ctx.project_id,
        dict(
            display_id=code,
            dataset_id=dataset["id"],
            dataset_name=dataset["name"],
            actor_id=ctx.user_id,
            created=stamp,
        ),
        key,
    )
    ctx.session_id = key
    return out


def active(ctx):
    key = digest(["workspace-v07", ctx.project_id, ctx.user_id])
    ws = ctx.db.get("workspace", key, ctx.project_id) or {}
    sid = getattr(ctx, "session_id", None) or ws.get("analysis_session_id")
    return ctx.db.get("analysis_session", sid, ctx.project_id) if sid else None


def bind_run(ctx, run_id, dataset_id):
    key = digest(["analysis-run-link", ctx.project_id, run_id])
    old = ctx.db.get("analysis_run_link", key, ctx.project_id)
    if old:
        return ctx.object("analysis_session", old["session_id"])
    session = active(ctx)
    if not session or session["dataset_id"] != dataset_id:
        session = create(ctx, ctx.object("dataset", dataset_id))
    ctx.db.put(
        "analysis_run_link",
        ctx.project_id,
        dict(run_id=run_id, session_id=session["id"]),
        key,
    )
    return session


def for_run(ctx, job):
    key = digest(["analysis-run-link", ctx.project_id, job["id"]])
    link = ctx.db.get("analysis_run_link", key, ctx.project_id)
    if link:
        return ctx.object("analysis_session", link["session_id"])
    plan = (
        ctx.db.get("plan", job.get("plan_id"), ctx.project_id)
        if job.get("plan_id")
        else None
    )
    did = (plan or {}).get("dataset_id") or job.get("dataset_id")
    if not did:
        return None
    d = ctx.object("dataset", did)
    # Existing jobs without a link are migrated individually, never collapsed
    # into whichever analysis happens to be active when history is opened.
    sid = digest(["historical-analysis", ctx.project_id, job["id"]])
    session = ctx.db.get("analysis_session", sid, ctx.project_id)
    if not session:
        code = (
            d["name"][:60]
            + "_"
            + datetime.fromtimestamp(
                job["created"], ZoneInfo("Asia/Shanghai")
            ).strftime("%Y%m%d-%H%M%S")
            + "_"
            + job["id"][:4]
        )
        session = ctx.db.put(
            "analysis_session",
            ctx.project_id,
            dict(
                display_id=code,
                dataset_id=did,
                dataset_name=d["name"],
                actor_id=job["actor_id"],
                created=job["created"],
            ),
            sid,
        )
    ctx.db.put(
        "analysis_run_link",
        ctx.project_id,
        dict(run_id=job["id"], session_id=session["id"]),
        key,
    )
    return session


def decorate(ctx, job):
    s = for_run(ctx, job)
    return dict(
        job,
        analysis_session_id=s["id"] if s else None,
        display_id=s["display_id"] if s else "文献处理",
    )
