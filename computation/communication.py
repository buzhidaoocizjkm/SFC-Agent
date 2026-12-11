"""34-feature original communication/PCA/OLS pipeline, with explicit XYZ.

Shortest-path bookkeeping uses bctpy 0.6.1. Local matching and transitivity
are direct ports of the uploaded MATLAB: that bctpy release has a matching
index multiplication discrepancy and debug printing, so neither is reused.
"""

import numpy as np
from scipy.linalg import expm
from scipy.spatial.distance import pdist, squareform
from scipy.stats import zscore
from scipy.sparse.csgraph import connected_components
import bct
from computation.aggregation import prepare, aggregate_nodes


def matching_index(w):
    n = len(w)
    out = np.zeros_like(w, dtype=float)
    off = ~np.eye(n, dtype=bool)
    for i in range(n):
        use = np.logical_or(w[i], w)
        use[:, i] = False
        use &= off
        a = use * w[i]
        b = use * w
        denominator = (a + b).sum(1)
        out[:, i] = np.divide(
            2 * np.logical_and(a, b).sum(1),
            denominator,
            out=np.zeros(n),
            where=denominator > 0,
        )
    np.fill_diagonal(out, 0)
    return out


def path_predictors(w, transform=None):
    lengths, hops, pmat = bct.distance_wei_floyd(w, transform)
    n = len(w)
    si = np.full((n, n), np.inf)
    pt = np.zeros((n, n))
    sums = w.sum(1)
    transition = np.divide(
        w, sums[:, None], out=np.zeros_like(w), where=sums[:, None] > 0
    )
    m = np.zeros((n, n))
    for i in range(n - 1):
        common = (w[i] != 0) & (w != 0)
        common[:, i] = False
        common[np.arange(n), np.arange(n)] = False
        numerator = (common * (w[i] + w)).sum(1)
        denominator = sums[i] + sums - w[i, :] - w[:, i]
        m[i, i + 1 :] = np.divide(
            numerator[i + 1 :],
            denominator[i + 1 :],
            out=np.full(n - i - 1, np.nan),
            where=denominator[i + 1 :] > 0,
        )
    m += m.T
    for i in range(n - 1):
        for j in range(i + 1, n):
            path = bct.retrieve_shortest_path(i, j, hops, pmat)
            if len(path) < 2:
                pt[i, j] = pt[j, i] = np.nan
                continue
            path = np.asarray(path, dtype=int).reshape(-1)
            with np.errstate(divide="ignore", invalid="ignore"):
                si[i, j] = -np.log2(np.prod(transition[path[:-1], path[1:]]))
                si[j, i] = -np.log2(np.prod(transition[path[1:], path[:-1]]))
            k = len(path)
            pt[i, j] = pt[j, i] = float(
                m[np.ix_(path, path)][np.triu_indices(k, 1)].sum() * 2 / (k * (k - 1))
            )
    np.fill_diagonal(si, np.nan)
    return lengths, si, pt


def mfpt(w):
    if connected_components(w, directed=False)[0] != 1 or np.any(w.sum(1) == 0):
        return np.full_like(w, np.nan)
    p = w / w.sum(1)[:, None]
    stationary = w.sum(1) / w.sum()
    z = np.linalg.inv(np.eye(len(w)) - p + np.tile(stationary, (len(w), 1)))
    return (np.diag(z)[None, :] - z) / stationary[None, :]


def navigation(w, d):
    n = len(w)
    hops = np.full_like(w, np.inf)
    distance = hops.copy()
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            current = i
            last = i
            count = 0
            length = 0.0
            while current != j:
                neighbours = np.flatnonzero(w[current] != 0)
                if not len(neighbours):
                    break
                nxt = int(neighbours[np.argmin(d[j, neighbours])])
                if nxt == last or count > n:
                    break
                length += d[current, nxt]
                last, current = current, nxt
                count += 1
            if current == j:
                hops[i, j] = count
                distance[i, j] = length
    return hops, distance


