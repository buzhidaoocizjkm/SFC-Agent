"""Authorized technical exports stored separately from the human-facing UI."""

import hashlib
import json
from pathlib import Path
import zipfile
from services.security import DomainError
from services.analysis import get_run, file_hash
from services.presentation import narrate_context, task_context
from storage.database import uid


def create(ctx, kind, object_id):
    ctx.require("read")
    events = []
    files = {}
    if kind == "run":
        job = get_run(ctx, object_id)
        data = {"run": job, "context": task_context(ctx, object_id)}
        if job.get("plan_id"):
            data["plan"] = ctx.object("plan", job["plan_id"])
        if job.get("result_ref") and job["kind"] == "analysis":
            result = ctx.object("result", job["result_ref"])
            data["result"] = result
            for name, meta in result["files"].items():
                p = (ctx.db.root / meta["path"]).resolve()
                if (
                    not p.is_relative_to(ctx.db.root / "artifacts" / ctx.project_id)
                    or file_hash(p) != meta["sha256"]
                ):
                    raise DomainError("ARTIFACT_CHANGED", "导出产物校验失败。")
                files[name] = p
        events = ctx.db.events(ctx.project_id, job["trace_id"])
        if ctx.db.role(ctx.project_id, ctx.user_id) != "owner":
            events = [e for e in events if e["actor_id"] == ctx.user_id]
        human = narrate_context(data["context"])
    elif kind in ("plan", "inspection"):
        data = ctx.object(kind, object_id)
        human = "分析方案记录" if kind == "plan" else "矩阵检查记录"
        if kind == "inspection":
            with ctx.db.connect() as c:
                job = c.execute(
                    "SELECT trace_id FROM jobs WHERE project_id=? AND result_ref=?",
                    (ctx.project_id, object_id),
                ).fetchone()
            if job:
                events = ctx.db.events(ctx.project_id, job["trace_id"])
                if ctx.db.role(ctx.project_id, ctx.user_id) != "owner":
                    events = [e for e in events if e["actor_id"] == ctx.user_id]
            human += f"\n\n配对记录：{len(data['records'])}；通过：{sum(r['passed'] for r in data['records'])}。\n\n详细问题、坐标和建议在technical.json，执行阶段在events.jsonl。"
    else:
        events = ctx.db.events(ctx.project_id, object_id)
        if not events:
            raise DomainError("NOT_FOUND", "找不到当前项目中的执行记录。", 404)
        if ctx.db.role(ctx.project_id, ctx.user_id) != "owner" and any(
            e["actor_id"] != ctx.user_id for e in events
        ):
            raise DomainError("FORBIDDEN", "无权导出其他主体的Trace。", 403)
        data = {"trace_id": object_id}
        human = "执行追踪记录（只读导出，不重放工具）"
    export_id = uid()
    folder = ctx.db.root / "reports" / ctx.project_id / export_id
    folder.mkdir(parents=True)
    (folder / "summary.md").write_text(human, encoding="utf-8")
    (folder / "technical.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    if events:
        (folder / "events.jsonl").write_text(
            "".join(
                json.dumps(e, ensure_ascii=False, allow_nan=False) + "\n"
                for e in events
            ),
            encoding="utf-8",
        )
    archive = folder / "records.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in folder.iterdir():
            if p != archive:
                z.write(p, p.name)
        for name, p in files.items():
            z.write(p, "results/" + name)
    value = {
        "kind": kind,
        "object_id": object_id,
        "actor_id": ctx.user_id,
        "contains_other_actors": any(e["actor_id"] != ctx.user_id for e in events),
        "path": str(archive.relative_to(ctx.db.root)),
        "directory": str(folder.relative_to(ctx.db.root)),
        "sha256": file_hash(archive),
    }
    return ctx.db.put("export", ctx.project_id, value, export_id)


def download(ctx, export_id):
    value = ctx.object("export", export_id)
    if (
        value.get("contains_other_actors")
        and ctx.db.role(ctx.project_id, ctx.user_id) != "owner"
    ):
        raise DomainError(
            "FORBIDDEN", "当前权限不允许下载包含其他主体日志的记录。", 403
        )
    if (
        value["kind"] == "trace"
        and value["actor_id"] != ctx.user_id
        and ctx.db.role(ctx.project_id, ctx.user_id) != "owner"
    ):
        raise DomainError("FORBIDDEN", "无权下载该Trace记录。", 403)
    p = (ctx.db.root / value["path"]).resolve()
    if (
        not p.is_relative_to(ctx.db.root / "reports" / ctx.project_id)
        or file_hash(p) != value["sha256"]
    ):
        raise DomainError("ARTIFACT_CHANGED", "报告路径或内容校验失败。")
    return p
