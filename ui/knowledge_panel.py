"""Two simple views: documents and Wiki, both connected to Agent reading."""

import base64, uuid
import streamlit as st
from storage.database import digest
from ui.refresh import refresh


def ask_agent(client, pid, message, refs=None):
    body = dict(message=message, use_workspace=True, knowledge_refs=refs or [])
    pending = st.session_state.get("knowledge_question_nonce_" + pid)
    if not pending or pending["hash"] != digest(body):
        pending = dict(hash=digest(body), key=uuid.uuid4().hex)
        st.session_state["knowledge_question_nonce_" + pid] = pending
    item = client.post("/assistant/messages", body, idempotency_key=pending["key"])
    if item:
        st.session_state.pop("knowledge_question_nonce_" + pid, None)
        st.session_state["pending_request_" + pid] = item["id"]
        st.session_state["chat_pending_" + pid] = dict(
            id=item["id"], thread_id=item["thread_id"], message=message
        )
        st.session_state["pending_page"] = "工作台"
        st.rerun()


def render(client, pid, role):
    st.subheader("知识库")
    overview = client.get("/knowledge") or {}
    docs = overview.get("documents", [])
    editable = role in ["owner", "analyst"]
    documents, wiki = st.tabs(["资料", "Wiki"])
    with documents:
        if editable:
            with st.expander("添加资料", expanded=not bool(docs)):
                files = st.file_uploader(
                    "PDF、TXT 或 Markdown",
                    type=["pdf", "txt", "md"],
                    accept_multiple_files=True,
                    key="knowledge_files_" + pid,
                )
                translate = st.checkbox(
                    "同时生成中文译文",
                    value=False,
                    key="auto_translate_" + pid,
                    help="需要启用模型连接，会使用模型额度。",
                )
                if st.button("上传资料", type="primary", disabled=not files):
                    for file in files:
                        with st.spinner("正在保存 " + file.name):
                            client.post(
                                "/knowledge/documents",
                                dict(
                                    filename=file.name,
                                    translate_to_chinese=translate,
                                    content_base64=base64.b64encode(
                                        file.getvalue()
                                    ).decode(),
                                ),
                            )
                    refresh()
        if docs:
            by_id = {(d.get("entry_id") or d.get("document_id")): d for d in docs}
            labels = {
                "ready": "已入库",
                "legacy": "已入库",
                "failed": "需处理",
                "processing": "处理中",
                "interrupted": "处理中断",
            }
            selected = st.selectbox(
                "选择资料",
                list(by_id),
                format_func=lambda k, entries=by_id, states=labels: entries[k][
                    "filename"
                ]
                + " · "
                + states.get(entries[k]["status"], entries[k]["status"]),
                key="manage_document_" + pid,
            )
            doc = by_id[selected]
            did = doc.get("document_id")
            eid = doc.get("entry_id") or did
            if doc.get("error"):
                st.warning(doc["error"]["message"])
            tr = doc.get("translation") or {}
            if tr.get("error"):
                st.warning(tr["error"]["message"])
            a, b, c = st.columns(3)
            if a.button("交给 Agent 解读", disabled=not did):
                ask_agent(
                    client,
                    pid,
                    "请阅读知识库中的《"
                    + doc["filename"]
                    + "》，概括研究问题、方法和适用条件，并注明出处。",
                    [dict(kind="document", object_id=did)],
                )
            if b.button(
                "生成 / 继续译文",
                disabled=not editable
                or not did
                or tr.get("status") in ["queued", "running", "completed", "not_needed"],
            ):
                if client.post("/knowledge/documents/" + did + "/translation"):
                    refresh()
            if c.button(
                "删除记录", disabled=not editable or not eid, icon=":material/delete:"
            ):
                if client.request("DELETE", "/knowledge/entries/" + eid):
                    st.session_state["deleted_knowledge_" + pid] = eid
                    refresh()
            with st.expander("内容与操作"):
                if did and st.button("查看原文"):
                    value = client.post(
                        "/knowledge/read",
                        dict(
                            reference=dict(kind="document", object_id=did),
                            max_chars=10000,
                        ),
                    )
                    if value:
                        st.session_state["knowledge_preview_" + pid] = dict(
                            id=did, value=value
                        )
                preview = st.session_state.get("knowledge_preview_" + pid)
                if preview and preview["id"] == did:
                    for e in preview["value"]["evidence"]:
                        st.write(e["text"])
                        st.write(e["locator"])
                    if preview["value"].get("truncated"):
                        st.info("当前显示部分原文，Agent可按位置继续读取。")
                if (
                    editable
                    and doc.get("entry_id")
                    and st.button("重试 / 重建", disabled=doc["status"] == "processing")
                ):
                    if client.post("/knowledge/entries/" + eid + "/retry"):
                        refresh()
                if tr.get("download_available"):
                    if st.button("准备中英对照"):
                        raw = client.get(
                            "/knowledge/documents/" + did + "/translation/download",
                            binary=True,
                        )
                        if raw:
                            st.session_state["translation_bytes_" + did] = raw
                    if st.session_state.get("translation_bytes_" + did):
                        st.download_button(
                            "下载中英对照",
                            st.session_state["translation_bytes_" + did],
                            file_name="translation_zh.md",
                            on_click="ignore",
                        )
                if st.button("刷新状态"):
                    refresh()
        else:
            st.info("还没有资料。")
        deleted = st.session_state.get("deleted_knowledge_" + pid)
        if deleted and st.button("恢复刚删除的记录"):
            if client.post("/knowledge/entries/" + deleted + "/restore"):
                st.session_state.pop("deleted_knowledge_" + pid, None)
                refresh()
    with wiki:
        pages = client.get("/wiki") or []
        if editable:
            with st.expander("新建 Wiki"):
                with st.form("wiki_new_" + pid):
                    title = st.text_input("标题", max_chars=200)
                    text = st.text_area("内容", height=180, max_chars=10000)
                    if (
                        st.form_submit_button("保存 Wiki", disabled=not editable)
                        and title.strip()
                        and text.strip()
                    ):
                        if client.post(
                            "/knowledge/wiki-notes",
                            dict(
                                title=title.strip(), text=text, locator="项目手工笔记"
                            ),
                        ):
                            refresh()
        if pages:
            by_id = {w["id"]: w for w in reversed(pages)}
            labels = {"draft": "未审核", "published": "已发布", "stale": "来源已变化"}
            wid = st.selectbox(
                "选择 Wiki",
                list(by_id),
                format_func=lambda k, entries=by_id, states=labels: entries[k]["title"]
                + " · "
                + states.get(entries[k]["status"], entries[k]["status"]),
                key="wiki_choice_" + pid,
            )
            page = by_id[wid]
            st.markdown(page["body"])
            a, b, c = st.columns(3)
            if a.button("让 Agent 阅读 Wiki", disabled=page["status"] == "stale"):
                ask_agent(
                    client,
                    pid,
                    "请依据知识库 Wiki《"
                    + page["title"]
                    + "》解释主要内容与适用范围，注明资料是否已审核。",
                    [dict(kind="wiki", object_id=wid)],
                )
            if b.button(
                "审核并发布", disabled=role != "owner" or page["status"] != "draft"
            ):
                if client.post("/wiki/" + wid + "/publish"):
                    refresh()
            if c.button("删除 Wiki", disabled=not editable):
                if client.request("DELETE", "/wiki/" + wid):
                    st.session_state["deleted_wiki_" + pid] = wid
                    refresh()
            if editable:
                with st.expander("编辑 Wiki"):
                    baseline_key = "wiki_edit_baseline_" + wid
                    if baseline_key not in st.session_state:
                        st.session_state[baseline_key] = page["content_hash"]
                    with st.form("wiki_edit_" + wid):
                        title = st.text_input(
                            "Wiki 标题",
                            page["title"],
                            max_chars=200,
                            key="wiki_editor_title_" + wid,
                        )
                        text = st.text_area(
                            "Wiki 内容",
                            page["body"],
                            height=220,
                            max_chars=10000,
                            key="wiki_editor_body_" + wid,
                        )
                        if st.form_submit_button("保存修改"):
                            if client.request(
                                "PATCH",
                                "/wiki/" + wid,
                                dict(
                                    title=title,
                                    body=text,
                                    expected_hash=st.session_state[baseline_key],
                                ),
                            ):
                                st.session_state.pop(baseline_key, None)
                                refresh()

                    def reload_wiki():
                        st.session_state.pop(baseline_key, None)
                        st.session_state.pop("wiki_editor_title_" + wid, None)
                        st.session_state.pop("wiki_editor_body_" + wid, None)

                    if st.button(
                        "重新载入编辑内容",
                        key="wiki_reload_" + wid,
                        on_click=reload_wiki,
                    ):
                        refresh()
        else:
            st.info("还没有 Wiki。")
        deleted = st.session_state.get("deleted_wiki_" + pid)
        if deleted and st.button("恢复刚删除的 Wiki"):
            if client.post("/wiki/" + deleted + "/restore"):
                st.session_state.pop("deleted_wiki_" + pid, None)
                refresh()
    with st.form("knowledge_question_" + pid):
        question = st.text_input(
            "知识库提问", placeholder="例如：我上传的文献中，通信模型采用什么方法？"
        )
        if st.form_submit_button("向 Agent 提问", type="primary") and question.strip():
            ask_agent(client, pid, "请依据本项目知识库回答：" + question)
    if role == "owner":
        with st.expander("高级设置"):
            config = client.get("/embeddings") or {}
            enabled = st.checkbox("启用语义检索", config.get("enabled", False))
            model = st.text_input("向量模型", config.get("model", "text-embedding-v3"))
            consent = st.checkbox(
                "允许将资料发送到当前模型服务",
                config.get("consent_to_send_sources", False),
            )
            if st.button("保存检索设置"):
                if client.put(
                    "/embeddings",
                    dict(enabled=enabled, model=model, consent_to_send_sources=consent),
                ):
                    refresh()
            if st.button("更新检索索引"):
                if enabled:
                    client.post("/embeddings/rebuild")
                else:
                    client.post("/knowledge/index")
                refresh()
