"""Provider failures without credentials, endpoint response bodies or hidden reasoning."""

import re


class EmptyModelAnswer(ValueError):
    pass


class IncompleteModelAnswer(ValueError):
    pass


def provider_details(exc):
    """Use the provider reason for classification; never publish its raw body."""
    body = getattr(exc, "body", None)
    data = body if isinstance(body, dict) else {}
    error = data.get("error", data)
    error = error if isinstance(error, dict) else data
    raw = str(error.get("message") or str(exc)).lower()
    allowed_codes = {
        "InvalidParameter",
        "InvalidParameterValue",
        "invalid_parameter_error",
        "invalid_request_error",
        "InvalidApiKey",
        "invalid_api_key",
        "ModelNotFound",
        "model_not_found",
        "NotFound",
        "WorkSpaceNotFound",
        "AccessDenied",
        "access_denied",
        "AllocationQuota.FreeTierOnly",
        "Arrearage",
        "insufficient_quota",
        "Throttling.RateQuota",
        "Throttling.AllocationQuota",
        "context_length_exceeded",
        "model_not_supported",
        "unsupported_parameter",
        "unsupported_value",
    }
    code = error.get("code") or error.get("type")
    code = code if isinstance(code, str) and code in allowed_codes else None
    param = error.get("param")
    allowed_params = {
        "model",
        "tools",
        "tool_choice",
        "parallel_tool_calls",
        "enable_thinking",
        "thinking_budget",
        "max_tokens",
        "max_completion_tokens",
        "temperature",
        "stream",
        "stream_options",
        "response_format",
    }
    param = param if isinstance(param, str) and param in allowed_params else None
    return raw, code, param


def model_failure(exc, phase):
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    reason, provider_code, parameter = provider_details(exc)
    if status == 401 or name == "AuthenticationError":
        code, message = "MODEL_AUTH_FAILED", "模型密钥无效或区域不匹配，请核对配置。"
    elif provider_code == "AllocationQuota.FreeTierOnly":
        code, message = (
            "MODEL_FREE_QUOTA_EXHAUSTED",
            "该模型的免费额度已耗尽或不可用，免费用完即停已拦截调用。请在百炼核对该模型的余量和有效期，或选择有额度的模型。",
        )
    elif provider_code == "Arrearage":
        code, message = (
            "MODEL_ACCOUNT_UNAVAILABLE",
            "服务返回账户欠费或账户状态限制，请在百炼控制台核对；这不是工具参数问题。",
        )
    elif status == 403:
        code, message = (
            "MODEL_FORBIDDEN",
            "服务拒绝访问，请核对模型权限、服务开通状态、地域及账户额度；仅凭403不能确认具体原因。",
        )
    elif provider_code == "WorkSpaceNotFound":
        code, message = (
            "MODEL_WORKSPACE_NOT_FOUND",
            "服务未找到 Base URL 中的业务空间，请核对 Workspace ID、地域和成员权限。",
        )
    elif status == 404:
        code, message = (
            "MODEL_NOT_FOUND",
            "该端点返回404：请核对接口路径、地域、模型或部署名称及访问权限；这不单独证明模型名称错误。",
        )
    elif status == 429:
        code, message = (
            "MODEL_RATE_LIMIT",
            "模型服务限流或额度不足，稍后重试并检查账户额度。",
        )
    elif status == 400:
        if "enable_thinking" in reason and (
            "non-stream" in reason or "only support stream" in reason
        ):
            code, message = (
                "MODEL_THINKING_STREAM_REQUIRED",
                "服务要求思考模式使用流式调用。混合模型可选“关闭思考”；需要保留思考或纯思考模型可选“思考＋流式”。",
            )
        elif "enable_thinking" in reason and ("false" in reason or "only" in reason):
            code, message = (
                "MODEL_THINKING_MODE_REJECTED",
                "服务拒绝当前思考设置。请核对模型版本；纯思考版本不能关闭思考，可选“思考＋流式”。",
            )
        elif (
            provider_code == "context_length_exceeded"
            or "context length" in reason
            or "input token" in reason
        ):
            code, message = (
                "MODEL_CONTEXT_LIMIT",
                "输入超过服务允许的上下文长度，请缩短对话或拆分文档。",
            )
        elif any(
            p in reason
            for p in [
                "max_tokens",
                "max_completion_tokens",
                "max_new_tokens",
                "output token",
            ]
        ):
            code, message = (
                "MODEL_OUTPUT_LIMIT",
                "服务拒绝输出长度参数，请按该模型允许的范围调整最大输出Token。",
            )
        elif "tool_choice" in reason:
            code, message = (
                "MODEL_TOOL_CHOICE_REJECTED",
                "服务拒绝工具选择参数，请检查端点的 Function Calling 兼容性及思考模式。当前测试使用 auto。",
            )
        elif parameter == "tools" or "function calling" in reason:
            code, message = (
                "MODEL_TOOL_UNSUPPORTED",
                "该服务拒绝工具定义或不支持当前 Function Calling 协议；普通文本能力需单独检查。",
            )
        else:
            code, message = (
                "MODEL_REQUEST_REJECTED",
                "服务返回400，请根据下方测试阶段、服务错误码和参数名核对配置；当前信息不足以断定是工具、思考或长度问题。",
            )
    elif "Timeout" in name or name == "TimeoutError":
        code, message = (
            "MODEL_TIMEOUT",
            "模型响应超时，可调整超时或选择响应更快的模型。",
        )
    elif "Connection" in name or "Connect" in name:
        code, message = (
            "MODEL_CONNECTION_FAILED",
            "无法连接模型服务，请核对地址、网络与服务状态。",
        )
    elif isinstance(exc, EmptyModelAnswer):
        code, message = (
            "MODEL_EMPTY_ANSWER",
            "模型未返回最终文本，可能达到输出上限或只返回了思考内容。",
        )
    elif isinstance(exc, IncompleteModelAnswer):
        code, message = (
            "MODEL_INCOMPLETE_ANSWER",
            "模型没有给出基于结果的最终解读，已使用本地描述性分析。",
        )
    elif reason == "tool_probe_contract_invalid":
        code, message = (
            "MODEL_TOOL_NOT_RETURNED",
            "服务接受了请求，但没有返回符合约定的工具调用；这不等于地址或密钥错误。",
        )
    elif reason == "tool_probe_final_invalid":
        code, message = (
            "MODEL_TOOL_FINAL_INVALID",
            "工具调用已返回，但模型没有完成工具结果回读。",
        )
    else:
        code = getattr(exc, "code", "MODEL_CALL_FAILED")
        message = "模型调用未完成，详情见本轮执行记录。"
    request_id = getattr(exc, "request_id", None)
    if request_id and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", str(request_id)):
        request_id = None
    return {
        "code": code,
        "message": message,
        "phase": phase,
        "exception": name,
        "http_status": status if isinstance(status, int) else None,
        "provider_request_id": request_id,
        "provider_error_code": provider_code,
        "parameter": parameter,
    }


def final_text(message):
    content = message.content
    if isinstance(content, str):
        value = content
    elif isinstance(content, list):
        value = "\n".join(
            b.get("text", "")
            for b in content
            if isinstance(b, dict) and b.get("type") in ["text", "output_text"]
        )
    else:
        value = ""
    # Never display provider reasoning fields or reasoning blocks as an answer.
    value = re.sub(r"<think>.*?</think>", "", value, flags=re.S).strip()
    if not value or value.startswith("<think>"):
        raise EmptyModelAnswer("no_final_text")
    return value
