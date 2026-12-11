"""Project model configuration. API keys stay in a private local file, never in public objects."""

import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
import ipaddress
from schemas.contracts import ModelConnectionInput
from services.security import DomainError
from storage.database import uid, digest


def secret_path(ctx):
    return ctx.db.root / "secrets" / ctx.project_id / "model.json"


def read_connection(ctx):
    ctx.require("read")
    path = secret_path(ctx)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def validate_url(url, mode):
    u = urlsplit(url)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username
        or u.password
        or u.query
        or u.fragment
    ):
        raise DomainError(
            "MODEL_URL_INVALID",
            "Base URL需为不含账号、查询参数的HTTP(S)接口地址。",
            422,
        )
    local = u.hostname.lower() in ("localhost", "127.0.0.1", "::1")
    try:
        address = ipaddress.ip_address(u.hostname)
        if address.is_link_local or address.is_multicast or address.is_unspecified:
            raise DomainError("MODEL_URL_INVALID", "不允许该服务地址。", 422)
        local = local or address.is_loopback
    except ValueError:
        pass
    if mode == "ollama" and not local:
        raise DomainError(
            "MODEL_URL_INVALID",
            "本机Ollama模式只接受本机回环地址；远程服务请选择兼容API。",
            422,
        )
    if not local and u.scheme != "https":
        raise DomainError("MODEL_URL_INVALID", "外部模型接口需使用HTTPS。", 422)
    return url.rstrip("/")


