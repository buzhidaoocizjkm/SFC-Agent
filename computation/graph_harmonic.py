"""Original combinatorial-Laplacian low-mode regression, headless Python port."""

import numpy as np
from scipy.linalg import eigh
from computation.aggregation import prepare, aggregate_nodes


def calculate(sc, fc, params, atlas, common):
    sc, fc = prepare(sc, fc, params)
    n = len(sc)
    end = params["low_mode_end"]
    if end >= n - 1:
        raise ValueError("HARMONIC_TOO_MANY_MODES")
    lap = np.diag(sc.sum(axis=1)) - sc
    eigenvalues, eigenvectors = eigh(lap)
    if eigenvalues[-1] <= 0:
        raise ValueError("EMPTY_SC")
    # Multiplying L by a positive scalar does not alter these eigenspaces.
    if np.isclose(eigenvalues[end - 1], eigenvalues[end], rtol=1e-10, atol=1e-12):
        raise ValueError("HARMONIC_CUTOFF_SPLITS_DEGENERATE_EIGENSPACE")
    x = eigenvectors[:, 1:end]
    x = (x - x.mean(0)) / x.std(0, ddof=1)
    values = []
    reasons = []
    ranks = []
    for i in range(n):
        mask = np.arange(n) != i
        y = fc[mask, i]
        design = np.column_stack([np.ones(n - 1), x[mask]])
        rank = np.linalg.matrix_rank(design)
        ranks.append(int(rank))
        if np.ptp(y) <= 1e-12 or rank >= len(y):
            values.append(None)
            reasons.append("FC_CONSTANT_OR_NO_RESIDUAL_DF")
            continue
        predicted = design @ np.linalg.lstsq(design, y, rcond=None)[0]
        r2 = 1 - np.sum((y - predicted) ** 2) / np.sum((y - y.mean()) ** 2)
        if not -1e-9 <= r2 <= 1 + 1e-9:
            raise ValueError("HARMONIC_R2_RANGE")
        values.append(
            float(np.sqrt(max(0, r2)))
            if params["metric"] == "low_sqrt_r2"
            else float(max(0, r2))
        )
        reasons.append(None)
    out = aggregate_nodes(
        values, atlas, common, "harmonic_" + params["metric"], reasons
    )
    out["diagnostics"] = {
        "mode_indices_1based": list(range(2, end + 1)),
        "design_ranks": ranks,
        "in_sample": True,
    }
    return out
