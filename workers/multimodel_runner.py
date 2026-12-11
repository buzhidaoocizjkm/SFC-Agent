"""Durable record×model execution. Partial success never fabricates a metric."""

import csv, json, math, os, shutil, time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from computation.registry import calculate, VERSIONS
from schemas.model_parameters import ModelParameters
from services.analysis import file_hash
from services.security import DomainError
from storage.database import canonical
from validators.output_qc import validate_statistical_output


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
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


def run(worker, job, ctx, plan):
    dataset = ctx.object("dataset", plan["dataset_id"])
    from services.identity import for_run

    analysis_identity = for_run(ctx, job)
    common = plan["parameters"]
    settings = ModelParameters.model_validate(
        plan.get("model_parameters", {})
    ).model_dump()
    checkpoint = (
        json.loads(job["checkpoint"])
        if job["checkpoint"]
        else {
            "plan_hash": plan["plan_hash"],
            "results": [],
            "biophysical": [],
            "failures": [],
            "completed": [],
            "bio_work": {},
        }
    )
    if checkpoint["plan_hash"] != plan["plan_hash"]:
        raise ValueError("CHECKPOINT_PLAN_MISMATCH")
    if job["attempt"] > 1:
        failed = {f["task_key"] for f in checkpoint["failures"]}
        checkpoint["completed"] = [
            k for k in checkpoint["completed"] if k not in failed
        ]
        checkpoint["failures"] = []
    folder = (
        ctx.db.root / "artifacts" / ctx.project_id / job["id"] / str(job["attempt"])
    )
    folder.mkdir(parents=True, exist_ok=True)

    def check():
        worker.check_lease(job["id"], job["attempt"])
        ctx.require("run:write")

    def save():
        check()
        with ctx.db.connect() as c:
            updated = c.execute(
                "UPDATE jobs SET checkpoint=? WHERE id=? AND worker_id=? AND attempt=? AND status='running'",
                (canonical(checkpoint), job["id"], worker.worker_id, job["attempt"]),
            ).rowcount
            if not updated:
                raise DomainError("LEASE_LOST", "保存检查点时租约已变化。")

    for index, source in enumerate(dataset["records"]):
        check()
        for kind in ["sc", "fc"]:
            if (
                file_hash(ctx.db.root / source[kind + "_path"])
                != source[kind + "_hash"]
            ):
                raise ValueError("INPUT_CHANGED")
        sc = np.load(ctx.db.root / source["sc_path"], allow_pickle=False)
        fc = np.load(ctx.db.root / source["fc_path"], allow_pickle=False)
        for model in plan["models"]:
            check()
            key = f"{index}:{model}"
            if key in checkpoint["completed"]:
                continue
            identity = {k: source[k] for k in ["subject_id", "session_id", "run_label"]}
            span = ctx.db.event(
                ctx,
                "model." + model,
                "started",
                dict(identity, run_id=job["id"], model_id=model, task_key=key),
            )
            try:
                runtime = {}
                if model == "biophysical":
                    biofolder = folder / "biophysical" / str(index)
                    previous = checkpoint["bio_work"].get(key)
                    if (
                        previous
                        and (ctx.db.root / previous) != biofolder
                        and (ctx.db.root / previous / "trials.json").exists()
                    ):
                        biofolder.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(
                            ctx.db.root / previous / "trials.json",
                            biofolder / "trials.json",
                        )
                    checkpoint["bio_work"][key] = str(
                        biofolder.relative_to(ctx.db.root)
                    )
                    save()

                    trial_spans = {}

                    def on_trial(t):
                        check()
                        trial_key = (t["seed"], t["g"], t["replicate"])
                        event = (
                            "started"
                            if t["status"] == "started"
                            else "finished" if t["status"] == "completed" else "failed"
                        )
                        span_id = ctx.db.event(
                            ctx,
                            "simulation.trial",
                            event,
                            dict(t, subject_id=source["subject_id"], model_id=model),
                            span_id=trial_spans.get(trial_key),
                        )
                        if event == "started":
                            trial_spans[trial_key] = span_id

                    runtime = {
                        "folder": biofolder,
                        "fc_representation": dataset["fc_representation"],
                        "artifact_root": ctx.db.root,
                        "retry_failed": job["attempt"] > 1,
                        "check_cancel": check,
                        "on_trial": on_trial,
                    }
                result = calculate(
                    model,
                    sc,
                    fc,
                    common,
                    settings,
                    dataset["atlas"],
                    dataset.get("coordinates"),
                    **runtime,
                )
                result.update(identity)
                if model != "biophysical":
                    test = dict(result, metric="signed_spearman_rho")
                    validate_statistical_output(
                        [test], dict(dataset, records=[source]), common
                    )
                    if model != "statistical" and any(
                        n["value"] is not None and not 0 <= n["value"] <= 1 + 1e-9
                        for n in result["nodes"]
                    ):
                        raise ValueError("MODEL_RESULT_RANGE")
                    checkpoint["results"].append(result)
                else:
                    if not (
                        math.isfinite(result["best_loss"])
                        and settings[model]["g_min"]
                        <= result["best_g"]
                        <= settings[model]["g_max"]
                    ):
                        raise ValueError("BIO_OUTPUT_CONTRACT")
                    checkpoint["biophysical"].append(result)
                ctx.db.event(
                    ctx,
                    "model." + model,
                    "finished",
                    dict(identity, metric=result["metric"], model_id=model),
                    span,
                )
            except Exception as exc:
                if isinstance(exc, DomainError) and exc.code in [
                    "CANCELLED",
                    "LEASE_LOST",
                    "FORBIDDEN",
                ]:
                    raise
                failure = dict(
                    identity,
                    model_id=model,
                    task_key=key,
                    code=getattr(
                        exc,
                        "code",
                        str(exc) if str(exc).isupper() else "MODEL_COMPUTE_FAILED",
                    ),
                    message=str(exc),
                )
                checkpoint["failures"].append(failure)
                ctx.db.event(ctx, "model." + model, "failed", failure, span)
            checkpoint["completed"].append(key)
            save()
    check()
    # Every registered pair must have exactly one outcome for each selected model.
    from collections import Counter

    expected = Counter(
        (r["subject_id"], r["session_id"], r["run_label"], m)
        for r in dataset["records"]
        for m in plan["models"]
    )
    outcomes = (
        checkpoint["results"] + checkpoint["biophysical"] + checkpoint["failures"]
    )
    actual = Counter(
        (r["subject_id"], r["session_id"], r["run_label"], r["model_id"])
        for r in outcomes
    )
    if actual != expected:
        raise ValueError("RESULT_RECORD_MODEL_COVERAGE")
    completed_at = time.time()
    stamp = datetime.fromtimestamp(completed_at, timezone.utc).isoformat()
    rows = {
        k: [] for k in ["subject_sfc", "global", "networks", "nodes", "biophysical"]
    }
    source_map = {
        (r["subject_id"], r["session_id"], r["run_label"]): r
        for r in dataset["records"]
    }

    def base(result):
        source = source_map[
            tuple(result[k] for k in ["subject_id", "session_id", "run_label"])
        ]
        return {k: result[k] for k in ["subject_id", "session_id", "run_label"]} | dict(
            model_id=result["model_id"],
            analysis_id=(
                analysis_identity["display_id"] if analysis_identity else job["id"]
            ),
            metric=result["metric"],
            model_version=result["model_version"],
            run_id=job["id"],
            plan_hash=plan["plan_hash"],
            dataset_id=dataset["id"],
            completed_at=stamp,
            sc_filename=source.get("sc_filename", ""),
            fc_filename=source.get("fc_filename", ""),
        )

    for result in checkpoint["results"]:
        common_row = base(result)
        g = result["global"]
        rows["subject_sfc"].append(
            common_row
            | dict(
                whole_brain_sfc=g["value"],
                n_valid_nodes=g["n_valid_nodes"],
                n_total_nodes=g["n_total_nodes"],
                coverage=g["coverage"],
                accepted=g["accepted"],
            )
        )
        rows["global"].append(common_row | g)
        rows["networks"].extend(
            common_row | dict(network_id=n, **v) for n, v in result["networks"].items()
        )
        rows["nodes"].extend(common_row | node for node in result["nodes"])
    for result in checkpoint["biophysical"]:
        rows["biophysical"].append(
            base(result)
            | {k: result[k] for k in ["best_g", "best_loss", "valid_candidates"]}
        )
    fallback = ["subject_id", "model_id", "metric"]
    for name, values in rows.items():
        write_csv(
            folder / (name + ".csv"), values, list(values[0]) if values else fallback
        )
    (folder / "failures.json").write_text(
        json.dumps(checkpoint["failures"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    files = {
        p.name: {"path": str(p.relative_to(ctx.db.root)), "sha256": file_hash(p)}
        for p in folder.glob("*.csv")
    }
    files["failures.json"] = {
        "path": str((folder / "failures.json").relative_to(ctx.db.root)),
        "sha256": file_hash(folder / "failures.json"),
    }
    for index, result in enumerate(checkpoint["biophysical"]):
        for rep, dirname in enumerate(result["best_replicate_directories"]):
            for name in [
                "bold.npy",
                "simulated_fc.npy",
                "filtered_bold.npy",
                "fit_fc_normalized.npy",
            ]:
                p = ctx.db.root / dirname / name
                files[f"biophysical/{index}/rep{rep}/{name}"] = {
                    "path": str(p.relative_to(ctx.db.root)),
                    "sha256": file_hash(p),
                }
    trial_rows = []
    for result in checkpoint["biophysical"]:
        for candidate in result["trials"]:
            for trial in candidate["replicates"]:
                trial_rows.append(
                    {
                        "subject_id": result["subject_id"],
                        "g": trial["g"],
                        "seed": trial["seed"],
                        "replicate": trial["replicate"],
                        "status": trial["status"],
                        "loss": trial.get("loss"),
                        "duration_ms": trial.get("duration_ms"),
                        "error_code": trial.get("error", {}).get("code", ""),
                    }
                )
    if trial_rows:
        p = folder / "trials.csv"
        write_csv(p, trial_rows, list(trial_rows[0]))
        files[p.name] = {
            "path": str(p.relative_to(ctx.db.root)),
            "sha256": file_hash(p),
        }
    for key, dirname in checkpoint["bio_work"].items():
        for name in ["trials.json", "empirical_fit_fc.npy"]:
            p = ctx.db.root / dirname / name
            if p.exists():
                files[f"biophysical/{key.split(':')[0]}/{name}"] = {
                    "path": str(p.relative_to(ctx.db.root)),
                    "sha256": file_hash(p),
                }
    valid = bool(checkpoint["results"] or checkpoint["biophysical"])
    coverage = all(
        r["global"]["accepted"] and all(v["accepted"] for v in r["networks"].values())
        for r in checkpoint["results"]
    )
    status = (
        "completed"
        if valid and coverage and not checkpoint["failures"]
        else "partial" if valid else "failed"
    )
    artifact_data = {
        "analysis_id": (
            analysis_identity["display_id"] if analysis_identity else job["id"]
        ),
        "run_id": job["id"],
        "plan_hash": plan["plan_hash"],
        "results": checkpoint["results"],
        "biophysical": checkpoint["biophysical"],
        "failures": checkpoint["failures"],
        "models": plan["models"],
        "files": files,
        "adapter_version": plan["adapter_version"],
        "completed_at": completed_at,
        "status": status,
    }
    check()
    with ctx.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
        if (
            row["worker_id"] != worker.worker_id
            or row["attempt"] != job["attempt"]
            or row["status"] != "running"
        ):
            raise DomainError("LEASE_LOST", "发布前租约已变化。")
        artifact = ctx.db.put("result", ctx.project_id, artifact_data, connection=c)
        c.execute(
            "UPDATE jobs SET status=?,result_ref=?,ended=?,error=? WHERE id=?",
            (
                status,
                artifact["id"],
                completed_at,
                (
                    canonical(
                        {
                            "code": "ALL_MODELS_FAILED",
                            "message": "全部模型失败，详见逐模型诊断。",
                        }
                    )
                    if not valid
                    else None
                ),
                job["id"],
            ),
        )
        c.commit()
    ctx.db.event(
        ctx,
        "worker.attempt",
        "finished",
        {"run_id": job["id"], "status": status, "result_ref": artifact["id"]},
        span_id=ctx.parent_span_id,
    )
