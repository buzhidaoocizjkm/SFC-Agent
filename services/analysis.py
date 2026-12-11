import hashlib
import json
from pathlib import Path
import time

import numpy as np

from schemas.contracts import DatasetInput, PlanInput
from services.security import DomainError
from storage.database import digest, uid, canonical
from validators.matrix_qc import inspect_matrix

ADAPTER_VERSION = "statistical-0.2.0"


def public_job(row, **extra):
    """Expose validated job status without internal numerical checkpoints."""
    value = {k: v for k, v in dict(row).items() if k != "checkpoint"}
    if isinstance(value.get("error"), str):
        value["error"] = json.loads(value["error"])
    return dict(value, **extra)


def runtime_fingerprint():
    import scipy
    import platform

    root = Path(__file__).resolve().parents[1]
    return digest(
        {
            "adapter": ADAPTER_VERSION,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
            "platform": platform.system(),
            "native": __import__(
                "computation.fastdmf_native", fromlist=["status"]
            ).status(),
            "bctpy": __import__("importlib.metadata", fromlist=["version"]).version(
                "bctpy"
            ),
            "files": {
                p: hashlib.sha256((root / p).read_bytes()).hexdigest()
                for p in [
                    "computation/statistical.py",
                    "computation/aggregation.py",
                    "schemas/model_parameters.py",
                    "workers/multimodel_runner.py",
                    "validators/matrix_qc.py",
                    "validators/output_qc.py",
                    "workers/runner.py",
                    "computation/registry.py",
                    "computation/communication.py",
                    "computation/graph_harmonic.py",
                    "computation/multilayer.py",
                    "computation/biophysical.py",
                    "computation/fastdmf_native.py",
                    "native/sfc_fastdmf.cpp",
                    "native/vendor/fastdmf/DMF.hpp",
                ]
            },
        }
    )


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def create_dataset(ctx, data: DatasetInput):
    ctx.require("dataset:write")
    roi_ids = [n.roi_id for n in data.atlas]
    if len(set(roi_ids)) != len(roi_ids):
        raise DomainError("DUPLICATE_ROI", "atlas中ROI重复。", 422)
    from computation.registry import validate_coordinates

    validate_coordinates(data.coordinates, [a.model_dump() for a in data.atlas])
    dataset_id = uid()
    records, keys = [], set()
    folder = ctx.db.root / "artifacts" / ctx.project_id / dataset_id
    folder.mkdir(parents=True, exist_ok=False)
    for i, r in enumerate(data.records):
        key = (r.subject_id, r.session_id, r.run_label)
        if key in keys:
            raise DomainError("DUPLICATE_RECORD", "subject/session/run存在重复。", 422)
        keys.add(key)
        record = {
            "subject_id": r.subject_id,
            "session_id": r.session_id,
            "run_label": r.run_label,
            "sc_roi_ids": r.sc_roi_ids,
            "fc_roi_ids": r.fc_roi_ids,
            "sc_filename": r.sc_filename,
            "fc_filename": r.fc_filename,
        }
        for kind in ["sc", "fc"]:
            try:
                matrix = np.asarray(getattr(r, kind), dtype=float)
            except ValueError:
                raise DomainError("MATRIX_PARSE", "矩阵无法解析为规则数值数组。", 422)
            path = folder / f"{i}_{kind}.npy"
            np.save(path, matrix, allow_pickle=False)
            record[kind + "_path"] = str(path.relative_to(ctx.db.root))
            record[kind + "_hash"] = file_hash(path)
        records.append(record)
    content = {
        "name": data.name,
        "atlas": [a.model_dump() for a in data.atlas],
        "fc_representation": data.fc_representation,
        "records": records,
        "order_evidence": "uploader_explicit_per_matrix_roi_declaration",
        "sc_structure": data.sc_structure,
        "sc_preprocessing": data.sc_preprocessing,
        "coordinates": data.coordinates.model_dump() if data.coordinates else None,
    }
    content["dataset_hash"] = digest(content)
    result = ctx.db.put("dataset", ctx.project_id, content, dataset_id)
    ctx.db.event(
        ctx,
        "dataset.register",
        "finished",
        {
            "dataset_id": dataset_id,
            "records": len(records),
            "dataset_hash": content["dataset_hash"],
        },
    )
    return {k: v for k, v in result.items() if k != "records"}


