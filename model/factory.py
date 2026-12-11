"""Real ChatOpenAI adapter for configured local Ollama or compatible services."""

import os


def create_http_client(timeout):
    import httpx

    return httpx.Client(trust_env=False, timeout=timeout)


class ChatModelFactory:
    def generator(self, ctx=None):
        connection = None
        if ctx is not None:
            from services.model_settings import read_connection

            connection = read_connection(ctx)
        if connection:
            mode = connection["mode"]
            key = connection["api_key"]
            model = connection["model"]
            base = connection["base_url"]
            timeout = connection["timeout_seconds"]
        else:
            mode = os.getenv("SFC_MODEL_MODE", "offline")
            if mode == "offline":
                return None
            if mode != "openai_compatible":
                raise ValueError("SFC_MODEL_MODE must be offline or openai_compatible")
            required = ["SFC_LLM_API_KEY", "SFC_LLM_MODEL", "SFC_LLM_BASE_URL"]
            if any(not os.getenv(k) for k in required):
                raise ValueError(
                    "External LLM mode requires explicit key, model and base URL"
                )
            key = os.environ["SFC_LLM_API_KEY"]
            model = os.environ["SFC_LLM_MODEL"]
            base = os.environ["SFC_LLM_BASE_URL"]
            timeout = 12
        profile = (connection or {}).get("compatibility_profile", "standard")
        extra = (
            {"extra_body": {"enable_thinking": False}}
            if profile == "dashscope_non_thinking"
            else {}
        )
        if profile == "dashscope_thinking_stream":
            extra = {
                "extra_body": {"enable_thinking": True},
                "streaming": True,
                "stream_usage": False,
            }
        from langchain_openai import ChatOpenAI

        # Explicit service configuration; do not route API credentials through ambient proxies.
        return ChatOpenAI(
            api_key=key,
            model=model,
            base_url=base,
            timeout=timeout,
            max_retries=0,
            max_tokens=(connection or {}).get("max_output_tokens", 2048),
            temperature=0,
            http_client=create_http_client(timeout),
            **extra,
        )
