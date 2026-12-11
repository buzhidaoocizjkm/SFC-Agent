"""Replacement of the Demo's monitor_tool: authorization, budgets and durable events."""

import asyncio
import json
import time
from services.security import DomainError
from storage.database import ACTIVE_SPAN, digest
from schemas.contracts import JobOutput
from pydantic import ValidationError


class TransientReadError(Exception):
    pass


class ToolGateway:
    def __init__(self):
        self.registry = {}

    def register(self, name, schema, handler, scope="read", side_effect=False):
        self.registry[name] = (schema, handler, scope, side_effect)

    async def call(self, ctx, name, arguments, timeout=5):
        span = ctx.db.event(
            ctx, "tool." + name, "started", {"argument_fields": list(arguments)}
        )
        if name not in self.registry:
            ctx.db.event(ctx, "tool." + name, "failed", {"code": "UNKNOWN_TOOL"}, span)
            raise DomainError("UNKNOWN_TOOL", "工具不在白名单。", 422)
        schema, handler, scope, side_effect = self.registry[name]
        try:
            ctx.require(scope)
            ctx.consume()
            parsed = schema.model_validate(arguments)
        except Exception as exc:
            ctx.db.event(
                ctx,
                "tool." + name,
                "blocked",
                {
                    "exception": type(exc).__name__,
                    "code": getattr(exc, "code", "INVALID_ARGUMENTS"),
                },
                span,
            )
            raise
        started = time.monotonic()
        ctx.db.event(
            ctx,
            "tool." + name,
            "validated",
            {"arguments": parsed.model_dump(), "side_effect": side_effect},
            span,
        )
        attempts = 1 if side_effect else 3
        for attempt in range(1, attempts + 1):
            try:
                remaining = min(timeout, ctx.deadline - time.monotonic())
                if remaining <= 0:
                    raise DomainError("DEADLINE_EXCEEDED", "父请求deadline耗尽。", 504)

                async def scoped_handler():
                    token = ACTIVE_SPAN.set(span)
                    try:
                        return await handler(ctx, parsed)
                    finally:
                        ACTIVE_SPAN.reset(token)

                result = await asyncio.wait_for(scoped_handler(), remaining)
                if not isinstance(result, dict):
                    raise DomainError(
                        "UPSTREAM_CONTRACT_INVALID", "工具返回值必须是结构化对象。", 502
                    )
                try:
                    json.dumps(result, allow_nan=False)
                except (ValueError, TypeError):
                    raise DomainError(
                        "UPSTREAM_CONTRACT_INVALID",
                        "工具响应含非法数值或不可序列化内容。",
                        502,
                    )
                if name in ["inspect_dataset", "submit_run", "get_operation_status"]:
                    try:
                        JobOutput.model_validate(result)
                    except ValidationError:
                        raise DomainError(
                            "UPSTREAM_CONTRACT_INVALID", "任务响应不符合状态契约。", 502
                        )
                    if result["project_id"] != ctx.project_id:
                        raise DomainError(
                            "UPSTREAM_CONTRACT_INVALID",
                            "任务响应缺少身份/状态或项目范围错误。",
                            502,
                        )
                if name in ["retrieve_evidence", "read_knowledge"]:
                    if (
                        not isinstance(result.get("evidence"), list)
                        or len(result["evidence"]) > 10
                    ):
                        raise DomainError(
                            "UPSTREAM_CONTRACT_INVALID", "检索响应契约错误。", 502
                        )
                    for e in result["evidence"]:
                        if not all(
                            k in e
                            for k in [
                                "source_id",
                                "source_hash",
                                "locator",
                                "text",
                                "kind",
                            ]
                        ):
                            raise DomainError(
                                "UPSTREAM_CONTRACT_INVALID", "证据缺少来源字段。", 502
                            )
                        source = ctx.db.get("source", e["source_id"], ctx.project_id)
                        wiki = ctx.db.get("wiki", e["source_id"], ctx.project_id)
                        if (
                            source
                            and not source.get("deleted")
                            and source["hash"] == e["source_hash"]
                            and e["text"] in source["text"]
                        ):
                            continue
                        if (
                            wiki
                            and not wiki.get("deleted")
                            and wiki["status"] in ["draft", "published"]
                            and e["kind"]
                            == (
                                "reviewed_wiki"
                                if wiki["status"] == "published"
                                else "draft_wiki"
                            )
                            and digest(wiki["body"]) == e["source_hash"]
                            and e["text"] in wiki["body"]
                            and all(
                                ctx.db.get("source", s, ctx.project_id)
                                and not ctx.db.get("source", s, ctx.project_id).get(
                                    "deleted"
                                )
                                and ctx.db.get("source", s, ctx.project_id)["hash"] == h
                                for s, h in wiki["evidence"].items()
                            )
                        ):
                            continue
                        raise DomainError(
                            "STALE_OR_UNAUTHORIZED_EVIDENCE",
                            "返回的证据已经过期或越出当前项目。",
                            409,
                        )
                    if hasattr(ctx, "knowledge_context"):
                        known = ctx.knowledge_context.setdefault("evidence", [])
                        seen = {(e["source_id"], e["locator"]) for e in known}
                        known.extend(
                            e
                            for e in result["evidence"]
                            if (e["source_id"], e["locator"]) not in seen
                        )
                ctx.db.event(
                    ctx,
                    "tool." + name,
                    "finished",
                    {
                        "attempt": attempt,
                        "duration_ms": (time.monotonic() - started) * 1000,
                        "result": result,
                    },
                    span,
                )
                return result
            except (asyncio.TimeoutError, TransientReadError) as exc:
                ctx.db.event(
                    ctx,
                    "tool." + name,
                    "attempt_failed",
                    {"attempt": attempt, "exception": type(exc).__name__},
                    span,
                )
                if side_effect:
                    ctx.db.event(
                        ctx, "tool." + name, "failed", {"code": "OUTCOME_UNKNOWN"}, span
                    )
                    raise DomainError(
                        "OUTCOME_UNKNOWN",
                        "副作用调用超时：先查询任务状态，禁止盲目重发。",
                        504,
                    )
                if (
                    attempt == attempts
                    or ctx.deadline - time.monotonic() < 0.05 * 2**attempt
                ):
                    ctx.db.event(
                        ctx,
                        "tool." + name,
                        "failed",
                        {"code": "UPSTREAM_UNAVAILABLE"},
                        span,
                    )
                    raise DomainError(
                        "UPSTREAM_UNAVAILABLE", "读取工具在有限重试/超时内未完成。", 503
                    )
                await asyncio.sleep(0.05 * 2 ** (attempt - 1))
            except Exception as exc:
                ctx.db.event(
                    ctx,
                    "tool." + name,
                    "failed",
                    {
                        "exception": type(exc).__name__,
                        "code": getattr(exc, "code", "INTERNAL_ERROR"),
                    },
                    span,
                )
                raise
