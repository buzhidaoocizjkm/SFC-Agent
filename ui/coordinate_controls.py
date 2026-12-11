"""Communication-only coordinate selection, hidden from other model workflows."""

import streamlit as st
from ui.refresh import refresh
from ui.upload_panel import patch_workspace
from ui.parsing import parse_coordinates


def render(client, pid, ws, writable):
    if not ws.get("dataset_id"):
        return
    did = ws["dataset_id"]
    catalog = client.get("/datasets/" + did + "/coordinate-options")
    if not catalog:
        return
    current = catalog.get("current")
    if current:
        pass
    with st.expander("通信模型坐标", expanded=not bool(current)):
        presets = {p["id"]: p for p in catalog["presets"]}
        options = [None, *presets, "custom"]
        mode = st.selectbox(
            "坐标来源",
            options,
            format_func=lambda k: (
                "请选择与图谱对应的来源"
                if k is None
                else "上传自定义 XYZ" if k == "custom" else presets[k]["label"]
            ),
            key="coord_source_" + pid + did,
        )
        if presets:
            pass
        else:
            pass
        if mode in presets:
            if st.button("关联官方坐标", disabled=not writable):
                result = client.post(
                    "/datasets/" + did + "/coordinate-preset",
                    dict(preset_id=mode, expected_dataset_hash=catalog["dataset_hash"]),
                )
                if result:
                    st.session_state["workspace_notice_" + pid] = (
                        "官方坐标已关联并切换到新数据版本，可直接生成方案。"
                    )
                    refresh()
        elif mode == "custom":
            file = st.file_uploader(
                "XYZ 坐标表", type=["txt", "csv"], key="xyz_" + pid + did
            )
            a, b = st.columns(2)
            space = a.text_input("空间", placeholder="例如 MNI152 / RAS")
            source = b.text_input("来源", placeholder="图谱或质心计算方法")
            aligned = st.checkbox("确认 XYZ 与 ROI 顺序一致")
            pass
            if st.button(
                "保存 XYZ",
                disabled=not (writable and file and space and source and aligned),
            ):
                try:
                    payload = parse_coordinates(file.getvalue(), space, source, aligned)
                except ValueError as exc:
                    st.error(str(exc))
                    return
                result = client.post("/datasets/" + did + "/coordinates", payload)
                if result:
                    refresh()