def inspect_dataset(ctx, dataset_id):
    ctx.require("dataset:write")
    dataset = ctx.object("dataset", dataset_id)
    order = [x["roi_id"] for x in dataset["atlas"]]
    reports = []
    for r in dataset["records"]:
        findings = []
        matrices = {}
        for kind in ["sc", "fc"]:
            span = ctx.db.event(
                ctx,
                "qc." + kind,
                "started",
                {"subject_id": r["subject_id"], "dataset_id": dataset_id},
            )
            path = ctx.db.root / r[kind + "_path"]
            if file_hash(path) != r[kind + "_hash"]:
                raise DomainError("INPUT_CHANGED", "已登记矩阵哈希发生变化。", 409)
            a = np.load(path, allow_pickle=False)
            report = inspect_matrix(
                a,
                kind.upper(),
                len(order),
                dataset["fc_representation"],
                structure=(
                    dataset.get("sc_structure", "undirected")
                    if kind == "sc"
                    else "undirected"
                ),
            )
            if kind == "sc" and dataset.get("sc_preprocessing") == "mean_symmetrize":
                for finding in report["findings"]:
                    if finding["code"] == "ASYMMETRY":
                        finding.update(
                            severity="warning",
                            blocks_numeric_qc=False,
                            confirmed_finding="原始SC不对称；已选择按原统计脚本进行均值对称化，原始数据不会被覆盖。",
                            recommended_actions=[
                                "在参数预览中核对对称化后的矩阵，再确认新方案。"
                            ],
                        )
            if r[kind + "_roi_ids"] != order:
                report["findings"].append(
                    {
                        "code": "ROI_ORDER_MISMATCH",
                        "severity": "error",
                        "blocks_numeric_qc": True,
                        "confirmed_finding": "矩阵的显式ROI声明与atlas顺序不一致。",
                        "recommended_actions": [
                            "重新核对导出ROI顺序，不只比较矩阵尺寸。"
                        ],
                    }
                )
            if a.ndim == 2 and np.issubdtype(a.dtype, np.number):
                report["nonfinite_locations_1based"] = (
                    np.argwhere(~np.isfinite(a)) + 1
                ).tolist()
            matrices[kind] = report
            findings.extend(report["findings"])
            ctx.db.event(
                ctx,
                "qc." + kind,
                "finished",
                {
                    "subject_id": r["subject_id"],
                    "codes": [x["code"] for x in report["findings"]],
                },
                span,
            )
        if matrices["sc"]["shape"] != matrices["fc"]["shape"]:
            findings.append(
                {
                    "code": "SC_FC_SHAPE_MISMATCH",
                    "severity": "error",
                    "blocks_numeric_qc": True,
                    "recommended_actions": ["使用相同分区和顺序重新导出SC/FC。"],
                }
            )
        reports.append(
            {
                "subject_id": r["subject_id"],
                "session_id": r["session_id"],
                "run_label": r["run_label"],
                "sc_filename": r.get("sc_filename", ""),
                "fc_filename": r.get("fc_filename", ""),
                "passed": not any(f["blocks_numeric_qc"] for f in findings),
                "findings": findings,
                "matrices": matrices,
            }
        )
    result = ctx.db.put(
        "inspection",
        ctx.project_id,
        {
            "dataset_id": dataset_id,
            "dataset_hash": dataset["dataset_hash"],
            "passed": all(r["passed"] for r in reports),
            "records": reports,
            "expected_record_count": len(dataset["records"]),
            "checked_record_count": len(reports),
            "order_verification": "explicit_declarations_matched",
        },
    )
    ctx.db.event(
        ctx,
        "inspection",
        "finished",
        {"inspection_id": result["id"], "passed": result["passed"]},
    )
    return result


