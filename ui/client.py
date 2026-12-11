"""Small Streamlit API client. One page at a time; no cross-user response cache."""

import copy
import hashlib
import time
import httpx
import streamlit as st


class ApiClient:
    def __init__(self, base, token, project_id=None):
        self.base, self.token, self.project_id = base.rstrip("/"), token, project_id

    def request(
        self,
        method,
        path,
        data=None,
        quiet=False,
        binary=False,
        idempotency_key=None,
        cache_seconds=0,
        cache_token=None,
    ):
        prefix = "/projects/" + self.project_id if self.project_id else ""
        identity = hashlib.sha256((self.base + "\0" + self.token).encode()).hexdigest()
        state = st.session_state.get("_sfc_http_context")
        if not state or state["identity"] != identity:
            if state:
                state["client"].close()
                for key in list(st.session_state):
                    if key.startswith(
                        (
                            "chat_pending_",
                            "chat_visible_",
                            "chat_count_",
                            "chat_selected_report_",
                            "setup_spec_",
                            "assistant_pending_nonce_",
                            "pending_request_",
                            "chat_export_bytes_",
                            "statistics_zip_",
                            "result_zip_",
                        )
                    ):
                        st.session_state.pop(key, None)
            state = {
                "identity": identity,
                "client": httpx.Client(trust_env=False),
                "cache": {},
            }
            st.session_state["_sfc_http_context"] = state
        url = self.base + prefix + path
        ttl = max(0, min(120, cache_seconds)) if method == "GET" else 0
        cache_key = (url, binary, str(cache_token))
        cached = state["cache"].get(cache_key)
        if ttl and cached and time.monotonic() - cached[0] < ttl:
            return copy.deepcopy(cached[1])
        if method != "GET":
            state["cache"].clear()
        try:
            r = state["client"].request(
                method,
                url,
                headers={
                    "Authorization": "Bearer " + self.token,
                    **({"Idempotency-Key": idempotency_key} if idempotency_key else {}),
                },
                json=data,
                timeout=(
                    185
                    if path.endswith(
                        (
                            "/chat",
                            "/model/test",
                            "/resume",
                            "/confirm",
                            "/rebuild",
                            "/knowledge/documents",
                        )
                    )
                    else 60
                ),
            )
            if r.status_code >= 400:
                if not quiet:
                    try:
                        error = r.json()
                    except ValueError:
                        error = {}
                    st.error(error.get("message", "请求失败，请检查输入或服务状态。"))
                    st.write(error.get("code", str(r.status_code)))
                return None
            value = r.content if binary else r.json()
            if ttl and len(r.content) <= 3 * 1024 * 1024:
                state["cache"][cache_key] = (time.monotonic(), copy.deepcopy(value))
                while len(state["cache"]) > 64:
                    state["cache"].pop(next(iter(state["cache"])))
            return value
        except httpx.TimeoutException:
            if not quiet:
                st.error("请求超时，请先刷新原任务核对状态。")
            return None
        except httpx.HTTPError:
            if not quiet:
                st.error("无法连接API，请检查地址和服务状态。")
            return None

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, data=None, **kwargs):
        return self.request("POST", path, data, **kwargs)

    def put(self, path, data, **kwargs):
        return self.request("PUT", path, data, **kwargs)
