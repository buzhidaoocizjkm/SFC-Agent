"""Paragraph/sentence-aware windows, preserving exact original character ranges."""

import re

VERSION = "paragraph-sentence-v2"


def clean(text):
    text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
    text = re.sub(r"(?m)^\s*\d{1,4}\s*$", "", text)
    text = re.sub(r"(?<!\n)\n(?!\n|#|\s*[-•])", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunks(text, max_chars=1400, overlap=180):
    if not text.strip():
        return []
    boundaries = {0, len(text)}
    for m in re.finditer(
        r"\n\s*\n|(?<=[。！？])|(?<=[.!?])\s+(?=[A-Z])|(?m:^#{1,6}\s)", text
    ):
        boundaries.add(m.end())
    boundaries = sorted(boundaries)
    result = []
    start = 0
    while start < len(text):
        limit = min(len(text), start + max_chars)
        candidates = [
            b for b in boundaries if start + min(300, max_chars // 3) <= b <= limit
        ]
        end = max(candidates) if candidates else limit
        if end < len(text) and not candidates:
            spaces = [m.end() + start for m in re.finditer(r"\s+", text[start:end])]
            if spaces and spaces[-1] > start + max_chars // 2:
                end = spaces[-1]
        raw = text[start:end]
        if raw.strip():
            result.append(dict(start=start, end=end, text=raw, index_text=clean(raw)))
        if end == len(text):
            break
        nexts = [b for b in boundaries if max(start + 1, end - overlap) <= b < end]
        new_start = min(nexts) if nexts else end
        start = max(start + 1, new_start)
    return result


TERMS = {
    "导航": ("navigation",),
    "搜索信息": ("search information",),
    "欧氏距离": ("Euclidean distance", "spatial distance"),
    "随机游走": ("random walk", "diffusion"),
    "通信": ("communication", "communicability", "navigation", "search information"),
    "平均首达": ("mean first passage", "MFPT"),
    "坐标": ("coordinate", "spatial distance"),
    "图谐波": ("harmonic", "eigenmode", "laplacian"),
    "结构功能耦合": ("structure function coupling", "SFC"),
    "主成分": ("principal component", "PCA"),
    "零连接": ("zero", "edge"),
    "负连接": ("negative", "functional"),
    "归一化": ("normalization", "normalisation"),
    "阈值": ("threshold",),
    "多层": ("multilayer", "overlap"),
    "生物物理": ("biophysical", "dynamic mean field", "DMF"),
    "相关": ("correlation", "Spearman"),
    "拟合": ("fit", "regression", "R2"),
}


def expand_query(query):
    parts = [query]
    lower = query.lower()
    for chinese, english in TERMS.items():
        if chinese in query:
            parts.extend(english)
        elif any(
            re.search(r"\b" + re.escape(t.lower()) + r"\b", lower) for t in english
        ):
            parts.append(chinese)
    return " ".join(dict.fromkeys(parts))
