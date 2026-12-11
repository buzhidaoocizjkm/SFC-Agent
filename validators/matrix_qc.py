"""Read-only SC/FC preflight with diagnostics, remedies and structured step logs.

Requires NumPy. MAT files additionally require SciPy. This module checks numeric
inputs; it does not verify ROI identities, implement SFC models or repair data.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

import numpy as np

VERSION = "0.1.0"


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.flush()
    tmp.replace(path)


class EventLog:
    def __init__(self, path, run_id):
        self.path = Path(path)
        self.run_id = run_id
        self.sequence = 0
        self.handle = self.path.open("x", encoding="utf-8")

    def emit(self, stage, event, record_key=None, **details):
        self.sequence += 1
        row = {
            "schema_version": "1", "timestamp_utc": timestamp(),
            "event_id": uuid.uuid4().hex, "run_id": self.run_id,
            "sequence": self.sequence, "record_key": record_key,
            "stage": stage, "event": event, "details": details,
        }
        self.handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        self.handle.flush()

    @contextmanager
    def step(self, name, record_key=None):
        step_id = uuid.uuid4().hex
        start = time.perf_counter()
        self.emit(name, "started", record_key, step_id=step_id)
        result = {}
        try:
            yield result
        except Exception as exc:
            self.emit(name, "failed", record_key, step_id=step_id,
                      duration_ms=round((time.perf_counter() - start) * 1000, 3),
                      exception_type=type(exc).__name__, message=str(exc))
            raise
        else:
            self.emit(name, "finished", record_key, step_id=step_id,
                      duration_ms=round((time.perf_counter() - start) * 1000, 3), **result)

    def close(self):
        self.handle.close()


def issue(code, severity, message, evidence, possible_causes, remedies,
          cause_status="unconfirmed", blocks=True):
    return {
        "code": code, "severity": severity, "blocks_numeric_qc": blocks,
        "confirmed_finding": message, "evidence": evidence,
        "root_cause_status": cause_status,
        "possible_causes": possible_causes,
        "recommended_actions": remedies,
        "automatic_data_repair": False,
    }


def positions(mask, limit=20):
    return [[int(i) + 1, int(j) + 1] for i, j in np.argwhere(mask)[:limit]]


def components(a):
    edges = np.asarray(a > 0).copy()
    np.fill_diagonal(edges, False)
    seen = np.zeros(len(a), dtype=bool)
    sizes = []
    for start in range(len(a)):
        if seen[start]:
            continue
        stack = [start]
        seen[start] = True
        size = 0
        while stack:
            current = stack.pop()
            size += 1
            for nxt in np.flatnonzero(edges[current] & ~seen):
                seen[nxt] = True
                stack.append(int(nxt))
        sizes.append(size)
    return sizes


def inspect_matrix(matrix, kind, expected_nodes, fc_representation,
                   structure="undirected", atol=1e-8, rtol=1e-8):
    """Inspect without mutating matrix. All element locations are one based."""
    if kind not in {"SC", "FC"}:
        raise ValueError("kind must be SC or FC")
    if fc_representation not in {"pearson_r", "fisher_z"}:
        raise ValueError("Declare FC representation as pearson_r or fisher_z")
    if structure not in {"undirected", "directed"}:
        raise ValueError("Declare directed or undirected structure")
    if expected_nodes < 2 or atol < 0 or rtol < 0:
        raise ValueError("Invalid node count or numeric tolerance")
    a = np.asarray(matrix)
    result = {"matrix_kind": kind, "shape": list(a.shape), "findings": [], "summary": {}}
    found = result["findings"]
    if a.ndim != 2 or a.shape[0] != a.shape[1] or a.size == 0 or a.shape[0] < 2:
        found.append(issue("MATRIX_SHAPE", "error", "矩阵必须为非空二维方阵。",
                           {"shape": list(a.shape)}, ["导出为节点向量或非方阵", "文件包含额外行列"],
                           ["核对原始导出维度、表头和索引列", "重新导出完整矩阵；禁止强行reshape或补行"]))
        return result
    if a.shape[0] != expected_nodes:
        found.append(issue("ROI_COUNT_MISMATCH", "error", "节点数与声明分区不一致。",
                           {"observed": a.shape[0], "expected": expected_nodes},
                           ["使用了不同分区", "导出时丢失或多出ROI"],
                           ["核对atlas和导出清单", "使用相同ROI顺序重新生成；不要补零凑尺寸"]))
    if np.iscomplexobj(a) or not np.issubdtype(a.dtype, np.number):
        found.append(issue("MATRIX_TYPE", "error", "矩阵必须为实数数值数组。",
                           {"dtype": str(a.dtype)}, ["误读了标签或文本", "上游计算产生复数"],
                           ["核对变量与数据类型", "检查上游计算，不直接丢弃虚部"]))
        return result
    a = a.astype(float, copy=False)
    bad = ~np.isfinite(a)
    if bad.any():
        row_counts = bad.sum(axis=1)
        col_counts = bad.sum(axis=0)
        found.append(issue("NONFINITE_INPUT", "error", "原始矩阵含NaN或Inf，阻断该记录。",
                           {"nan_count": int(np.isnan(a).sum()),
                            "positive_inf_count": int(np.isposinf(a).sum()),
                            "negative_inf_count": int(np.isneginf(a).sum()),
                            "positions_1based_sample": positions(bad),
                            "all_nonfinite_rows_1based": (np.flatnonzero(row_counts == len(a)) + 1).tolist(),
                            "all_nonfinite_columns_1based": (np.flatnonzero(col_counts == len(a)) + 1).tolist(),
                            "most_affected_row_1based": int(row_counts.argmax()) + 1,
                            "most_affected_column_1based": int(col_counts.argmax()) + 1},
                           ["ROI时间序列缺失或无方差，相关无定义", "无效值由上游计算或导出产生",
                            "若为Fisher变换后的Inf，需追查原相关是否恰为±1"],
                           ["查阅nonfinite_locations.csv定位元素和ROI索引", "回查对应ROI时间序列、掩模覆盖和相关计算",
                            "如有时间序列，核对每ROI有效帧数、方差和有限值", "修复上游后重新导出并重跑检查；不自动填零或插值"]))
        # Do not let reductions or graph operations hide an invalid input.
        return result
    off = ~np.eye(len(a), dtype=bool)
    values = a[off]
    summary = result["summary"]
    summary.update({"offdiagonal_min": float(values.min()), "offdiagonal_max": float(values.max()),
                    "nonzero_diagonal_count": int(np.count_nonzero(np.diag(a))),
                    "constant_offdiagonal_profile_nodes_1based":
                    [i + 1 for i in range(len(a))
                     if np.all(a[i, np.arange(len(a)) != i] == a[i, np.arange(len(a)) != i][0])]})
    with np.errstate(over="ignore", invalid="ignore"):
        absolute_difference = np.abs(a - a.T)
    difference_overflow = ~np.isfinite(absolute_difference)
    symmetry_bad = difference_overflow | (absolute_difference > (atol + rtol * np.maximum(np.abs(a), np.abs(a.T))))
    is_symmetric = not symmetry_bad.any()
    summary["max_absolute_asymmetry"] = None if difference_overflow.any() else float(np.max(absolute_difference))
    summary["asymmetry_difference_overflow"] = bool(difference_overflow.any())
    summary["is_symmetric_within_tolerance"] = is_symmetric
    if structure == "undirected" and not is_symmetric:
        found.append(issue("ASYMMETRY", "error", "声明为无向矩阵，但不对称误差超过数值容差。",
                           {"max_absolute_difference": summary["max_absolute_asymmetry"],
                            "positions_1based_sample": positions(np.triu(symmetry_bad, 1)), "atol": atol, "rtol": rtol},
                           ["上下三角来自不同导出或处理", "数据实际为有向", "预处理未按同一规则作用于两侧"],
                           ["核对方向性和上游对称化步骤", "只有已确认对称化协议才可生成处理副本，随后重新检查"]))
    if kind == "SC":
        neg = a < 0
        if neg.any():
            found.append(issue("SC_NEGATIVE_WEIGHT", "error", "当前非负SC模型配置中出现负权重。",
                               {"count": int(neg.sum()), "positions_1based_sample": positions(neg)},
                               ["输入了其他类型矩阵", "上游变换或标准化改变了权重符号"],
                               ["核对SC文件、边权含义与变换记录", "不要套用FC规则或直接取绝对值"]))
        graph = (a > 0).copy()
        np.fill_diagonal(graph, False)
        if not graph.any():
            found.append(issue("SC_NO_POSITIVE_EDGES", "error", "SC没有任何非对角正权连接，当前SFC流程不能直接运行。",
                               {"positive_offdiagonal_edges": 0}, ["输入为全零图", "阈值过高或数据导出失败"],
                               ["核对原始SC、边权尺度和阈值", "修复或确认模型适用方案后重新检查，不自动降低阈值"]))
        isolated = np.flatnonzero(~graph.any(axis=1) & ~graph.any(axis=0)) + 1
        summary["isolated_nodes_1based"] = isolated.tolist()
        if isolated.size:
            found.append(issue("SC_ISOLATED_NODES", "warning", "存在没有正权连接的孤立节点。",
                               {"nodes_1based": isolated.tolist()}, ["阈值后断边", "ROI覆盖或结构连接缺失"],
                               ["核对阈值和ROI覆盖", "通信/图谐波等按各模型已确认的断连规则处理；不自动补边"], blocks=False))
        if structure == "undirected" and is_symmetric and not neg.any():
            upper = np.triu(np.ones_like(a, dtype=bool), 1)
            summary["positive_edge_density"] = float(np.mean(a[upper] > 0))
            summary["connected_component_sizes"] = components(a)
            if len(summary["connected_component_sizes"]) > 1:
                found.append(issue("SC_DISCONNECTED", "warning", "无向SC正边图有多个连通分量。",
                                   {"component_sizes": summary["connected_component_sizes"]},
                                   ["原始SC或阈值后的图本身不连通"],
                                   ["按模型能力检查是否能处理断连", "图谐波须明确多个零模态；通信须检查不可达路径处理"], blocks=False))
    else:
        if fc_representation == "pearson_r":
            invalid_r = off & (np.abs(a) > 1 + atol)
            if invalid_r.any():
                found.append(issue("FC_R_OUT_OF_RANGE", "error", "声明为Pearson r的非对角元素超出[-1,1]。",
                                   {"positions_1based_sample": positions(invalid_r), "count": int(invalid_r.sum())},
                                   ["实际是Fisher z却声明为r", "上游计算或导出异常"],
                                   ["核对FC生成代码与表示类型", "不能仅凭范围自动逆变换或截断到±1"]))
        mask = np.triu(np.ones_like(a, dtype=bool), 1) if structure == "undirected" and is_symmetric else off
        edge_values = a[mask]
        summary.update({"edge_statistic_mask": "upper_triangle_no_diagonal" if not np.array_equal(mask, off) else "all_offdiagonal",
                        "edge_statistic_denominator": int(len(edge_values)),
                        "negative_fraction_raw": float(np.mean(edge_values < 0)),
                        "zero_fraction_raw": float(np.mean(edge_values == 0)),
                        "zero_fraction_after_project_negative_clipping": float(np.mean(edge_values <= 0))})
        if (edge_values < 0).any():
            found.append(issue("FC_NEGATIVE_PROJECT_POLICY", "info", "检测到负FC；后续按已确认项目规则置零，矩阵不变形。",
                               {"negative_fraction_raw": summary["negative_fraction_raw"]}, [],
                               ["在上游校验通过后，按项目协议对计算副本置零，并记录变化量", "不修改原文件或最终负SFC"],
                               cause_status="not_applicable", blocks=False))
    if summary["constant_offdiagonal_profile_nodes_1based"]:
        found.append(issue("CONSTANT_PROFILE", "warning", "部分节点的非对角连接轮廓为常数。",
                           {"nodes_1based": summary["constant_offdiagonal_profile_nodes_1based"]},
                           ["全部连接为零", "阈值或输入本身使连接轮廓无方差"],
                           ["Spearman在常数轮廓上无定义，输出节点缺失原因", "按预先设定的有效节点覆盖率检查汇总"], blocks=False))
    return result


def load_matrix(path, variable=None):
    suffix = path.suffix.lower()
    if suffix == ".npy":
        return np.load(path, allow_pickle=False)
    if suffix == ".mat":
        from scipy.io import loadmat
        data = loadmat(path)
        if variable:
            if variable not in data:
                raise ValueError(f"MAT variable not found: {variable}")
            return np.asarray(data[variable])
        candidates = {k: v for k, v in data.items() if not k.startswith("__") and isinstance(v, np.ndarray) and v.ndim == 2}
        if len(candidates) != 1:
            raise ValueError("MAT variable is ambiguous; specify sc_variable/fc_variable in manifest")
        return next(iter(candidates.values()))
    if suffix in {".txt", ".csv"}:
        return np.loadtxt(path, delimiter="," if suffix == ".csv" else None, encoding="utf-8-sig", ndmin=2)
    raise ValueError("Supported formats: numeric TXT, headerless CSV, NPY, and classic MAT (not v7.3)")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def run_preflight(manifest, out, expected_nodes, fc_representation, structure="undirected"):
    manifest, out = Path(manifest).resolve(), Path(out).resolve()
    # Never overwrite a previous inspection or partially written log.
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Output directory must be empty; use a new run directory")
    run_id = uuid.uuid4().hex
    log = EventLog(out / "events.jsonl", run_id)
    records = []
    report = {
        "schema_version": "1", "module_version": VERSION, "run_id": run_id,
        "created_at_utc": timestamp(), "scope": "read_only_matrix_numeric_preflight",
        "python_version": sys.version.split()[0], "numpy_version": np.__version__,
        "module_source_sha256": sha256_file(Path(__file__)),
        "source_manifest_sha256": None, "expected_nodes": expected_nodes,
        "declared_fc_representation": fc_representation, "declared_structure": structure,
        "data_modified": False, "roi_identity_verified": False,
        "full_analysis_submission_ready": False,
        "additional_checks_required": ["ROI identity/order evidence", "atlas/network/coordinate validation", "per-model applicability and confirmed plan", "runtime dependencies"],
        "records": records,
    }
    try:
        with log.step("manifest.read") as ctx:
            report["source_manifest_sha256"] = sha256_file(manifest)
            with manifest.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                if not {"subject_id", "sc_file", "fc_file"}.issubset(reader.fieldnames or []):
                    raise ValueError("Manifest requires subject_id, sc_file, fc_file")
                rows = list(reader)
            if not rows:
                raise ValueError("Manifest has no records")
            ctx["record_count"] = len(rows)
        keys = [json.dumps([r.get("subject_id", "").strip(), r.get("session_id", "").strip(), r.get("run_id", "").strip()], ensure_ascii=False) for r in rows]
        duplicate_keys = {k for k in keys if keys.count(k) > 1}
        with (out / "nonfinite_locations.csv").open("x", newline="", encoding="utf-8-sig") as location_file:
            locations = csv.writer(location_file)
            locations.writerow(["record_key", "matrix_kind", "row_1based", "column_1based", "value_kind"])
            for row, key in zip(rows, keys):
                record = {"record_key": key, "subject_id": row.get("subject_id", ""),
                          "session_id": row.get("session_id", ""), "run_id": row.get("run_id", ""),
                          "status": "checking", "findings": [], "matrices": {}}
                records.append(record)
                if key in duplicate_keys or not row.get("subject_id", "").strip():
                    record["findings"].append(issue("RECORD_ID_INVALID", "error", "记录键重复或被试ID为空。",
                                                    {"record_key": key}, ["配对清单有重复或缺失身份"],
                                                    ["检查subject/session/run唯一键；不按文件顺序猜配对"]))
                arrays = {}
                for kind in ["SC", "FC"]:
                    file_value = row.get(f"{kind.lower()}_file", "").strip()
                    if not file_value:
                        record["findings"].append(issue("FILE_MISSING", "error", f"{kind}文件路径为空。", {},
                                                        ["清单缺少该模态"], ["补充正确文件或明确排除该记录"]))
                        log.emit("file.load", "blocked", key, matrix_kind=kind, error_code="FILE_MISSING")
                        continue
                    matrix_path = Path(file_value)
                    if not matrix_path.is_absolute():
                        matrix_path = manifest.parent / matrix_path
                    try:
                        with log.step(f"{kind}.hash_and_load", key) as ctx:
                            digest = sha256_file(matrix_path)
                            a = load_matrix(matrix_path, row.get(f"{kind.lower()}_variable") or None)
                            if sha256_file(matrix_path) != digest:
                                raise ValueError("Input file changed while loading; freeze inputs and rerun")
                            ctx.update(file_name=matrix_path.name, input_sha256=digest, shape=list(a.shape))
                            record["matrices"][kind] = {"file_name": matrix_path.name, "input_sha256": digest}
                        arrays[kind] = a
                    except Exception as exc:
                        record["findings"].append(issue("FILE_READ_ERROR", "error", f"{kind}文件读取失败。",
                                                        {"file_name": matrix_path.name, "exception_type": type(exc).__name__, "message": str(exc)},
                                                        ["路径或文件不存在", "分隔符、表头、变量名或格式与读取器不匹配"],
                                                        ["按异常详情核对路径与格式", "CSV需纯数值无表头，TXT为数值空白分隔；MAT需明确变量，v7.3需单独读取器"]))
                        continue
                    with log.step(f"{kind}.matrix_check", key) as ctx:
                        inspection = inspect_matrix(a, kind, expected_nodes, fc_representation, structure)
                        record["matrices"][kind].update(inspection)
                        record["findings"].extend(inspection["findings"])
                        ctx["finding_codes"] = [x["code"] for x in inspection["findings"]]
                        ctx["numeric_check_passed"] = not any(x["blocks_numeric_qc"] for x in inspection["findings"])
                        if a.ndim == 2 and np.issubdtype(a.dtype, np.number) and not np.iscomplexobj(a):
                            for i, j in np.argwhere(~np.isfinite(a)):
                                v = a[i, j]
                                locations.writerow([key, kind, int(i) + 1, int(j) + 1,
                                                    "NaN" if np.isnan(v) else "+Inf" if v > 0 else "-Inf"])
                            location_file.flush()
                    if kind == "FC":
                        with log.step("FC.project_negative_preview", key) as ctx:
                            if any(x["blocks_numeric_qc"] for x in inspection["findings"]):
                                ctx["preview_status"] = "not_applied_raw_input_blocked"
                            else:
                                clipped = a.copy()
                                clipped[clipped < 0] = 0
                                preview = inspect_matrix(clipped, kind, expected_nodes, fc_representation, structure)
                                record["matrices"][kind]["project_negative_zero_preview"] = preview["summary"]
                                ctx["preview_status"] = "copy_only_original_unmodified"
                                ctx["new_nonfinite_count"] = int((~np.isfinite(clipped)).sum())
                                constant = preview["summary"].get("constant_offdiagonal_profile_nodes_1based", [])
                                if constant:
                                    record["findings"].append(issue("FC_CONSTANT_AFTER_CLIPPING", "warning", "按项目规则置零负FC后，部分节点连接轮廓变为常数。",
                                                                    {"nodes_1based": constant}, ["负FC置零后该轮廓全为零或其他常数"],
                                                                    ["保留该预处理后果，节点相关无定义时记录缺失", "根据已确认覆盖率规则决定可否汇总，不自动改回负FC"], blocks=False))
                with log.step("pair.shape_check", key) as ctx:
                    if "SC" in arrays and "FC" in arrays and arrays["SC"].shape != arrays["FC"].shape:
                        record["findings"].append(issue("SC_FC_SHAPE_MISMATCH", "error", "SC与FC维度不一致。",
                                                        {"SC": list(arrays["SC"].shape), "FC": list(arrays["FC"].shape)},
                                                        ["模态使用不同分区", "配对或导出不一致"],
                                                        ["核对被试配对与atlas", "按同一ROI清单重新导出；不能插值补齐"]))
                    ctx["shape_match"] = "SC" in arrays and "FC" in arrays and arrays["SC"].shape == arrays["FC"].shape
                record["status"] = "blocked" if any(x["blocks_numeric_qc"] for x in record["findings"]) else "passed_numeric_preflight"
                for finding in record["findings"]:
                    log.emit("qc.finding", "detected", key, error_code=finding["code"], severity=finding["severity"],
                             evidence=finding["evidence"], root_cause_status=finding["root_cause_status"],
                             recommended_actions=finding["recommended_actions"])
                log.emit("record.summary", record["status"], key, finding_codes=[x["code"] for x in record["findings"]])
        with log.step("report.export") as ctx:
            with (out / "qc_issues.csv").open("x", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["record_key", "code", "severity", "blocks_numeric_qc", "confirmed_finding", "root_cause_status", "evidence", "possible_causes", "recommended_actions"])
                for r in records:
                    for item in r["findings"]:
                        writer.writerow([r["record_key"], item["code"], item["severity"], item["blocks_numeric_qc"], item["confirmed_finding"], item["root_cause_status"],
                                         json.dumps(item["evidence"], ensure_ascii=False, allow_nan=False),
                                         "；".join(item["possible_causes"]), "；".join(item["recommended_actions"])])
            report["passed_records"] = sum(r["status"] == "passed_numeric_preflight" for r in records)
            report["blocked_records"] = len(records) - report["passed_records"]
            report["numeric_qc_passed"] = report["blocked_records"] == 0
            report["status"] = "completed" if report["numeric_qc_passed"] else "completed_with_blocked_records"
            write_json(out / "qc_summary.json", report)
            ctx.update(passed_records=report["passed_records"], blocked_records=report["blocked_records"])
        log.emit("qc.run", "finished", numeric_qc_passed=report["numeric_qc_passed"])
    except Exception as exc:
        # Fatal infrastructure/manifest errors are not successful zero-record runs.
        report.update(status="failed", numeric_qc_passed=False,
                      fatal_error={"exception_type": type(exc).__name__, "message": str(exc)})
        log.emit("qc.run", "failed", exception_type=type(exc).__name__, message=str(exc))
        write_json(out / "qc_summary.json", report)
        raise
    finally:
        log.close()
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", required=True, help="CSV with subject_id, sc_file, fc_file; optional session_id, run_id, sc_variable, fc_variable")
    p.add_argument("--out", required=True, help="Empty/new output directory")
    p.add_argument("--expected-nodes", type=int, required=True)
    p.add_argument("--fc-representation", choices=["pearson_r", "fisher_z"], required=True)
    p.add_argument("--structure", choices=["undirected", "directed"], required=True)
    args = p.parse_args(argv)
    try:
        report = run_preflight(args.manifest, args.out, args.expected_nodes, args.fc_representation, args.structure)
    except Exception as exc:
        print(f"Preflight failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: report[k] for k in ["run_id", "status", "passed_records", "blocked_records", "numeric_qc_passed"]}, ensure_ascii=False))
    return 0 if report["numeric_qc_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
