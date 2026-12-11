"""Reproducible subject-level statistics over registered numerical results."""

import csv, io, json, math, itertools, time
from pathlib import Path
import numpy as np
from scipy import stats
from schemas.statistics import MetadataInput, StatisticsInput
from services.security import DomainError
from services.analysis import get_run, file_hash
from storage.database import digest, uid

IDENTITY = ("subject_id", "session_id", "run_label")
MISSING = {"", "na", "nan", "none", "null", "n/a"}


def import_metadata(ctx, data: MetadataInput):
    ctx.require("dataset:write")
    dataset = ctx.object("dataset", data.dataset_id)
    reader = csv.DictReader(io.StringIO(data.csv_text.lstrip("\ufeff")))
    columns = reader.fieldnames or []
    if (
        not columns
        or len(columns) != len(set(columns))
        or "subject_id" not in columns
        or any(not c.strip() or c != c.strip() or len(c) > 100 for c in columns)
    ):
        raise DomainError(
            "METADATA_HEADER",
            "CSV需有subject_id列，列名不得重复、含首尾空白或为空。",
            422,
        )
    rows = []
    seen = set()
    declared = {tuple(str(r.get(k, "")) for k in IDENTITY) for r in dataset["records"]}
    declared_ids = {key[0] for key in declared}
    for i, row in enumerate(reader, 2):
        if None in row or any(v is None for v in row.values()):
            raise DomainError("METADATA_ROW", f"第{i}行列数与表头不一致。", 422)
        row = {k: v.strip() for k, v in row.items()}
        key = tuple(row.get(k, "") for k in IDENTITY)
        if not key[0] or key in seen:
            raise DomainError(
                "METADATA_DUPLICATE",
                f"第{i}行subject/session/run为空或重复，不能任意取第一行。",
                422,
            )
        if key[0] not in declared_ids:
            raise DomainError(
                "METADATA_SUBJECT_MISMATCH",
                f"第{i}行被试{key[0]}不在当前数据集中。",
                422,
            )
        if (key[1] or key[2]) and key not in declared:
            raise DomainError(
                "METADATA_IDENTITY_MISMATCH", f"第{i}行session/run与数据集不匹配。", 422
            )
        seen.add(key)
        rows.append(row)
        if len(rows) > 2000:
            raise DomainError("METADATA_LIMIT", "最多2000条附加记录。", 422)
    if not rows:
        raise DomainError("METADATA_EMPTY", "附加表没有数据行。", 422)
    summary = {
        "rows": len(rows),
        "columns": columns,
        "matched_subjects": len({r["subject_id"] for r in rows}),
        "dataset_subjects": len(declared_ids),
        "unmatched_subjects": sorted(declared_ids - {r["subject_id"] for r in rows}),
    }
    value = {
        "dataset_id": data.dataset_id,
        "dataset_hash": dataset["dataset_hash"],
        "filename": Path(data.filename.replace("\\", "/")).name,
        "columns": columns,
        "rows": rows,
        "content_hash": digest(rows),
        "summary": summary,
    }
    result = ctx.db.put("participant_metadata", ctx.project_id, value)
    ctx.db.event(
        ctx,
        "statistics.metadata",
        "finished",
        dict(metadata_id=result["id"], content_hash=value["content_hash"], **summary),
    )
    return {k: v for k, v in result.items() if k != "rows"}


def valid(v):
    return (
        v is not None
        and isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
    )


