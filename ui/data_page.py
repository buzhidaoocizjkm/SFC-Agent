"""Subject TXT + SC/FC folders. One import path, no duplicate parameter form."""

from collections import Counter
import pandas as pd
import streamlit as st
from storage.database import digest
from ui.parsing import (
    parse_subjects,
    parse_atlas,
    match_folders,
    matrix_values,
    parse_coordinates,
)
from ui.components import inspection_view, technical_export


def render(client, pid, writable):
    datasets = client.get("/datasets") or []
    with st.expander("上传新数据", expanded=not datasets):
        a, b = st.columns(2)
        subject_file = a.file_uploader("被试清单TXT", type=["txt"], key="subjects")
        atlas_file = b.file_uploader("ROI网络清单", type=["txt", "csv"], key="atlas")
        directory = st.checkbox("选择整个文件夹", True)
        a, b = st.columns(2)
        sc_files = a.file_uploader(
            "SC文件夹",
            type=["txt", "csv", "npy"],
            accept_multiple_files="directory" if directory else True,
            key="sc",
        )
        fc_files = b.file_uploader(
            "FC文件夹",
            type=["txt", "csv", "npy"],
            accept_multiple_files="directory" if directory else True,
            key="fc",
        )
        a, b = st.columns(2)
        name = a.text_input("数据集名称", "我的SC-FC数据")
        representation = b.selectbox(
            "FC表示",
            [None, "fisher_z", "pearson_r"],
            format_func=lambda x: {
                None: "请选择",
                "fisher_z": "Fisher z",
                "pearson_r": "Pearson r",
            }[x],
        )
        aligned = st.checkbox("SC、FC脑区顺序与ROI清单一致")
        st.caption(
            "清单每行一个原始被试编号；SC、FC各放同名矩阵。支持Schaefer七网络标签表。"
        )
        prepared = None
        if subject_file and atlas_file and sc_files and fc_files:
            try:
                subjects = parse_subjects(subject_file.getvalue())
                atlas = parse_atlas(atlas_file.getvalue())
                pairs, missing, extras = match_folders(subjects, sc_files, fc_files)
                st.write(f"配对{len(pairs)}/{len(subjects)}名被试 · {len(atlas)}个脑区")
                if missing:
                    st.dataframe(
                        pd.DataFrame(missing), hide_index=True, width="stretch"
                    )
                if any(extras.values()):
                    st.warning("存在清单外文件，本次不导入。")
                with st.expander("核对文件与网络"):
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {"被试": s, "SC": a.name, "FC": b.name}
                                for s, a, b in pairs
                            ]
                        ),
                        hide_index=True,
                    )
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {"网络": n, "节点数": c}
                                for n, c in Counter(
                                    r["network_id"] for r in atlas
                                ).items()
                            ]
                        ),
                        hide_index=True,
                    )
                if not missing:
                    prepared = subjects, atlas, pairs
            except (ValueError, KeyError, TypeError) as exc:
                st.error(str(exc))
        if st.button(
            "上传并检查",
            type="primary",
            disabled=not (writable and prepared and representation and aligned),
        ):
            subjects, atlas, pairs = prepared
            metadata = {
                "name": name,
                "fc_representation": representation,
                "atlas": atlas,
                "subject_ids": subjects,
                "sc_structure": "undirected",
                "sc_preprocessing": "mean_symmetrize",
                "roi_order_confirmed": True,
            }
            key = "import_" + pid
            prior = st.session_state.get(key)
            if not prior or prior["hash"] != digest(metadata):
                value = client.post("/imports", metadata)
                if value:
                    st.session_state[key] = {
                        "id": value["id"],
                        "hash": digest(metadata),
                    }
            current = st.session_state.get(key)
            if current and current["hash"] == digest(metadata):
                bar = st.progress(0)
                ok = True
                order = [n["roi_id"] for n in atlas]
                for i, (sid, sc, fc) in enumerate(pairs):
                    try:
                        payload = {
                            "subject_id": sid,
                            "sc_filename": str(sc.name)
                            .replace("\\", "/")
                            .rsplit("/", 1)[-1],
                            "fc_filename": str(fc.name)
                            .replace("\\", "/")
                            .rsplit("/", 1)[-1],
                            "sc": matrix_values(sc),
                            "fc": matrix_values(fc),
                            "sc_roi_ids": order,
                            "fc_roi_ids": order,
                        }
                    except (ValueError, TypeError) as exc:
                        st.error(sid + "：" + str(exc))
                        ok = False
                        break
                    if (
                        client.post("/imports/" + current["id"] + "/pair", payload)
                        is None
                    ):
                        ok = False
                        break
                    bar.progress((i + 1) / len(pairs), text=f"{i+1}/{len(pairs)}")
                if ok:
                    value = client.post("/imports/" + current["id"] + "/finalize")
                    if value:
                        st.session_state["last_dataset_" + pid] = value["id"]
                        st.session_state.pop(key, None)
                        client.post("/datasets/" + value["id"] + "/inspect")
                        st.rerun()
    if not datasets:
        return
    byid = {d["id"]: d for d in datasets}
    last = st.session_state.get("last_dataset_" + pid)
    did = st.selectbox(
        "数据集",
        list(byid),
        index=list(byid).index(last) if last in byid else len(byid) - 1,
        format_func=lambda x: byid[x]["name"],
    )
    with st.expander("补充真实XYZ坐标（通信模型）"):
        st.caption(
            "CSV或空白分隔TXT，表头roi_id,x,y,z；单位毫米，行顺序与ROI清单一致。上传会建立新数据版本。"
        )
        xyz = st.file_uploader("XYZ坐标表", type=["csv", "txt"], key="xyz_existing")
        space = st.text_input("坐标空间", placeholder="例如 MNI152")
        provenance = st.text_input(
            "来源与计算方法", placeholder="例如图谱质心、版本及来源"
        )
        confirmed = st.checkbox("确认是真实脑区XYZ坐标，顺序已核对")
        if st.button(
            "保存坐标版本",
            disabled=not (xyz and space and provenance and confirmed and writable),
        ):
            try:
                payload = parse_coordinates(
                    xyz.getvalue(), space, provenance, confirmed
                )
                new = client.post("/datasets/" + did + "/coordinates", payload)
                if new:
                    st.session_state["last_dataset_" + pid] = new["id"]
                    client.post("/datasets/" + new["id"] + "/inspect")
                    st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    a, b = st.columns(2)
    if a.button("刷新检查"):
        client.post("/datasets/" + did + "/inspect") if writable else None
    if b.button("去对话生成方案"):
        st.session_state["last_dataset_" + pid] = did
        st.session_state["pending_page"] = "对话"
        st.rerun()
    report = client.get("/datasets/" + did + "/inspection", quiet=True)
    if report:
        inspection_view(report)
        if "records" in report:
            with st.expander("技术记录"):
                technical_export(client, "inspection", report["id"], "data_" + did)
    else:
        st.info("尚未检查。")