def queue_inspection(ctx, dataset_id):
    ctx.require("dataset:write")
    dataset = ctx.object("dataset", dataset_id)
    key = "inspect:" + digest([ctx.project_id, dataset_id, dataset["dataset_hash"]])
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT * FROM jobs WHERE task_key=?", (key,)).fetchone()
        if old:
            c.commit()
            return public_job(old, deduplicated=True)
        job_id = uid()
        c.execute(
            """INSERT INTO jobs(id,project_id,actor_id,task_key,idempotency_key,payload_hash,status,created,trace_id,kind,dataset_id)
                     VALUES(?,?,?,?,?,?,'queued',?,?,'inspection',?)""",
            (
                job_id,
                ctx.project_id,
                ctx.user_id,
                key,
                key,
                dataset["dataset_hash"],
                time.time(),
                ctx.trace_id,
                dataset_id,
            ),
        )
        c.commit()
    from services.identity import bind_run

    bind_run(ctx, job_id, dataset_id)
    ctx.db.event(
        ctx,
        "inspection.submit",
        "finished",
        {"operation_id": job_id, "dataset_id": dataset_id},
    )
    return get_run(ctx, job_id)


def create_plan(ctx, data: PlanInput):
    ctx.require("plan:write")
    dataset = ctx.object("dataset", data.dataset_id)
    if dataset["dataset_hash"] != data.expected_dataset_hash:
        raise DomainError("INPUT_CHANGED", "数据集版本不匹配。")
    from computation.registry import validate_plan_models, bundle_version, VERSIONS

    validate_plan_models(dataset, data.models, data.model_parameters.model_dump())
    with ctx.db.connect() as c:
        published = {
            r[0]
            for r in c.execute(
                "SELECT result_ref FROM jobs WHERE project_id=? AND kind='inspection' AND status='completed'",
                (ctx.project_id,),
            )
        }
    inspections = [
        r
        for r in ctx.db.list("inspection", ctx.project_id)
        if r["id"] in published
        and r["dataset_id"] == data.dataset_id
        and r["dataset_hash"] == data.expected_dataset_hash
    ]
    if not inspections or not inspections[-1]["passed"]:
        raise DomainError("QC_BLOCKED", "数据检查未通过，不能创建可执行计划。")
    identity = lambda r: tuple(
        r.get(k, "") for k in ["subject_id", "session_id", "run_label"]
    )
    if [identity(r) for r in inspections[-1]["records"]] != [
        identity(r) for r in dataset["records"]
    ]:
        raise DomainError(
            "QC_RECORD_COVERAGE", "检查未覆盖当前全部被试，不能生成方案，请重新检查。"
        )
    if (
        dataset.get("sc_structure") == "directed"
        and dataset.get("sc_preprocessing") != "mean_symmetrize"
    ):
        raise DomainError(
            "SC_POLICY_REQUIRES_REIMPORT",
            "当前统计模型按原脚本进行SC均值对称化。请重新登记数据并选择此处理规则，旧有向结果仍可查看。",
        )
    preview = preview_parameters(ctx, data.dataset_id, data.parameters.model_dump())
    if any(r["sc_positive_edges_after"] == 0 for r in preview["records"]):
        raise DomainError(
            "PREPROCESS_EMPTY_GRAPH",
            "选定SC阈值会产生无正边图，请检查预览并修改方案。",
            422,
        )
    from computation.aggregation import prepare

    model_previews = (
        {"statistical": preview["records"]} if "statistical" in data.models else {}
    )
    for model in data.models:
        if model == "statistical":
            continue
        settings = data.model_parameters.model_dump()[model]
        model_previews[model] = []
        for record in dataset["records"]:
            sc = np.load(ctx.db.root / record["sc_path"], allow_pickle=False)
            fc = np.load(ctx.db.root / record["fc_path"], allow_pickle=False)
            after, processed_fc = prepare(sc, fc, settings)
            mask = np.triu(np.ones_like(after, dtype=bool), 1)
            model_previews[model].append(
                {
                    "subject_id": record["subject_id"],
                    "sc_threshold": settings["sc_threshold"],
                    "positive_sc_edges": int(np.count_nonzero(after[mask] > 0)),
                    "sc_density": float(np.mean(after[mask] > 0)),
                    "isolated_sc_nodes": int(np.sum(~(after > 0).any(0))),
                    "positive_fc_edges": int(
                        np.count_nonzero(
                            processed_fc[mask] > settings.get("fc_threshold", 0)
                        )
                    ),
                }
            )
            if not (after > 0).any():
                raise DomainError(
                    "PREPROCESS_EMPTY_GRAPH",
                    model + "的SC阈值会移除全部正边，请调整模型参数。",
                    422,
                )
    value = data.model_dump()
    value.update(
        model_previews=model_previews,
        adapter_version=bundle_version(data.models),
        model_versions={m: VERSIONS[m] for m in data.models},
        runtime_hash=runtime_fingerprint(),
        inspection_id=inspections[-1]["id"],
    )
    value["plan_hash"] = digest(value)
    value.update(confirmed=False, confirmed_by=None)
    # A conversational task persists this nonce before calling the tool. Reconciliation
    # after a request/process interruption must recover the same draft, not create another.
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        existing = (
            c.execute(
                "SELECT data FROM objects WHERE kind='plan' AND project_id=? AND json_extract(data,'$.plan_hash')=?",
                (ctx.project_id, value["plan_hash"]),
            ).fetchone()
            if data.execution_nonce
            else None
        )
        result = (
            json.loads(existing["data"])
            if existing
            else ctx.db.put("plan", ctx.project_id, value, connection=c)
        )
        c.commit()
    ctx.db.event(
        ctx,
        "plan.create",
        "finished",
        {"plan_id": result["id"], "plan_hash": result["plan_hash"]},
    )
    return result