def selected_records(result, request):
    records = [
        r
        for r in result.get("results", [])
        if (
            request.models is None or r.get("model_id", "statistical") in request.models
        )
        and (
            request.session_id is None or r.get("session_id", "") == request.session_id
        )
        and (request.run_label is None or r.get("run_label", "") == request.run_label)
    ]
    available = {r.get("model_id", "statistical") for r in result.get("results", [])}
    if request.models and set(request.models) - available:
        raise DomainError(
            "STATS_MODEL_UNAVAILABLE",
            "所选模型没有可用于三级统计的结果；生物物理G/loss不能当作节点SFC。",
            422,
        )
    if not records:
        raise DomainError("STATS_NO_RESULTS", "当前筛选没有三级结果。", 422)
    if request.models is None and len(available) > 1:
        raise DomainError(
            "STATS_MODEL_REQUIRED",
            "该任务包含多个模型，请指定模型，或明确要求对所有模型分别统计。",
            422,
            {"models": sorted(available)},
        )
    seen = set()
    out = []
    for r in records:
        model = r.get("model_id", "statistical")
        key = (model, r["subject_id"])
        if key in seen:
            raise DomainError(
                "STATS_REPEATED_SUBJECT",
                "同一被试存在多个session/run，请指定时点；不能当作独立样本重复计数。",
                422,
            )
        seen.add(key)
        if request.level == "global":
            items = [
                (
                    "global",
                    r["global"].get("value") if r["global"].get("accepted") else None,
                )
            ]
        elif request.level == "network":
            items = [
                (name, v.get("value") if v.get("accepted") else None)
                for name, v in r["networks"].items()
            ]
        else:
            items = [
                (n["roi_id"], n.get("value") if n.get("valid") else None)
                for n in r.get("nodes", [])
            ]
        for target, value in items:
            if request.targets is None or target in request.targets:
                out.append(
                    dict(
                        model_id=model,
                        metric=r.get("metric", "signed_spearman_rho"),
                        target=target,
                        value=value if valid(value) else None,
                        **{k: r.get(k, "") for k in IDENTITY},
                    )
                )
    if request.targets and set(request.targets) - {r["target"] for r in out}:
        raise DomainError(
            "STATS_TARGET_NOT_FOUND", "部分网络或节点编号不在当前结果中。", 422
        )
    if not out:
        raise DomainError("STATS_NO_TARGETS", "没有可统计的网络或节点。", 422)
    return out


def permutation_correlation(x, y, method, count, seed):
    if method == "spearman":
        x = stats.rankdata(x)
        y = stats.rankdata(y)
    x = x - x.mean()
    y = y - y.mean()
    den = float(np.linalg.norm(x) * np.linalg.norm(y))
    observed = float(x @ y / den)
    exact = len(y) <= 8
    hits = 0
    total = 0
    if exact:
        for perm in itertools.permutations(range(len(y))):
            hits += abs(x @ y[list(perm)] / den) >= abs(observed) - 1e-12
            total += 1
    else:
        rng = np.random.default_rng(seed)
        for start in range(0, count, 256):
            n = min(256, count - start)
            orders = np.array([rng.permutation(len(y)) for _ in range(n)])
            hits += int(
                np.count_nonzero(np.abs(y[orders] @ x / den) >= abs(observed) - 1e-12)
            )
            total += n
    return (
        observed,
        float(hits / total if exact else (hits + 1) / (total + 1)),
        total,
        ("exact_permutation" if exact else "monte_carlo_permutation"),
    )


