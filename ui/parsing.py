"""Browser-upload parsers. Never infer modalities or repair matrix values."""

import csv
import io
import re
import numpy as np
from utils.text_io import decode_text

NETWORK_NAMES = {
    "Vis": "视觉",
    "SomMot": "躯体运动",
    "DorsAttn": "背侧注意",
    "SalVentAttn": "显著性/腹侧注意",
    "Limbic": "边缘",
    "Cont": "控制",
    "Default": "默认",
}


def parse_subjects(raw):
    values = [s.strip() for s in decode_text(raw).splitlines() if s.strip()]
    if not values or len(values) > 2000:
        raise ValueError("被试清单应有1至2000行编号。")
    if len(set(values)) != len(values):
        raise ValueError("被试编号重复。")
    if any(
        len(s) > 100 or re.search(r"[\\/\s,\x00-\x1f]", s) or s in (".", "..")
        for s in values
    ):
        raise ValueError("每行填写被试编号或文件名，不含路径、空白或逗号。")
    return values


def parse_atlas(raw):
    text = decode_text(raw).strip()
    lines = [s for s in text.splitlines() if s.strip()]
    rows = []
    if not lines:
        raise ValueError("ROI文件为空。")
    if "roi_id" in lines[0] and "network_id" in lines[0]:
        for r in csv.DictReader(io.StringIO(text)):
            rows.append(
                {
                    "roi_id": r["roi_id"].strip(),
                    "network_id": r["network_id"].strip(),
                    "roi_name": r.get("roi_name", "").strip(),
                }
            )
    elif any("Networks_" in line for line in lines[:3]):
        for line in lines:
            fields = line.split()
            if len(fields) < 2:
                raise ValueError("Schaefer标签表缺少编号或名称。")
            m = re.fullmatch(r"7Networks_(LH|RH)_([^_]+)_.+", fields[1])
            if not m or m.group(2) not in NETWORK_NAMES:
                raise ValueError("无法明确解析Schaefer七网络名称。")
            rows.append(
                {"roi_id": fields[0], "network_id": m.group(2), "roi_name": fields[1]}
            )
    else:
        terms = re.split(r"[\s,]+", text)
        if not all(re.fullmatch(r"\d+", s) for s in terms):
            raise ValueError("ROI需为Schaefer标签表、ROI CSV或逐节点数字网络标签。")
        rows = [
            {"roi_id": str(i + 1), "network_id": s, "roi_name": ""}
            for i, s in enumerate(terms)
        ]
    if not 3 <= len(rows) <= 2000 or any(
        not r["roi_id"] or not r["network_id"] for r in rows
    ):
        raise ValueError("ROI表需有3至2000个有效节点。")
    if len({r["roi_id"] for r in rows}) != len(rows):
        raise ValueError("ROI编号重复。")
    return rows


def file_index(files):
    result = {}
    for f in files:
        name = str(f.name).replace("\\", "/").rsplit("/", 1)[-1]
        if name in result:
            raise ValueError("文件夹及子文件夹中有同名矩阵：" + name)
        result[name] = f
    return result


def match_folders(subjects, sc_files, fc_files):
    sc, fc = file_index(sc_files), file_index(fc_files)
    pairs = []
    missing = []
    used = [set(), set()]
    for sid in subjects:
        names = []
        for i, (kind, index) in enumerate([("SC", sc), ("FC", fc)]):
            names_allowed = (
                [sid]
                if sid.lower().endswith((".txt", ".csv", ".npy"))
                else [sid + ext for ext in (".txt", ".csv", ".npy")]
            )
            found = [n for n in index if n in names_allowed]
            if len(found) != 1:
                missing.append(
                    {
                        "被试": sid,
                        "模态": kind,
                        "问题": (
                            "缺少 " + sid + ".txt"
                            if not found
                            else "有多个格式文件，请只保留一份"
                        ),
                    }
                )
            names.append(found[0] if len(found) == 1 else None)
        if all(names):
            a, b = names
            if a in used[0] or b in used[1]:
                missing.append(
                    {
                        "被试": sid,
                        "模态": "配对",
                        "问题": "两条清单指向同一文件，请勿同时填写编号和对应文件名。",
                    }
                )
                continue
            pairs.append((sid, sc[a], fc[b]))
            used[0].add(a)
            used[1].add(b)
    return (
        pairs,
        missing,
        {"SC": sorted(set(sc) - used[0]), "FC": sorted(set(fc) - used[1])},
    )


def discover_subjects(sc_files, fc_files):
    """Derive identities from exact basenames; unmatched modalities remain visible."""
    sc, fc = file_index(sc_files), file_index(fc_files)
    names = sorted(set(sc) | set(fc))
    subjects = list(dict.fromkeys(name.rsplit(".", 1)[0] for name in names))
    # match_folders rejects duplicate formats and missing pairs for every identity.
    if not subjects:
        raise ValueError("请选择 SC 和 FC 矩阵。")
    return subjects


def matrix_values(file):
    raw = file.getvalue()
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("单个矩阵超过16MB，请核对导出格式或转换为NPY。")
    a = (
        np.load(io.BytesIO(raw), allow_pickle=False)
        if str(file.name).lower().endswith(".npy")
        else np.loadtxt(
            io.StringIO(decode_text(raw)),
            delimiter="," if str(file.name).lower().endswith(".csv") else None,
        )
    )
    if a.ndim != 2:
        raise ValueError("要求二维矩阵，不接受节点向量。")
    return [
        [
            (
                float(x)
                if np.isfinite(x)
                else "NaN" if np.isnan(x) else "Inf" if x > 0 else "-Inf"
            )
            for x in row
        ]
        for row in a
    ]


def parse_coordinates(raw, space, provenance, confirmed):
    """Only an explicitly headed table can be interpreted as XYZ, never order.txt RGB."""
    from schemas.contracts import Coordinates

    text = decode_text(raw).strip()
    lines = text.splitlines()
    if not lines:
        raise ValueError("XYZ表为空。")
    rows = []
    if "," in lines[0]:
        parsed = list(csv.DictReader(io.StringIO(text)))
    else:
        names = lines[0].split()
        parsed = [
            dict(zip(names, line.split(), strict=True))
            for line in lines[1:]
            if line.strip()
        ]
    for r in parsed:
        if not {"roi_id", "x", "y", "z"}.issubset(r):
            raise ValueError(
                "坐标表必须有表头 roi_id,x,y,z。Schaefer标签表的RGB不能当坐标。"
            )
        rows.append(
            dict(
                roi_id=r["roi_id"].strip(), **{k: float(r[k]) for k in ["x", "y", "z"]}
            )
        )
    return Coordinates(
        rows=rows,
        units="mm",
        space=space,
        provenance=provenance,
        roi_order_confirmed=confirmed,
    ).model_dump()