def preview_parameters(ctx, dataset_id, parameters):
    ctx.require("plan:write")
    d = ctx.object("dataset", dataset_id)
    with ctx.db.connect() as c:
        row = c.execute(
            "SELECT result_ref FROM jobs WHERE project_id=? AND dataset_id=? AND kind='inspection' AND status='completed' ORDER BY created DESC LIMIT 1",
            (ctx.project_id, dataset_id),
        ).fetchone()
    if not row:
        raise DomainError("QC_BLOCKED", "必须先通过检查才能预览处理副本。")
    if not ctx.object("inspection", row["result_ref"])["passed"]:
        raise DomainError("QC_BLOCKED", "矩阵检查存在阻断问题，不能预览或创建方案。")
    result = []
    n = len(d["atlas"])
    mask = np.triu(np.ones((n, n), dtype=bool), 1)
    for r in d["records"]:
        for kind in ["sc", "fc"]:
            if file_hash(ctx.db.root / r[kind + "_path"]) != r[kind + "_hash"]:
                raise DomainError("INPUT_CHANGED", "矩阵已改变。")
        sc = np.load(ctx.db.root / r["sc_path"], allow_pickle=False)
        fc = np.load(ctx.db.root / r["fc_path"], allow_pickle=False)
        from computation.statistical import preprocess

        after, clipped = preprocess(sc, fc, parameters)
        result.append(
            {
                "subject_id": r["subject_id"],
                "sc_asymmetry_before": float(np.max(np.abs(sc - sc.T))),
                "sc_asymmetry_after": float(np.max(np.abs(after - after.T))),
                "sc_symmetrization": parameters.get("sc_symmetrization", "legacy_none"),
                "sc_positive_edges_before": int(np.count_nonzero(sc[mask] > 0)),
                "sc_positive_edges_after": int(np.count_nonzero(after[mask] > 0)),
                "sc_density_after": float(np.mean(after[mask] > 0)),
                "isolated_nodes_after_1based": (
                    np.flatnonzero(~(after > 0).any(axis=1)) + 1
                ).tolist(),
                "fc_negative_edges_to_zero": int(np.count_nonzero(fc[mask] < 0)),
                "fc_constant_profiles_after_clip_1based": [
                    i + 1
                    for i in range(n)
                    if np.all(
                        clipped[i, np.arange(n) != i]
                        == clipped[i, np.arange(n) != i][0]
                    )
                ],
            }
        )
    output = {
        "dataset_hash": d["dataset_hash"],
        "parameter_hash": digest(parameters),
        "records": result,
        "input_modified": False,
        "order": "去对角线、负FC置零、SC均值对称化、可选SC阈值、可选max归一化。原脚本阈值关闭且不归一化。",
    }
    ctx.db.event(ctx, "parameters.preview", "finished", output)
    return output


