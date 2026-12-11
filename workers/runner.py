import argparse
import csv
import json
from pathlib import Path
import threading
import time
from datetime import datetime, timezone

import numpy as np

from computation.statistical import calculate, preprocess
from services.analysis import file_hash, inspect_dataset, runtime_fingerprint
from services.security import Context, DomainError
from storage.database import Database, canonical, uid
from validators.output_qc import validate_statistical_output


class Worker:
    def __init__(self, db, lease_seconds=60):
        self.db, self.lease_seconds, self.worker_id = db, lease_seconds, uid()

    def claim(self):
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute(
                "UPDATE jobs SET status='cancelled',ended=? WHERE status='cancel_requested' AND lease_until<?",
                (now, now),
            )
            c.execute(
                "UPDATE jobs SET status='failed',ended=?,error=? WHERE status='running' AND lease_until<? AND attempt>=3",
                (
                    now,
                    canonical(
                        {
                            "code": "ATTEMPTS_EXHAUSTED",
                            "message": "Worker失联后达到3次总attempt上限。",
                        }
                    ),
                    now,
                ),
            )
            row = c.execute(
                "SELECT * FROM jobs WHERE status='queued' OR (status='running' AND lease_until<? AND attempt<3) ORDER BY created LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                c.commit()
                return None
            c.execute(
                "UPDATE jobs SET status='running',attempt=attempt+1,lease_until=?,worker_id=?,started=COALESCE(started,?) WHERE id=?",
                (now + self.lease_seconds, self.worker_id, now, row["id"]),
            )
            row = c.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()
            c.commit()
        return dict(row)

    def check_lease(self, job_id, attempt):
        with self.db.connect() as c:
            row = c.execute(
                "SELECT status,worker_id,attempt FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row["worker_id"] != self.worker_id or row["attempt"] != attempt:
            raise DomainError("LEASE_LOST", "租约已被其他attempt接管。")
        if row["status"] == "cancel_requested":
            raise DomainError("CANCELLED", "用户请求取消。")
        if row["status"] != "running":
            raise DomainError("LEASE_LOST", "任务已不在运行。")

    def heartbeat(self, job, stop):
        while not stop.wait(max(0.05, self.lease_seconds / 3)):
            with self.db.connect() as c:
                c.execute(
                    "UPDATE jobs SET lease_until=? WHERE id=? AND worker_id=? AND attempt=? AND status IN ('running','cancel_requested')",
                    (
                        time.time() + self.lease_seconds,
                        job["id"],
                        self.worker_id,
                        job["attempt"],
                    ),
                )

    def run_one(self):
        job = self.claim()
        if not job:
            from services.assistant_requests import run_pending
            from workers.workflow_continuation import resume

            resume(self.db)
            return run_pending(self.db)
        ctx = Context(
            self.db, job["actor_id"], job["project_id"], trace_id=job["trace_id"]
        )
        from services.identity import for_run

        session = for_run(ctx, job)
        ctx.session_id = session["id"] if session else None
        stop = threading.Event()
        heart = threading.Thread(target=self.heartbeat, args=(job, stop), daemon=True)
        heart.start()
        attempt_span = None
        try:
            attempt_span = self.db.event(
                ctx,
                "worker.attempt",
                "started",
                {"run_id": job["id"], "attempt": job["attempt"]},
            )
            ctx.parent_span_id = attempt_span
            if job["kind"] == "translation":
                from workers.translation_runner import run as translate

                translate(self, job, ctx)
                return True
            if job["kind"] == "inspection":
                ctx.require("dataset:write")
                inspection = inspect_dataset(ctx, job["dataset_id"])
                self.check_lease(job["id"], job["attempt"])
                with self.db.connect() as c:
                    c.execute(
                        "UPDATE jobs SET status=?,result_ref=?,ended=? WHERE id=? AND worker_id=? AND attempt=? AND status='running'",
                        (
                            "completed" if inspection["passed"] else "blocked",
                            inspection["id"],
                            time.time(),
                            job["id"],
                            self.worker_id,
                            job["attempt"],
                        ),
                    )
                self.db.event(
                    ctx,
                    "worker.attempt",
                    "finished",
                    {
                        "run_id": job["id"],
                        "kind": "inspection",
                        "passed": inspection["passed"],
                    },
                    attempt_span,
                )
                return True
            ctx.require("run:write")
            plan = ctx.object("plan", job["plan_id"])
            if plan["runtime_hash"] != runtime_fingerprint():
                raise DomainError(
                    "RUNTIME_CHANGED", "算法或数值依赖已更新，请创建新版方案重新计算。"
                )
            dataset = ctx.object("dataset", plan["dataset_id"])
            if plan["models"] != ["statistical"]:
                from workers.multimodel_runner import run

                run(self, job, ctx, plan)
                return True
            checkpoint = (
                json.loads(job["checkpoint"])
                if job["checkpoint"]
                else {"results": [], "plan_hash": plan["plan_hash"]}
            )
            if checkpoint["plan_hash"] != plan["plan_hash"]:
                raise ValueError("CHECKPOINT_PLAN_MISMATCH")
            results = checkpoint["results"]
            for i, record in enumerate(dataset["records"]):
                self.check_lease(job["id"], job["attempt"])
                ctx.require("run:write")
                for kind in ["sc", "fc"]:
                    if (
                        file_hash(self.db.root / record[kind + "_path"])
                        != record[kind + "_hash"]
                    ):
                        raise ValueError("INPUT_CHANGED")
                if i < len(results):
                    continue
                sc = np.load(self.db.root / record["sc_path"], allow_pickle=False)
                fc = np.load(self.db.root / record["fc_path"], allow_pickle=False)
                pre_span = self.db.event(
                    ctx,
                    "preprocessing",
                    "started",
                    {
                        "run_id": job["id"],
                        "subject_id": record["subject_id"],
                        "parameters": plan["parameters"],
                    },
                )
                sc, fc = preprocess(sc, fc, plan["parameters"])
                self.db.event(
                    ctx,
                    "preprocessing",
                    "finished",
                    {
                        "run_id": job["id"],
                        "negative_fc_after": int((fc < 0).sum()),
                        "sc_symmetrization": plan["parameters"].get(
                            "sc_symmetrization", "legacy_none"
                        ),
                        "sc_max_asymmetry_after": float(np.max(np.abs(sc - sc.T))),
                        "nonfinite_count": int(
                            (~np.isfinite(sc)).sum() + (~np.isfinite(fc)).sum()
                        ),
                    },
                    pre_span,
                )
                span = self.db.event(
                    ctx,
                    "model.statistical",
                    "started",
                    {
                        "run_id": job["id"],
                        "subject_id": record["subject_id"],
                        "attempt": job["attempt"],
                    },
                )
                result = calculate(
                    sc, fc, plan["parameters"], dataset["atlas"], prepared=True
                )
                result.update(
                    subject_id=record["subject_id"],
                    session_id=record["session_id"],
                    run_label=record["run_label"],
                )
                results.append(result)
                self.check_lease(job["id"], job["attempt"])
                with self.db.connect() as c:
                    c.execute(
                        "UPDATE jobs SET checkpoint=? WHERE id=? AND worker_id=? AND attempt=?",
                        (
                            canonical(
                                {"results": results, "plan_hash": plan["plan_hash"]}
                            ),
                            job["id"],
                            self.worker_id,
                            job["attempt"],
                        ),
                    )
                self.db.event(
                    ctx,
                    "model.statistical",
                    "finished",
                    {
                        "run_id": job["id"],
                        "subject_id": record["subject_id"],
                        "valid_nodes": result["global"]["n_valid_nodes"],
                    },
                    span,
                )
            self.check_lease(job["id"], job["attempt"])
            output_span = self.db.event(
                ctx, "output.qc", "started", {"run_id": job["id"]}
            )
            validate_statistical_output(results, dataset, plan["parameters"])
            self.db.event(
                ctx, "output.qc", "finished", {"run_id": job["id"]}, output_span
            )
            accepted = all(
                r["global"]["accepted"]
                and all(n["accepted"] for n in r["networks"].values())
                for r in results
            )
            folder = (
                self.db.root
                / "artifacts"
                / ctx.project_id
                / job["id"]
                / str(job["attempt"])
            )
            folder.mkdir(parents=True, exist_ok=True)
            export_span = self.db.event(
                ctx, "aggregation.export", "started", {"run_id": job["id"]}
            )
            completed_at = time.time()
            completed_iso = datetime.fromtimestamp(
                completed_at, timezone.utc
            ).isoformat()
            for level in ["subject_sfc", "global", "networks", "nodes"]:
                rows = []
                for r, source_record in zip(results, dataset["records"]):
                    base = {k: r[k] for k in ["subject_id", "session_id", "run_label"]}
                    base.update(
                        analysis_id=session["display_id"] if session else job["id"],
                        model_id="statistical",
                        metric="signed_spearman_rho",
                        plan_hash=plan["plan_hash"],
                        run_id=job["id"],
                        dataset_id=dataset["id"],
                        model_version=plan["adapter_version"],
                        completed_at=completed_iso,
                        sc_filename=source_record.get("sc_filename", ""),
                        fc_filename=source_record.get("fc_filename", ""),
                    )
                    if level == "subject_sfc":
                        rows.append(
                            dict(
                                base,
                                whole_brain_sfc=r["global"]["value"],
                                n_valid_nodes=r["global"]["n_valid_nodes"],
                                n_total_nodes=r["global"]["n_total_nodes"],
                                coverage=r["global"]["coverage"],
                                accepted=r["global"]["accepted"],
                            )
                        )
                    elif level == "global":
                        rows.append(dict(base, **r["global"]))
                    elif level == "nodes":
                        rows.extend(dict(base, **n) for n in r["nodes"])
                    else:
                        rows.extend(
                            dict(base, network_id=k, **v)
                            for k, v in r["networks"].items()
                        )
                path = folder / (level + ".csv")
                with path.open("w", newline="", encoding="utf-8-sig") as f:
                    safe = [
                        {
                            k: (
                                "'" + v
                                if isinstance(v, str)
                                and v.lstrip().startswith(("=", "+", "-", "@"))
                                else v
                            )
                            for k, v in row.items()
                        }
                        for row in rows
                    ]
                    w = csv.DictWriter(f, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(safe)
            artifact_data = {
                "analysis_id": session["display_id"] if session else job["id"],
                "run_id": job["id"],
                "plan_hash": plan["plan_hash"],
                "results": results,
                "files": {
                    p.name: {
                        "path": str(p.relative_to(self.db.root)),
                        "sha256": file_hash(p),
                    }
                    for p in folder.glob("*.csv")
                },
                "adapter_version": plan["adapter_version"],
                "completed_at": completed_at,
                "status": "completed" if accepted else "partial",
            }
            with self.db.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                row = c.execute(
                    "SELECT * FROM jobs WHERE id=?", (job["id"],)
                ).fetchone()
                if (
                    row["worker_id"] != self.worker_id
                    or row["attempt"] != job["attempt"]
                    or row["status"] != "running"
                ):
                    c.rollback()
                    raise DomainError(
                        "LEASE_LOST", "发布前任务状态变化，拒绝旧attempt结果。"
                    )
                artifact = self.db.put(
                    "result", ctx.project_id, artifact_data, connection=c
                )
                c.execute(
                    "UPDATE jobs SET status=?,result_ref=?,ended=? WHERE id=?",
                    (artifact_data["status"], artifact["id"], completed_at, job["id"]),
                )
                c.commit()
            self.db.event(
                ctx,
                "aggregation.export",
                "finished",
                {"run_id": job["id"], "result_ref": artifact["id"]},
                export_span,
            )
            self.db.event(
                ctx,
                "worker.attempt",
                "finished",
                {
                    "run_id": job["id"],
                    "status": artifact_data["status"],
                    "attempt": job["attempt"],
                },
                attempt_span,
            )
        except Exception as exc:
            code = getattr(
                exc, "code", str(exc) if str(exc).isupper() else "COMPUTE_FAILED"
            )
            with self.db.connect() as c:
                c.execute(
                    "UPDATE jobs SET status=?,ended=?,error=? WHERE id=? AND worker_id=? AND attempt=? AND status IN ('running','cancel_requested')",
                    (
                        "cancelled" if code == "CANCELLED" else "failed",
                        time.time(),
                        canonical(
                            {
                                "code": code,
                                "exception": type(exc).__name__,
                                "message": str(exc),
                            }
                        ),
                        job["id"],
                        self.worker_id,
                        job["attempt"],
                    ),
                )
            self.db.event(
                ctx,
                "worker.attempt",
                "failed",
                {"run_id": job["id"], "code": code, "attempt": job["attempt"]},
                attempt_span,
            )
        finally:
            stop.set()
            heart.join(timeout=2)
            from workers.workflow_continuation import resume

            resume(self.db)
        return True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", default=".data")
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    worker = Worker(Database(args.data_dir))
    if args.once:
        worker.run_one()
    else:
        while True:
            if not worker.run_one():
                time.sleep(0.5)