def predictors(w, xyz, params):
    n = len(w)
    xyz = np.asarray(xyz, dtype=float)
    if xyz.shape != (n, 3) or not np.isfinite(xyz).all():
        raise ValueError("XYZ_SHAPE_OR_NONFINITE")
    d = squareform(pdist(xyz))
    binary = (w > 0).astype(float)
    if np.any(d[np.triu_indices(n, 1)] <= 0):
        raise ValueError("DUPLICATE_XYZ")
    s = w.sum(0)
    inv = np.divide(1, np.sqrt(s), out=np.zeros(n), where=s > 0)
    gwei = expm(inv[:, None] * w * inv[None, :])
    np.fill_diagonal(gwei, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        coswei = 1 - squareform(pdist(w, "cosine"))
        cosbin = 1 - squareform(pdist(binary, "cosine"))
        mpwei = zscore(mfpt(w), axis=0, ddof=1)
        mpbin = zscore(mfpt(binary), axis=0, ddof=1)
    plwei = []
    siwei = []
    ptwei = []
    for gamma in params["gammas"]:
        length = np.divide(1, w**gamma, out=np.full_like(w, np.inf), where=w > 0)
        pl = bct.distance_wei_floyd(length)[0]
        length[~np.isfinite(length)] = 0
        _, si, pt = path_predictors(length)
        plwei.append(pl)
        siwei.append(si)
        ptwei.append(pt)
    plbin, sibin, ptbin = path_predictors(binary, "inv")

    def flow(a, t):
        strength = a.sum(0)
        if np.any(strength <= 0):
            return np.full_like(a, np.nan)
        lap = np.eye(n) - a / strength[None, :]
        v = expm(-t * lap) * strength[None, :]
        return (v + v.T) / 2

    navh, navd = navigation(w, d)
    matrices = [
        d,
        plbin,
        *plwei,
        gwei,
        expm(binary),
        coswei,
        cosbin,
        sibin,
        *siwei,
        ptbin,
        *ptwei,
        matching_index(w),
        matching_index(binary),
        navh,
        navd,
        mpwei,
        mpbin,
        *(flow(binary, t) for t in params["markov_times"]),
        *(flow(w, t) for t in params["markov_times"]),
    ]
    names = [
        "euclidean_distance",
        "PL_binary",
        *("PL_weighted_" + str(g) for g in params["gammas"]),
        "communicability_weighted",
        "communicability_binary",
        "cosine_weighted",
        "cosine_binary",
        "SI_binary",
        *("SI_weighted_" + str(g) for g in params["gammas"]),
        "PT_binary",
        *("PT_weighted_" + str(g) for g in params["gammas"]),
        "matching_weighted",
        "matching_binary",
        "navigation_hops",
        "navigation_distance",
        "MFPT_weighted_z",
        "MFPT_binary_z",
        *("flow_binary_" + str(t) for t in params["markov_times"]),
        *("flow_weighted_" + str(t) for t in params["markov_times"]),
    ]
    return np.stack(matrices, axis=2), names


def calculate(sc, fc, params, atlas, common, xyz):
    sc, fc = prepare(sc, fc, params)
    n = len(sc)
    mats, names = predictors(sc, xyz, params)
    values = []
    reasons = []
    pairs = []
    audits = []
    for i in range(n):
        mask = np.arange(n) != i
        y = fc[mask, i]
        x = mats[mask, i, :]
        features = np.mean(np.isfinite(x), axis=0) >= params["min_feature_coverage"]
        x = x[:, features]
        feature_ids = np.flatnonzero(features)
        valid = np.isfinite(x).all(1) & np.isfinite(y)
        x = x[valid]
        y = y[valid]
        reason = None
        if len(y) < params["min_complete_pairs"]:
            reason = "TOO_FEW_COMPLETE_PAIRS"
        sd = x.std(0, ddof=1) if len(x) > 1 else np.zeros(x.shape[1])
        variable = np.isfinite(sd) & (sd > 1e-12)
        x = x[:, variable]
        feature_ids = feature_ids[variable]
        if x.shape[1] < params["n_pcs"]:
            reason = reason or "TOO_FEW_VARIABLE_FEATURES"
        if len(y) < 2 or np.std(y, ddof=1) <= 1e-12:
            reason = reason or "FC_CONSTANT"
        rank = 0
        value = None
        if not reason:
            x = (x - x.mean(0)) / sd[variable]
            y = (y - y.mean()) / y.std(ddof=1)
            u, s, _ = np.linalg.svd(x, full_matrices=False)
            latent = s * s / (len(x) - 1)
            rank = int(np.sum(latent > max(x.shape) * np.spacing(latent.max())))
            if rank < params["n_pcs"]:
                reason = "PCA_EFFECTIVE_RANK_TOO_LOW"
            else:
                design = np.column_stack(
                    [np.ones(len(y)), u[:, : params["n_pcs"]] * s[: params["n_pcs"]]]
                )
                if np.linalg.matrix_rank(design) >= len(y):
                    reason = "NO_RESIDUAL_DF"
                else:
                    prediction = design @ np.linalg.lstsq(design, y, rcond=None)[0]
                    value = float(
                        1 - np.sum((y - prediction) ** 2) / np.sum((y - y.mean()) ** 2)
                    )
                    if not -1e-9 <= value <= 1 + 1e-9:
                        raise ValueError("COMMUNICATION_R2_RANGE")
                    value = max(0.0, value)
        values.append(value)
        reasons.append(reason)
        pairs.append(len(y))
        audits.append(
            {
                "roi_id": atlas[i]["roi_id"],
                "feature_indices": feature_ids.tolist(),
                "complete_pair_indices_1based": (
                    np.flatnonzero(mask)[valid] + 1
                ).tolist(),
                "effective_rank": rank,
            }
        )
    out = aggregate_nodes(
        values, atlas, common, "communication_pca_in_sample_r2", reasons, pairs
    )
    out["diagnostics"] = {
        "feature_names": names,
        "feature_count": len(names),
        "nodes": audits,
        "in_sample": True,
        "coordinate_requirement": "explicit_roi_id_XYZ_in_mm_not_RGB",
    }
    return out