def confirm_plan(ctx, plan_id, expected_hash):
    ctx.require("plan:write")
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT data FROM objects WHERE id=? AND kind='plan' AND project_id=?",
            (plan_id, ctx.project_id),
        ).fetchone()
        if not row:
            c.rollback()
            raise DomainError("NOT_FOUND", "方案不存在。", 404)
        p = json.loads(row["data"])
        if p["plan_hash"] != expected_hash:
            c.rollback()
            raise DomainError("PLAN_CHANGED", "方案哈希不匹配。")
        p.update(confirmed=True, confirmed_by=ctx.user_id)
        ctx.db.put("plan", ctx.project_id, p, plan_id, connection=c)
        c.commit()
    ctx.db.event(
        ctx,
        "plan.confirm",
        "finished",
        {"plan_id": plan_id, "plan_hash": expected_hash},
    )
    return p


def submit_run(ctx, plan_id, expected_hash, idempotency_key):
    ctx.require("run:write")
    if not idempotency_key or len(idempotency_key) > 128:
        raise DomainError(
            "IDEMPOTENCY_REQUIRED", "提交必须提供长度1–128的幂等键。", 422
        )
    p = ctx.object("plan", plan_id)
    if not p["confirmed"] or p["plan_hash"] != expected_hash:
        raise DomainError("PLAN_NOT_CONFIRMED", "只允许提交哈希一致且已确认的方案。")
    d = ctx.object("dataset", p["dataset_id"])
    check = ctx.object("inspection", p["inspection_id"])
    if d["dataset_hash"] != p["expected_dataset_hash"] or not check["passed"]:
        raise DomainError("QC_BLOCKED", "数据版本或QC状态不允许提交。")
    from computation.registry import bundle_version, validate_plan_models

    if p["adapter_version"] != bundle_version(p["models"]):
        raise DomainError(
            "CAPABILITY_UNAVAILABLE",
            "此方案属于旧统计版本，请创建并确认新版方案后重算；历史结果不会被覆盖。",
            503,
        )
    validate_plan_models(d, p["models"], p.get("model_parameters", {}))
    if p["runtime_hash"] != runtime_fingerprint():
        raise DomainError("RUNTIME_CHANGED", "代码或数值依赖已改变，需要新方案。")
    for r in d["records"]:
        for kind in ["sc", "fc"]:
            if file_hash(ctx.db.root / r[kind + "_path"]) != r[kind + "_hash"]:
                raise DomainError("INPUT_CHANGED", "矩阵在检查后被修改，必须重新登记。")
    task_key = digest([ctx.project_id, p["plan_hash"], ADAPTER_VERSION])
    payload_hash = digest([plan_id, expected_hash])
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        request = c.execute(
            "SELECT * FROM idempotency_requests WHERE project_id=? AND actor_id=? AND key=?",
            (ctx.project_id, ctx.user_id, idempotency_key),
        ).fetchone()
        if request:
            prior = c.execute(
                "SELECT * FROM jobs WHERE id=?", (request["job_id"],)
            ).fetchone()
            c.commit()
            if request["payload_hash"] != payload_hash:
                raise DomainError(
                    "IDEMPOTENCY_CONFLICT", "相同幂等键不可对应不同请求。"
                )
            return public_job(prior, deduplicated=True)
        existing = c.execute(
            "SELECT * FROM jobs WHERE task_key=?", (task_key,)
        ).fetchone()
        if existing:
            c.execute(
                "INSERT INTO idempotency_requests VALUES(?,?,?,?,?)",
                (
                    ctx.project_id,
                    ctx.user_id,
                    idempotency_key,
                    payload_hash,
                    existing["id"],
                ),
            )
            c.commit()
            return public_job(existing, deduplicated=True)
        queued = c.execute(
            "SELECT count(*) FROM jobs WHERE project_id=? AND status IN ('queued','running','cancel_requested')",
            (ctx.project_id,),
        ).fetchone()[0]
        if queued >= 20:
            c.rollback()
            raise DomainError("QUEUE_LIMIT", "该项目并发/排队额度已满。", 429)
        job_id = uid()
        c.execute(
            """INSERT INTO jobs(id,project_id,actor_id,plan_id,task_key,idempotency_key,payload_hash,status,created,trace_id)
                     VALUES(?,?,?,?,?,?,?,'queued',?,?)""",
            (
                job_id,
                ctx.project_id,
                ctx.user_id,
                plan_id,
                task_key,
                idempotency_key,
                payload_hash,
                time.time(),
                ctx.trace_id,
            ),
        )
        c.execute(
            "INSERT INTO idempotency_requests VALUES(?,?,?,?,?)",
            (ctx.project_id, ctx.user_id, idempotency_key, payload_hash, job_id),
        )
        c.commit()
    from services.identity import bind_run

    bind_run(ctx, job_id, p["dataset_id"])
    ctx.db.event(ctx, "run.submit", "finished", {"run_id": job_id, "plan_id": plan_id})
    return get_run(ctx, job_id)


