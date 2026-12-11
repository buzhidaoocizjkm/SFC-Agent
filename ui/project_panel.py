"""Small owner controls; deletion moves a project to a recoverable trash."""

import streamlit as st


def create(root):
    with st.sidebar.expander("新建项目"):
        with st.form("new_project"):
            name = st.text_input("项目名称", "SFC研究")
            if st.form_submit_button("创建项目"):
                value = root.post("/projects", {"name": name.strip()})
                if value:
                    st.session_state["pending_project"] = value["id"]
                    st.rerun()


def manage(root, project, role):
    with st.sidebar.expander("项目管理"):
        if project and role == "owner":
            with st.form("rename_project_" + project["id"]):
                name = st.text_input("修改项目名称", project["name"])
                if st.form_submit_button("保存项目名称"):
                    if root.request(
                        "PATCH",
                        "/projects/" + project["id"],
                        dict(name=name.strip(), expected_name=project["name"]),
                    ):
                        st.rerun()
            if st.button("删除当前项目", icon=":material/delete:"):
                if root.request("DELETE", "/projects/" + project["id"]):
                    st.session_state["pending_project"] = ""
                    st.session_state["reset_project_ui"] = project["id"]
                    st.rerun()
        deleted = root.get("/projects/trash", cache_seconds=2) or []
        if deleted:
            values = {p["id"]: p for p in deleted}
            pid = st.selectbox(
                "项目回收站",
                list(values),
                format_func=lambda p: values[p]["name"],
                key="project_trash_selection",
            )
            if st.button("恢复项目", icon=":material/restore_from_trash:"):
                if root.post("/projects/" + pid + "/restore"):
                    st.session_state["pending_project"] = pid
                    st.rerun()


def reset_project_state(pid):
    for key in list(st.session_state):
        if pid in str(key) and key not in ["project_selection", "pending_project"]:
            st.session_state.pop(key, None)
