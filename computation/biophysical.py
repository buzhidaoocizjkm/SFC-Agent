"""Seeded original FastDMF core + explicitly versioned Python fit protocol.

The optimiser is native GP expected improvement, not MATLAB bayesopt. The
loss is Gaussian-window population SSIM on consistently prepared FC. Both
are labelled and frozen in the plan; they are not called bitwise MATLAB parity.
"""

import json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
from scipy.signal import butter, lfilter
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr
from scipy.linalg import cho_factor, cho_solve
from computation.aggregation import prepare
from services.security import DomainError


def ssim(a, b, window=11, sigma=1.5):
    if a.shape != b.shape or min(a.shape) < window:
        raise ValueError("SSIM_WINDOW_EXCEEDS_N")
    radius = (window - 1) // 2

    def blur(x):
        return gaussian_filter(x, sigma=sigma, radius=radius, mode="reflect")

    ma, mb = blur(a), blur(b)
    va = blur(a * a) - ma * ma
    vb = blur(b * b) - mb * mb
    cov = blur(a * b) - ma * mb
    score = ((2 * ma * mb + 0.01**2) * (2 * cov + 0.03**2)) / (
        (ma * ma + mb * mb + 0.01**2) * (va + vb + 0.03**2)
    )
    return float(score[radius:-radius, radius:-radius].mean())


def normalise(x):
    extent = np.ptp(x)
    if not np.isfinite(x).all() or extent <= 1e-12:
        raise ValueError("FC_CONSTANT_OR_NONFINITE")
    return (x - x.min()) / extent