def get_run(ctx, run_id):
    ctx.require("read")
    with ctx.db.connect() as c:
        row = c.execute(
            "SELECT * FROM jobs WHERE id=? AND project_id=?", (run_id, ctx.project_id)
        ).fetchone()
    if not row:
        raise DomainError("NOT_FOUND", "运行不存在。", 404)
    from services.identity import decorate

    return decorate(ctx, public_job(row))


def cancel_run(ctx, run_id):
    ctx.require("run:write")
    get_run(ctx, run_id)
    with ctx.db.connect() as c:
        c.execute(
            "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancel_requested' END WHERE id=? AND project_id=? AND status IN ('queued','running')",
            (run_id, ctx.project_id),
        )
    ctx.db.event(ctx, "run.cancel", "requested", {"run_id": run_id})
    return get_run(ctx, run_id)


def retry_run(ctx, run_id, expected_hash):
    ctx.require("run:write")
    job = get_run(ctx, run_id)
    if job["actor_id"] != ctx.user_id:
        raise DomainError(
            "RETRY_ACTOR_FORBIDDEN", "当前版本只允许原提交主体重试。", 403
        )
    if (
        job["kind"] != "analysis"
        or job["status"] not in ["failed", "partial"]
        or job["attempt"] >= 3
    ):
        raise DomainError(
            "RETRY_NOT_ALLOWED",
            "仅允许失败或部分完成的分析任务在3次总attempt内显式重试。",
        )
    # Reuse the full submission gate; this deduplicates rather than creating a new job.
    submit_run(ctx, job["plan_id"], expected_hash, "retry-check:" + uid())
    with ctx.db.connect() as c:
        n = c.execute(
            "UPDATE jobs SET status='queued',worker_id=NULL,lease_until=NULL,error=NULL WHERE id=? AND status IN ('failed','partial') AND attempt<3",
            (run_id,),
        ).rowcount
    if not n:
        raise DomainError("RETRY_CONFLICT", "任务状态已改变。")
    ctx.db.event(
        ctx,
        "run.retry",
        "requested",
        {"run_id": run_id, "next_attempt": job["attempt"] + 1},
    )
    return get_run(ctx, run_id)
