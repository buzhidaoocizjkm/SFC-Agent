"""One upload entry: original subject names, paired folders and optional evidence."""

import hashlib
import pandas as pd
import streamlit as st
from ui.refresh import refresh
from storage.database import digest
from ui.parsing import (
    parse_subjects,
    parse_atlas,
    match_folders,
    matrix_values,
    decode_text,
    discover_subjects,
)


def patch_workspace(client, ws, patch):
    return client.request(
        "PATCH", "/workspace", dict(expected_revision=ws["revision"], **patch)
    )


def render(client, pid, ws, writable):
    current = ws.get("dataset_summary")
    with st.expander("上传 / 更换数据", expanded=not bool(current)):
        a, b = st.columns(2)
        subjects_file = a.file_uploader(
            "被试清单 TXT（可选）", type=["txt"], key="upload_subjects"
        )
        atlas_file = b.file_uploader(
            "ROI / 网络清单", type=["txt", "csv"], key="upload_atlas"
        )
        folder = st.checkbox("按文件夹选择 SC / FC", True, key="upload_folders")
        a, b = st.columns(2)
        sc_files = a.file_uploader(
            "SC 文件夹",
            type=["txt", "csv", "npy"],
            accept_multiple_files="directory" if folder else True,
            key="upload_sc",
        )
        fc_files = b.file_uploader(
            "FC 文件夹",
            type=["txt", "csv", "npy"],
            accept_multiple_files="directory" if folder else True,
            key="upload_fc",
        )
        a, b = st.columns(2)
        name = a.text_input("数据名称", "SC–FC 数据", key="upload_name")
        representation = b.selectbox(
            "FC 表示",
            [None, "fisher_z", "pearson_r"],
            format_func=lambda x: {
                None: "请选择",
                "fisher_z": "Fisher z",
                "pearson_r": "Pearson r",
            }[x],
            key="upload_representation",
        )
        aligned = st.checkbox(
            "确认 SC、FC 与 ROI 清单的脑区顺序一致", key="upload_order"
        )
        prepared = None
        pass
        pass
        if atlas_file and sc_files and fc_files:
            try:
                subjects = (
                    parse_subjects(subjects_file.getvalue())
                    if subjects_file
                    else discover_subjects(sc_files, fc_files)
                )
                atlas = parse_atlas(atlas_file.getvalue())
                pairs, missing, extras = match_folders(subjects, sc_files, fc_files)
                st.write(f"配对 {len(pairs)}/{len(subjects)} · {len(atlas)} 个脑区")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {"被试": sid, "SC 文件": sc.name, "FC 文件": fc.name}
                            for sid, sc, fc in pairs
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
                if missing:
                    st.dataframe(
                        pd.DataFrame(missing), hide_index=True, width="stretch"
                    )
                allow_extras = not any(extras.values())
                if not allow_extras:
                    st.warning(
                        "存在未配对或清单外矩阵。请核对完整清单；清空被试清单可按同名文件自动配对。"
                    )
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {"模态": kind, "未导入文件": name}
                                for kind, names in extras.items()
                                for name in names
                            ]
                        ),
                        hide_index=True,
                        width="stretch",
                    )
                    allow_extras = st.checkbox(
                        "仅导入上表已配对被试，明确排除这些清单外文件",
                        key="allow_extras_" + digest([subjects, extras]),
                    )
                if not missing and allow_extras:
                    prepared = (subjects, atlas, pairs)
            except ValueError as exc:
                st.error(str(exc))
        if st.button(
            "上传并交给 Agent",
            type="primary",
            disabled=not (writable and prepared and representation and aligned),
        ):
            subjects, atlas, pairs = prepared
            metadata = dict(
                name=name,
                fc_representation=representation,
                atlas=atlas,
                subject_ids=subjects,
                sc_structure="undirected",
                sc_preprocessing="mean_symmetrize",
                roi_order_confirmed=True,
                start_agent=True,
            )
            fingerprint = digest(
                [
                    metadata,
                    [
                        (
                            sid,
                            hashlib.sha256(sc.getvalue()).hexdigest(),
                            hashlib.sha256(fc.getvalue()).hexdigest(),
                        )
                        for sid, sc, fc in pairs
                    ],
                ]
            )
            key = "upload_incomplete_" + pid
            prior = st.session_state.get(key)
            if not prior or prior["fingerprint"] != fingerprint:
                start = client.post("/imports", metadata)
                if not start:
                    return
                prior = dict(id=start["id"], fingerprint=fingerprint)
                st.session_state[key] = prior
            order = [r["roi_id"] for r in atlas]
            bar = st.progress(0)
            for i, (sid, sc, fc) in enumerate(pairs):
                try:
                    payload = dict(
                        subject_id=sid,
                        sc_filename=str(sc.name).replace("\\", "/").rsplit("/", 1)[-1],
                        fc_filename=str(fc.name).replace("\\", "/").rsplit("/", 1)[-1],
                        sc=matrix_values(sc),
                        fc=matrix_values(fc),
                        sc_roi_ids=order,
                        fc_roi_ids=order,
                    )
                except ValueError as exc:
                    st.error(sid + "：" + str(exc))
                    return
                if not client.post("/imports/" + prior["id"] + "/pair", payload):
                    return
                bar.progress((i + 1) / len(pairs))
            dataset = client.post("/imports/" + prior["id"] + "/finalize")
            if dataset:
                if dataset["record_count"] != len(subjects):
                    st.error("登记数量与被试清单不一致，请查看导入记录。")
                    return
                st.session_state["workspace_notice_" + pid] = (
                    f"已切换至新数据：{dataset['record_count']}名被试，正在检查全部配对。"
                )
                st.session_state.pop(key, None)
                refresh()


def metadata(client, pid, ws, writable):
    if not ws.get("dataset_id"):
        return
    with st.expander("分组与量表（可选）"):
        pass
        m = ws.get("metadata_summary")
        if m:
            pass
        file = st.file_uploader(
            "分组 / 量表 CSV",
            type=["csv"],
            key="attach_metadata_" + pid + ws["dataset_id"],
        )
        if st.button("读取附加表", disabled=not (writable and file)):
            try:
                text = decode_text(file.getvalue())
            except ValueError as exc:
                st.error(str(exc))
                return
            response = client.post(
                "/metadata",
                dict(dataset_id=ws["dataset_id"], filename=file.name, csv_text=text),
            )
            if response and patch_workspace(
                client, ws, dict(metadata_id=response["id"])
            ):
                refresh()
