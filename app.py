"""Native page replacement with independently refreshed controls inside each view."""

import os
import streamlit as st
from ui.client import ApiClient
from ui.components import model_label
from ui import workbench, settings_page
from ui.theme import apply, header
from ui.project_panel import create, manage, reset_project_state

st.set_page_config(page_title="SFC 科研 Agent", layout="wide")
apply()
header()
st.sidebar.markdown("### SFC 科研工作空间")
with st.sidebar.expander(
    "本机连接", expanded=not bool(st.session_state.get("access_token"))
):
    base = st.text_input("API地址", os.getenv("SFC_API_URL", "http://127.0.0.1:8000"))
    token = st.text_input("Bearer Token", type="password", key="access_token")
if not token:
    st.info("请在侧栏填写本机账号Token。")
    st.stop()
root = ApiClient(base, token)
reset = st.session_state.pop("reset_project_ui", None)
if reset:
    reset_project_state(reset)
projects = root.get("/projects", cache_seconds=10) or []
create(root)
ids = [p["id"] for p in projects]
values = {p["id"]: p for p in projects}
pending = st.session_state.pop("pending_project", None)
if pending is not None or st.session_state.get("project_selection") not in ids:
    st.session_state["project_selection"] = (
        pending if pending in ids else (ids[0] if ids else None)
    )
project = None
role = None
client = None
if ids:
    pid = st.sidebar.selectbox(
        "项目", ids, format_func=lambda p: values[p]["name"], key="project_selection"
    )
    project = values[pid]
    client = ApiClient(base, token, pid)
    role = (client.get("/access") or {}).get("role", "viewer")
manage(root, project, role)
if not project:
    st.info("新建项目，或从项目回收站恢复。")
    st.stop()
last = st.session_state.get("visible_project")
if last != pid:
    for key in list(st.session_state):
        if str(key).startswith(("upload_", "coord_source_", "xyz_")):
            st.session_state.pop(key, None)
    st.session_state["visible_project"] = pid
model = client.get("/model/status") or {}
st.sidebar.write(model_label(model))
with st.sidebar.expander("版本"):
    st.write("v1.1.0")
pending = st.session_state.pop("pending_page", None)
if pending:
    st.session_state["navigation"] = "设置" if pending == "设置" else "工作台"
if st.session_state.get("navigation") not in [None, "工作台", "设置"]:
    st.session_state["navigation"] = "工作台"
page = st.radio(
    "页面",
    ["工作台", "设置"],
    horizontal=True,
    key="navigation",
    label_visibility="collapsed",
)
# A full navigation event clears the old view and unregisters its polling
# fragments. Widgets within a view still update only their own fragments.
with st.container(key="view_workbench" if page == "工作台" else "view_settings"):
    if page == "工作台":
        workbench.render(client, pid, role in ["owner", "analyst"])
    else:
        settings_page.render(client, pid, role, model)