def _safe_number(row, name):
    try:
        v = float(row.get(name, ""))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def compute(ctx, data: StatisticsInput):
    ctx.require("read")
    started = time.monotonic()
    p = data.request
    if p.covariates:
        raise DomainError(
            "STATS_COVARIATES_UNSUPPORTED",
            "本版仅提供未调整的检验，未执行协变量调整，也不会忽略你的调整要求。",
            422,
        )
    if p.p_method == "permutation" and p.operation not in ["spearman", "pearson"]:
        raise DomainError(
            "STATS_METHOD_UNSUPPORTED",
            "置换p值当前仅支持相关分析，未自动改换检验。",
            422,
        )
    job = get_run(ctx, data.run_id)
    if job["kind"] != "analysis" or not job.get("result_ref"):
        raise DomainError("STATS_NOT_READY", "当前分析尚未发布结果。", 422)
    result = ctx.object("result", job["result_ref"])
    observations = selected_records(result, p)
    if len({(r["model_id"], r["target"]) for r in observations}) > 1000:
        raise DomainError(
            "STATS_TARGET_LIMIT", "单次最多1000个模型×目标，请缩小范围。", 422
        )
    if (
        p.p_method == "permutation"
        and len({(r["model_id"], r["target"]) for r in observations}) > 50
    ):
        raise DomainError(
            "STATS_PERMUTATION_LIMIT",
            "置换相关单次最多50个目标，请分批指定网络或节点。",
            422,
        )
    metadata = None
    metadata_map = {}
    if p.operation in ["independent_t", "spearman", "pearson"]:
        if not data.metadata_id:
            raise DomainError(
                "STATS_METADATA_REQUIRED",
                "请在上方附加数据中上传分组/量表CSV，至少包含subject_id和所需变量列。",
                422,
            )
        metadata = ctx.object("participant_metadata", data.metadata_id)
        plan = ctx.object("plan", job["plan_id"])
        if metadata["dataset_id"] != plan["dataset_id"]:
            raise DomainError(
                "STATS_METADATA_DATASET",
                "附加表与当前结果的数据版本不一致，请为当前数据重新上传。",
                422,
            )
        for row in metadata["rows"]:
            metadata_map[tuple(row.get(k, "") for k in IDENTITY)] = row
        column = p.group_column if p.operation == "independent_t" else p.score_column
        if not column or column not in metadata["columns"]:
            raise DomainError(
                "STATS_COLUMN_REQUIRED",
                "请指定附加表中的有效变量列："
                + ", ".join(c for c in metadata["columns"] if c not in IDENTITY),
                422,
                {"columns": metadata["columns"]},
            )
    comparison = None
    paired = {}
    if p.operation == "paired_t":
        if not p.comparison_run_id:
            raise DomainError(
                "STATS_COMPARISON_REQUIRED",
                "配对检验需要明确另一个任务编号，按相同被试配对，不能按行顺序配对。",
                422,
            )
        other = get_run(ctx, p.comparison_run_id)
        if p.comparison_run_id == data.run_id or not other.get("result_ref"):
            raise DomainError(
                "STATS_COMPARISON_INVALID", "请选择另一个已发布结果的分析任务。", 422
            )
        comparison = ctx.object("result", other["result_ref"])
        plan1 = ctx.object("plan", job["plan_id"])
        plan2 = ctx.object("plan", other["plan_id"])
        d1 = ctx.object("dataset", plan1["dataset_id"])
        d2 = ctx.object("dataset", plan2["dataset_id"])
        if (
            d1["atlas"] != d2["atlas"]
            or plan1["parameters"] != plan2["parameters"]
            or plan1.get("model_parameters", {}) != plan2.get("model_parameters", {})
            or plan1["adapter_version"] != plan2["adapter_version"]
        ):
            raise DomainError(
                "STATS_INCOMPARABLE_RUNS",
                "两任务的图谱、参数或算法版本不同，不能自动按同一指标配对。",
                422,
            )
        paired = {
            (r["model_id"], r["metric"], r["target"], r["subject_id"]): r["value"]
            for r in selected_records(comparison, p)
        }
    import hashlib, scipy

    runtime_hash = digest(
        [
            hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            scipy.__version__,
            np.__version__,
        ]
    )
    cache_key = digest(
        [
            runtime_hash,
            ctx.user_id,
            data.model_dump(),
            digest(result),
            metadata.get("content_hash") if metadata else None,
            digest(comparison) if comparison else None,
        ]
    )
    cached = ctx.db.get("statistical_cache", cache_key, ctx.project_id)
    if cached:
        old = ctx.object("statistical_report", cached["report_id"])
        for meta in old["files"].values():
            path = (ctx.db.root / meta["path"]).resolve()
            if (
                not path.is_relative_to(ctx.db.root / "artifacts" / ctx.project_id)
                or file_hash(path) != meta["sha256"]
            ):
                raise DomainError("ARTIFACT_CHANGED", "缓存统计报告的文件已变化。")
        ctx.db.event(
            ctx,
            "statistics.cache",
            "hit",
            {"report_id": old["id"], "run_id": data.run_id},
        )
        return public_report(old)
    groups = p.groups
    if p.operation == "independent_t":

        def group_of(row):
            source = metadata_map.get(
                tuple(row[k] for k in IDENTITY),
                metadata_map.get((row["subject_id"], "", ""), {}),
            )
            return source.get(p.group_column, "")

        detected = sorted(
            {group_of(r) for r in observations if group_of(r).lower() not in MISSING}
        )
        if groups is None:
            if len(detected) != 2:
                raise DomainError(
                    "STATS_GROUPS_REQUIRED",
                    "分组列没有恰好两个有效分组，请明确选择两组。可选："
                    + "、".join(detected),
                    422,
                    {"groups": detected},
                )
            groups = detected
        if len(set(groups)) != 2 or not set(groups) <= set(detected):
            raise DomainError(
                "STATS_GROUPS_INVALID", "两组须不同且确实存在于分组列中。", 422
            )
    buckets = {}
    for r in observations:
        buckets.setdefault((r["model_id"], r["metric"], r["target"]), []).append(r)
    rows = []
    exclusions = []
    for (model, metric, target), items in buckets.items():
        row = dict(
            model_id=model,
            metric=metric,
            target=target,
            operation=p.operation,
            n_total=len(items),
            n=0,
            status="unavailable",
            missing_reason=None,
        )
        values = []
        scores = []
        g1 = []
        g2 = []
        pair_x = []
        pair_y = []
        used = []
        for r in items:
            reason = None
            v = r["value"]
            sid = r["subject_id"]
            if not valid(v):
                reason = "RESULT_MISSING_OR_COVERAGE_FAILED"
            elif p.operation in ["independent_t", "spearman", "pearson"]:
                m = metadata_map.get(
                    tuple(r[k] for k in IDENTITY), metadata_map.get((sid, "", ""))
                )
                if not m:
                    reason = "METADATA_MISSING"
                elif p.operation == "independent_t":
                    label = m.get(p.group_column, "")
                    if label not in groups:
                        reason = "GROUP_MISSING_OR_NOT_SELECTED"
                    else:
                        (g1 if label == groups[0] else g2).append(v)
                else:
                    score = _safe_number(m, p.score_column)
                    if score is None:
                        reason = "SCORE_MISSING_OR_NONNUMERIC"
                    else:
                        scores.append(score)
            elif p.operation == "paired_t":
                second = paired.get((model, metric, target, sid))
                if not valid(second):
                    reason = "PAIRED_RESULT_MISSING"
                else:
                    pair_x.append(v)
                    pair_y.append(second)
            if reason:
                exclusions.append(
                    dict(model_id=model, target=target, subject_id=sid, reason=reason)
                )
                continue
            values.append(v)
            used.append(sid)
        x = np.array(values, float)
        row["n"] = len(x)
        row["n_excluded"] = len(items) - len(x)
        if len(x):
            row.update(
                mean=float(x.mean()),
                sd=float(x.std(ddof=1)) if len(x) > 1 else None,
                median=float(np.median(x)),
                minimum=float(x.min()),
                maximum=float(x.max()),
            )
        if p.operation == "descriptive":
            row.update(
                status="completed" if len(x) else "unavailable",
                missing_reason=None if len(x) else "NO_VALID_VALUES",
            )
        elif p.operation == "independent_t":
            row.update(group_1=groups[0], group_2=groups[1], n_1=len(g1), n_2=len(g2))
            if min(len(g1), len(g2)) < 2:
                row["missing_reason"] = "INSUFFICIENT_GROUP_SAMPLE"
            else:
                a = np.array(g1)
                b = np.array(g2)
                test = stats.ttest_ind(a, b, equal_var=p.equal_var)
                diff = float(a.mean() - b.mean())
                ci = test.confidence_interval()
                row.update(
                    mean_1=float(a.mean()),
                    mean_2=float(b.mean()),
                    mean_difference=diff,
                    statistic=float(test.statistic),
                    df=float(test.df),
                    p_value=float(test.pvalue),
                    ci_low=float(ci.low),
                    ci_high=float(ci.high),
                )
                pooled = (
                    (len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)
                ) / (len(a) + len(b) - 2)
                row["cohen_d"] = diff / np.sqrt(pooled) if pooled > 0 else None
        elif p.operation == "paired_t":
            if len(x) < 2:
                row["missing_reason"] = "INSUFFICIENT_PAIRS"
            else:
                test = stats.ttest_rel(pair_x, pair_y)
                ci = test.confidence_interval()
                row.update(
                    statistic=float(test.statistic),
                    df=float(test.df),
                    p_value=float(test.pvalue),
                    mean_difference=float(np.mean(np.array(pair_x) - pair_y)),
                    ci_low=float(ci.low),
                    ci_high=float(ci.high),
                )
        else:
            if len(x) < 3:
                row["missing_reason"] = "INSUFFICIENT_CORRELATION_SAMPLE"
            elif np.ptp(x) == 0 or np.ptp(scores) == 0:
                row["missing_reason"] = "CONSTANT_VALUE_OR_SCORE"
            elif p.p_method == "permutation":
                rho, pv, count, method = permutation_correlation(
                    x, np.array(scores), p.operation, p.permutations, p.seed
                )
                row.update(
                    statistic=rho, p_value=pv, permutations=count, p_method=method
                )
            else:
                test = (
                    stats.spearmanr(x, scores)
                    if p.operation == "spearman"
                    else stats.pearsonr(x, scores)
                )
                row.update(
                    statistic=float(test.statistic),
                    p_value=float(test.pvalue),
                    p_method="asymptotic",
                )
        if p.operation != "descriptive":
            if valid(row.get("statistic")) and valid(row.get("p_value")):
                row.update(status="completed", missing_reason=None)
            else:
                row.update(
                    status="unavailable",
                    missing_reason=row.get("missing_reason") or "UNDEFINED_STATISTIC",
                )
        for key, value in list(row.items()):
            if isinstance(value, np.generic):
                row[key] = value = value.item()
            if isinstance(value, (float, np.floating)) and not math.isfinite(value):
                row[key] = None
        row["used_subject_ids"] = used
        rows.append(row)
    if p.operation != "descriptive" and rows:
        adjusted = (
            stats.false_discovery_control(
                [r.get("p_value") if valid(r.get("p_value")) else 1.0 for r in rows],
                method="bh",
            )
            if p.correction == "fdr_bh"
            else [r.get("p_value") for r in rows]
        )
        for r, q in zip(rows, adjusted):
            r["q_value"] = (
                float(q)
                if r["status"] == "completed" and p.correction == "fdr_bh"
                else None
            )
            decision_p = r["q_value"] if p.correction == "fdr_bh" else r.get("p_value")
            r["reject_null_at_0_05"] = (
                bool(decision_p < 0.05) if decision_p is not None else None
            )
    plan = ctx.object("plan", job["plan_id"])
    rid = uid()
    folder = ctx.db.root / "artifacts" / ctx.project_id / "statistics" / rid
    folder.mkdir(parents=True)
    protocol = {
        "request": p.model_dump(),
        "run_id": data.run_id,
        "plan_hash": plan.get("plan_hash"),
        "result_id": result["id"],
        "result_hash": digest(result),
        "metadata_id": data.metadata_id,
        "metadata_hash": metadata.get("content_hash") if metadata else None,
        "comparison_result_hash": digest(comparison) if comparison else None,
        "group_order": groups,
        "alternative": "two-sided",
        "family": "all_requested_model_target_tests_in_this_report; undefined tests counted as p=1 for BH",
        "confidence_level": 0.95,
        "alpha": 0.05,
        "software": "sfc-statistics-0.7.0",
        "runtime_hash": runtime_hash,
    }
    warnings = [
        "结果为未调整的统计分析；没有因果或诊断含义。",
        "按被试编号匹配，缺失与排除见下载报告。",
    ]
    if (
        p.operation == "spearman"
        and p.p_method == "asymptotic"
        and any(r["n"] < 500 for r in rows)
    ):
        warnings.append("小样本Spearman渐近p值仅作探索性参考；可明确要求置换检验。")
    report = {
        "id": rid,
        "run_id": data.run_id,
        "actor_id": ctx.user_id,
        "created": time.time(),
        "protocol": protocol,
        "rows": rows,
        "exclusions": exclusions,
        "warnings": warnings,
        "completed_tests": sum(r["status"] == "completed" for r in rows),
        "total_tests": len(rows),
    }
    (folder / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    def write(name, values, default):
        keys = (
            list(dict.fromkeys(k for r in values for k in r if k != "used_subject_ids"))
            or default
        )
        with (folder / name).open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            for r in values:
                row = {k: r.get(k) for k in keys}
                writer.writerow(
                    {
                        k: (
                            "'" + v
                            if isinstance(v, str)
                            and v.lstrip().startswith(("=", "+", "-", "@"))
                            else v
                        )
                        for k, v in row.items()
                    }
                )

    write("statistics.csv", rows, ["model_id", "target", "n"])
    write("excluded.csv", exclusions, ["subject_id", "reason"])
    report["files"] = {
        p.name: {"path": str(p.relative_to(ctx.db.root)), "sha256": file_hash(p)}
        for p in folder.iterdir()
        if p.is_file()
    }
    stored = ctx.db.put("statistical_report", ctx.project_id, report, rid)
    ctx.db.event(
        ctx,
        "statistics.compute",
        "finished",
        {
            "report_id": rid,
            "run_id": data.run_id,
            "operation": p.operation,
            "total_tests": len(rows),
            "completed_tests": report["completed_tests"],
            "protocol_hash": digest(protocol),
            "duration_ms": (time.monotonic() - started) * 1000,
        },
    )
    ctx.db.put("statistical_cache", ctx.project_id, {"report_id": rid}, cache_key)
    return public_report(stored)


def public_report(report):
    return {
        k: v for k, v in report.items() if k not in ["rows", "exclusions", "files"]
    } | {
        "rows": report["rows"][:40],
        "rows_shown": min(40, len(report["rows"])),
        "exclusion_count": len(report["exclusions"]),
        "files": list(report["files"]),
    }


def narrate(report):
    from services.model_presentation import MODEL_LABELS

    p = report["protocol"]["request"]
    labels = {
        "descriptive": "描述性统计",
        "independent_t": "独立样本t检验" if p["equal_var"] else "Welch t检验",
        "paired_t": "配对t检验",
        "spearman": "Spearman相关",
        "pearson": "Pearson相关",
    }
    level = {"global": "全脑", "network": "子网络", "node": "节点"}[p["level"]]
    text = f"**{labels[p['operation']]}** · {level}；{report['completed_tests']}/{report['total_tests']}项有效。"
    for r in report["rows"][:8]:
        label = (
            MODEL_LABELS.get(r["model_id"], r["model_id"])
            + " · "
            + ("全脑" if r["target"] == "global" else r["target"])
        )
        if r["status"] != "completed":
            text += (
                f"\n\n- {label}：无法估计（{r['missing_reason']}，有效n={r['n']}）。"
            )
            continue
        if p["operation"] == "descriptive":
            text += (
                f"\n\n- {label}：n={r['n']}，均值={r['mean']:.6f}，标准差="
                + (f"{r['sd']:.6f}" if r["sd"] is not None else "样本不足")
                + f"，中位数={r['median']:.6f}。"
            )
        else:
            text += (
                f"\n\n- {label}：n={r['n']}，"
                + (
                    "ρ"
                    if p["operation"] == "spearman"
                    else "r" if p["operation"] == "pearson" else "t"
                )
                + f"={r['statistic']:.6f}，p={r['p_value']:.6g}"
                + (
                    f"，BH校正q={r['q_value']:.6g}。"
                    if p["correction"] == "fdr_bh"
                    else "（未校正）。"
                )
            )
    if p["operation"] == "independent_t":
        text += (
            "\n\n比较方向："
            + str(report["protocol"]["group_order"][0])
            + " 减 "
            + str(report["protocol"]["group_order"][1])
            + "；双侧检验。"
        )
    if report["total_tests"] > 8:
        text += "\n\n这里只展示前8项，完整结果可在本条回复下下载。"
    return text + "\n\n" + " ".join(report["warnings"])