def next_g(trials, params):
    grid = np.linspace(params["g_min"], params["g_max"], 1001)
    used = np.array([t["g"] for t in trials])
    available = (
        np.min(abs(grid[:, None] - used[None, :]), axis=1) > 1e-8
        if len(used)
        else np.ones(len(grid), bool)
    )
    candidates = grid[available]
    if params["search"] == "grid":
        sequence = np.linspace(params["g_min"], params["g_max"], params["evaluations"])
        return float(sequence[len(trials)])
    if len(trials) < 3:
        return float(
            [params["g_min"], params["g_max"], (params["g_min"] + params["g_max"]) / 2][
                len(trials)
            ]
        )
    valid = [t for t in trials if t["status"] == "completed"]
    if len(valid) < 2:
        return float(candidates[len(candidates) // 2])
    x = np.array([t["g"] for t in valid])
    y = np.array([t["mean_loss"] for t in valid])
    center = y.mean()
    scale = max(y.std(), 1e-4)
    y = (y - center) / scale
    length = (params["g_max"] - params["g_min"]) / 5

    def kernel(a, b):
        r = np.sqrt(5) * abs(a[:, None] - b[None, :]) / length
        return (1 + r + r * r / 3) * np.exp(-r)

    factor = cho_factor(kernel(x, x) + np.eye(len(x)) * 1e-5)
    k = kernel(candidates, x)
    mean = k @ cho_solve(factor, y)
    std = np.sqrt(np.maximum(1 - np.sum(k * cho_solve(factor, k.T).T, axis=1), 1e-12))
    delta = y.min() - mean - 0.01
    z = delta / std
    improvement = delta * ndtr(z) + std * np.exp(-0.5 * z * z) / np.sqrt(2 * np.pi)
    return float(candidates[np.argmax(improvement)])


def simulate_trial(sc, params, g, seed, folder, check_cancel):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "sc.npy", sc, allow_pickle=False)
    config = {k: params[k] for k in ["tr", "nb_steps", "batch_size"]} | {
        "g": g,
        "seed": seed,
    }
    path = folder / "trial.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    root = Path(__file__).resolve().parents[1]
    with (folder / "process.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen(
            [sys.executable, "-m", "computation.native_trial", str(path.resolve())],
            cwd=root,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + params["trial_timeout_seconds"]
        try:
            while child.poll() is None:
                check_cancel()
                if time.monotonic() > deadline:
                    raise DomainError(
                        "BIO_TRIAL_TIMEOUT", "FastDMF单次仿真达到时限。", 504
                    )
                time.sleep(0.05)
            if child.returncode:
                raise ValueError("FASTDMF_PROCESS_FAILED")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=3)
    return np.load(folder / "bold.npy", allow_pickle=False)


def calculate(
    sc,
    fc,
    params,
    atlas,
    common,
    folder,
    fc_representation,
    artifact_root=None,
    retry_failed=False,
    check_cancel=lambda: None,
    on_trial=lambda x: None,
):
    if params["tr"] is None:
        raise ValueError("BIO_TR_REQUIRED")
    if fc_representation == "fisher_z":
        fc = np.tanh(fc)
    sc, emp = prepare(sc, fc, params)
    emp = normalise(emp)
    coefficients = butter(
        2,
        [params["filter_low"], params["filter_high"]],
        btype="bandpass",
        fs=1 / params["tr"],
    )
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "empirical_fit_fc.npy", emp, allow_pickle=False)
    path = folder / "trials.json"
    trials = []
    if path.exists():
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("parameters") != params:
            raise ValueError("BIO_CHECKPOINT_PARAMETERS_CHANGED")
        trials = value["trials"]
    for index in range(params["evaluations"]):
        check_cancel()
        if index < len(trials):
            if trials[index]["status"] == "completed" or not retry_failed:
                continue
            g = trials[index]["g"]
        else:
            g = next_g(trials, params)
        replicates = []
        for replicate in range(params["replicates"]):
            check_cancel()
            seed = (params["seed"] + index * 100003 + replicate) % 2147483647
            trial = {"seed": seed, "g": g, "replicate": replicate, "status": "failed"}
            started = time.monotonic()
            on_trial(dict(trial, status="started"))
            try:
                sub = folder / (f"g{index:03d}_rep{replicate:02d}")
                sub.mkdir(parents=True, exist_ok=True)
                bold = simulate_trial(sc, params, g, seed, sub, check_cancel)
                bold = lfilter(*coefficients, bold, axis=1)
                discard = params["discard_frames"]
                if discard:
                    bold = bold[:, discard:-discard]
                if (
                    bold.shape[1] < 20
                    or not np.isfinite(bold).all()
                    or np.any(np.std(bold, axis=1) <= 1e-12)
                ):
                    raise ValueError("BOLD_INSUFFICIENT_OR_CONSTANT")
                sim = np.corrcoef(bold)
                sim = (sim + sim.T) / 2
                np.fill_diagonal(sim, 0)
                sim[sim < 0] = 0
                loss = 1 - ssim(
                    normalise(sim), emp, params["ssim_window"], params["ssim_sigma"]
                )
                if not np.isfinite(loss) or not -1e-8 <= loss <= 2 + 1e-8:
                    raise ValueError("INVALID_FIT_LOSS")
                np.save(sub / "simulated_fc.npy", sim, allow_pickle=False)
                np.save(sub / "filtered_bold.npy", bold, allow_pickle=False)
                np.save(
                    sub / "fit_fc_normalized.npy", normalise(sim), allow_pickle=False
                )
                trial.update(
                    status="completed",
                    loss=float(loss),
                    artifact_directory=(
                        str(sub.relative_to(artifact_root))
                        if artifact_root
                        else str(sub)
                    ),
                    frames=int(bold.shape[1]),
                )
            except Exception as exc:
                if isinstance(exc, DomainError) and exc.code in [
                    "CANCELLED",
                    "LEASE_LOST",
                    "FORBIDDEN",
                ]:
                    raise
                trial["error"] = {
                    "code": getattr(exc, "code", type(exc).__name__),
                    "message": str(exc),
                }
            trial["duration_ms"] = (time.monotonic() - started) * 1000
            replicates.append(trial)
            on_trial(trial)
        losses = [r["loss"] for r in replicates if r["status"] == "completed"]
        candidate = {
            "g": g,
            "replicates": replicates,
            "status": "completed" if len(losses) == params["replicates"] else "failed",
            "mean_loss": (
                float(np.mean(losses)) if len(losses) == params["replicates"] else None
            ),
        }
        if index < len(trials):
            trials[index] = candidate
        else:
            trials.append(candidate)
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(
                {"parameters": params, "trials": trials}, ensure_ascii=False, indent=2
            ),
            encoding="utf-8",
        )
        os.replace(temp, path)
    valid = [t for t in trials if t["status"] == "completed"]
    if not valid:
        raise DomainError(
            "BIO_ALL_TRIALS_FAILED",
            "全部仿真试验失败；未产生bestG。请查看逐trial日志。",
            422,
            {"trials_file": str(path)},
        )
    best = min(valid, key=lambda t: t["mean_loss"])
    return {
        "metric": "fastdmf_ssim_fit_v1",
        "best_g": best["g"],
        "best_loss": best["mean_loss"],
        "valid_candidates": len(valid),
        "trials": trials,
        "protocol": {
            "native_core": "original_FastDMF_CPP",
            "physiology": "DefaultParams_frozen_v1",
            "optimizer": (
                "native_gp_ei_v1" if params["search"] == "bayesian_ei" else "grid_v1"
            ),
            "ssim": "gaussian_population_valid_window_v1",
            "empirical_fc_conversion": (
                "tanh_fisher_z" if fc_representation == "fisher_z" else "identity_r"
            ),
            "negative_fc": "zero_both",
            "diagonal": "zero_both",
            "normalization": "independent_minmax",
            "seed_scope": "C++explicit_seed_same_platform_build",
        },
        "best_replicate_directories": [
            r["artifact_directory"] for r in best["replicates"]
        ],
    }
