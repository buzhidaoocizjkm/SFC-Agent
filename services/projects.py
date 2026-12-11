"""Rename and reversible project deletion; active work must settle first."""

import json, time
from services.security import Context, DomainError


def owned(db, user, pid):
    if db.role(pid, user) != "owner":
        raise DomainError("FORBIDDEN", "仅项目负责人可管理项目。", 403)
    value = db.get("project", pid, pid)
    if not value:
        raise DomainError("NOT_FOUND", "项目不存在。", 404)
    return value


def listing(db, user, deleted=False):
    with db.connect() as c:
        ids = [
            r[0]
            for r in c.execute(
                "SELECT project_id FROM memberships WHERE user_id=?"
                + (" AND role='owner'" if deleted else ""),
                (user,),
            )
        ]
    return [
        p
        for pid in ids
        if (p := db.get("project", pid, pid)) and bool(p.get("deleted")) == deleted
    ]


def rename(ctx, data):
    ctx.require("project:manage")
    name = data.name.strip()
    if not name:
        raise DomainError("PROJECT_NAME_REQUIRED", "项目名称不能为空。", 422)
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p = ctx.db.get("project", ctx.project_id, ctx.project_id)
        if data.expected_name is not None and p["name"] != data.expected_name:
            raise DomainError("PROJECT_CHANGED", "项目已被修改，请刷新后重试。")
        p.update(name=name, updated=time.time())
        value = ctx.db.put("project", ctx.project_id, p, ctx.project_id, connection=c)
        c.commit()
    ctx.db.event(ctx, "project.rename", "finished", {"name": name})
    return value


def remove(ctx):
    ctx.require("project:manage")
    stamp = time.time()
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        live = c.execute(
            "SELECT count(*) FROM jobs WHERE project_id=? AND status IN ('running','cancel_requested') AND lease_until>?",
            (ctx.project_id, stamp),
        ).fetchone()[0]
        live += c.execute(
            "SELECT count(*) FROM threads WHERE project_id=? AND busy_until>?",
            (ctx.project_id, stamp),
        ).fetchone()[0]
        requests = [
            (r[0], json.loads(r[1]))
            for r in c.execute(
                "SELECT kind,data FROM objects WHERE kind IN ('assistant_request','knowledge_ingestion') AND project_id=?",
                (ctx.project_id,),
            )
        ]
        if live or any(
            r.get("status") in ["running", "processing"]
            and r.get("busy_until", 0) > stamp
            for _, r in requests
        ):
            raise DomainError(
                "PROJECT_BUSY", "项目仍有任务正在执行，请取消或等待完成后再删除。"
            )
        c.execute(
            "UPDATE jobs SET status='cancelled',ended=?,lease_until=NULL,worker_id=NULL WHERE project_id=? AND status IN ('queued','running','cancel_requested')",
            (stamp, ctx.project_id),
        )
        for kind, item in requests:
            if kind == "assistant_request" and item.get("status") in [
                "queued",
                "running",
            ]:
                item.update(status="cancelled", busy_until=0, updated=stamp)
                ctx.db.put(
                    "assistant_request", ctx.project_id, item, item["id"], connection=c
                )
        p = ctx.db.get("project", ctx.project_id, ctx.project_id)
        p.update(deleted=True, deleted_at=stamp, deleted_by=ctx.user_id)
        value = ctx.db.put("project", ctx.project_id, p, ctx.project_id, connection=c)
        c.commit()
    ctx.db.event(ctx, "project.delete", "finished", {"reversible": True})
    return {"id": value["id"], "deleted": True, "reversible": True}


def restore(db, user, pid):
    p = owned(db, user, pid)
    p.update(deleted=False, restored_at=time.time())
    value = db.put("project", pid, p, pid)
    db.event(Context(db, user, pid), "project.restore", "finished", {})
    return value