def save(ctx, data: ModelConnectionInput):
    ctx.require("project:manage")
    previous = read_connection(ctx) or {}
    base = validate_url(data.base_url.strip(), data.mode)
    if urlsplit(base).path.rstrip("/").endswith(("/chat/completions", "/responses")):
        raise DomainError(
            "MODEL_URL_IS_ENDPOINT",
            "Base URL请填写接口根地址，不要包含 /chat/completions 或 /responses；客户端会自动追加路径。",
            422,
        )
    model_name = data.model.strip()
    if not model_name:
        raise DomainError("MODEL_NAME_REQUIRED", "请填写控制台对应的模型 Code。", 422)
    supplied = data.api_key.get_secret_value() if data.api_key else ""
    key = supplied or (
        previous.get("api_key", "")
        if previous.get("base_url") == base and previous.get("mode") == data.mode
        else ""
    )
    if data.mode == "openai_compatible" and not key:
        raise DomainError("MODEL_KEY_REQUIRED", "兼容API模式需要填写密钥。", 422)
    if data.mode == "ollama":
        key = "ollama"
    value = {
        "mode": data.mode,
        "base_url": base,
        "model": model_name,
        "api_key": key,
        "timeout_seconds": data.timeout_seconds,
        "compatibility_profile": data.compatibility_profile,
        "max_output_tokens": data.max_output_tokens,
        "configuration_id": uid(),
        "input_price_cny_per_million": data.input_price_cny_per_million,
        "output_price_cny_per_million": data.output_price_cny_per_million,
    }
    path = secret_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    temp = path.with_name(uid() + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(temp, path)
    public = {k: v for k, v in value.items() if k != "api_key"}
    ctx.db.put(
        "model_config", ctx.project_id, public, digest(["model_config", ctx.project_id])
    )
    project = ctx.object("project", ctx.project_id)
    project["allow_external_llm"] = data.enable
    ctx.db.put("project", ctx.project_id, project, ctx.project_id)
    ctx.db.event(ctx, "llm.configuration", "changed", public)
    return status(ctx)


def status(ctx):
    project = ctx.object("project", ctx.project_id)
    value = read_connection(ctx)
    if value:
        public = {k: v for k, v in value.items() if k != "api_key"}
        public.update(
            configured=True, key_present=bool(value.get("api_key")), source="project"
        )
    else:
        mode = os.getenv("SFC_MODEL_MODE", "offline")
        ready = mode == "openai_compatible" and all(
            os.getenv(k)
            for k in ("SFC_LLM_MODEL", "SFC_LLM_BASE_URL", "SFC_LLM_API_KEY")
        )
        public = {
            "configured": bool(ready),
            "source": "environment",
            "mode": mode,
            "model": os.getenv("SFC_LLM_MODEL", ""),
            "base_url": os.getenv("SFC_LLM_BASE_URL", ""),
            "timeout_seconds": 12,
            "key_present": bool(os.getenv("SFC_LLM_API_KEY")),
        }
    public["enabled"] = bool(project.get("allow_external_llm"))
    public["last_test"] = ctx.db.get(
        "model_test", digest(["model_test", ctx.project_id]), ctx.project_id
    )
    public["last_test_current"] = bool(
        public["last_test"]
        and public["last_test"].get("configuration_hash")
        == digest(
            {
                k: v
                for k, v in public.items()
                if k
                in [
                    "mode",
                    "base_url",
                    "model",
                    "timeout_seconds",
                    "compatibility_profile",
                    "max_output_tokens",
                    "configuration_id",
                ]
            }
        )
    )
    return public


def test_connection(ctx):
    ctx.require("project:manage")
    config = status(ctx)
    if not config["enabled"]:
        raise DomainError("MODEL_DISABLED", "请先保存并启用当前项目模型。")
    from model.factory import ChatModelFactory
    from agent.react_agent import ModelAudit
    from langchain_core.messages import HumanMessage
    from model.diagnostics import final_text, model_failure

    timeout = config["timeout_seconds"]
    ctx.model_timeout = timeout
    ctx.deadline = time.monotonic() + min(180, 3 * timeout + 5)
    start = time.monotonic()
    model = None
    phase = "connection_configuration"
    checks = [
        {"phase": p, "status": "not_run"}
        for p in ["connection_text", "connection_tools", "connection_finalize"]
    ]
    try:
        model = ChatModelFactory().generator(ctx)
        if model is None:
            raise DomainError("MODEL_NOT_CONFIGURED", "尚未配置实际模型。")
        phase = "connection_text"
        text_prompt = "这是连接测试，请只回复：连接成功。"
        reply = model.invoke(
            [HumanMessage(content=text_prompt)],
            config={"callbacks": [ModelAudit(ctx, text_prompt, phase)]},
        )
        text = final_text(reply)[:500]
        checks[0]["status"] = "passed"
        result = {
            "ok": True,
            "message": "普通回复已通过。",
            "reply": text,
            "text_ok": True,
            "tool_calling_ok": False,
        }
        try:
            from langchain_core.tools import tool
            from langchain_core.messages import ToolMessage

            @tool
            def probe_echo(value: str) -> str:
                """Read-only connection probe. Echo exactly the supplied value."""
                return value

            phase = "connection_tools"
            bound = model.bind_tools([probe_echo], tool_choice="auto")
            probe_prompt = "请调用probe_echo，value必须为sfc-probe。收到工具返回后在最终回答中写出返回值。"
            messages = [HumanMessage(content=probe_prompt)]
            call = bound.invoke(
                messages, {"callbacks": [ModelAudit(ctx, probe_prompt, phase)]}
            )
            calls = call.tool_calls
            if (
                len(calls) != 1
                or calls[0]["name"] != "probe_echo"
                or calls[0]["args"] != {"value": "sfc-probe"}
            ):
                raise ValueError("tool_probe_contract_invalid")
            checks[1]["status"] = "passed"
            messages.extend(
                [
                    call,
                    ToolMessage(
                        content=probe_echo.invoke(calls[0]["args"]),
                        tool_call_id=calls[0]["id"],
                    ),
                ]
            )
            phase = "connection_finalize"
            final = bound.invoke(
                messages, {"callbacks": [ModelAudit(ctx, probe_prompt, phase)]}
            )
            if "sfc-probe" not in final_text(final):
                raise ValueError("tool_probe_final_invalid")
            checks[2]["status"] = "passed"
            result.update(
                tool_calling_ok=True, message="普通回复与工具调用闭环均通过。"
            )
        except Exception as exc:
            for check in checks:
                if check["phase"] == phase:
                    check["status"] = "failed"
            result.update(
                tool_error=model_failure(exc, phase),
                message="普通回复可用；工具调用未通过，仍可解读已有结果。",
            )
    except Exception as exc:
        for check in checks:
            if check["phase"] == phase:
                check["status"] = "failed"
        failure = model_failure(exc, phase)
        result = {
            "ok": False,
            "message": failure["message"],
            "failure": failure,
            "text_ok": False,
            "tool_calling_ok": False,
            "exception_type": type(exc).__name__,
        }
    finally:
        client = getattr(model, "http_client", None)
        if client is not None and hasattr(client, "close"):
            client.close()
    fields = [
        "mode",
        "base_url",
        "model",
        "timeout_seconds",
        "compatibility_profile",
        "max_output_tokens",
        "configuration_id",
    ]
    snapshot = {k: v for k, v in config.items() if k in fields}
    result.update(
        elapsed_seconds=time.monotonic() - start,
        tested_at=time.time(),
        trace_id=ctx.trace_id,
        configuration_hash=digest(snapshot),
        tested_configuration=dict(snapshot, source=config["source"]),
        checks=checks,
        test_version="connection-probe-v2",
    )
    ctx.db.put(
        "model_test", ctx.project_id, result, digest(["model_test", ctx.project_id])
    )
    return result
