import numpy as np
from scipy.stats import spearmanr


def preprocess(sc, fc, params):
    sc, fc = sc.copy(), fc.copy()
    if not np.isfinite(sc).all() or not np.isfinite(fc).all():
        raise ValueError("NONFINITE_INPUT")
    np.fill_diagonal(sc, 0)
    np.fill_diagonal(fc, 0)
    fc[fc < 0] = 0
    if params.get("sc_symmetrization", "mean") == "mean":
        with np.errstate(over="raise", invalid="raise"):
            sc = (sc + sc.T) / 2.0
    sc[sc < params["sc_threshold"]] = 0
    if params["sc_normalization"] == "max":
        if sc.max() <= 0:
            raise ValueError("SC_NO_POSITIVE_EDGES")
        sc /= sc.max()
    return sc, fc


def calculate(sc, fc, params, atlas, prepared=False):
    if not prepared:
        sc, fc = preprocess(sc, fc, params)
    if params["vector_axis"] == "column":
        sc, fc = sc.T, fc.T
    nodes = []
    for i, (s, f) in enumerate(zip(sc, fc)):
        mask = np.arange(len(s)) != i
        if not params["retain_zero_sc_edges"]:
            mask &= s > 0
        s, f = s[mask], f[mask]
        reason = None
        if len(s) < 2:
            reason = "NODE_TOO_FEW_PAIRS"
        elif np.all(s == s[0]):
            reason = "NODE_SC_CONSTANT"
        elif np.all(f == f[0]):
            reason = "NODE_FC_CONSTANT_AFTER_CLIP"
        value = None if reason else float(spearmanr(s, f).statistic)
        if value is not None and not np.isfinite(value):
            raise ValueError("UNEXPLAINED_NODE_NAN")
        nodes.append(
            {
                "roi_id": atlas[i]["roi_id"],
                "network_id": atlas[i]["network_id"],
                "value": value,
                "valid": value is not None,
                "missing_reason": reason,
                "n_pairs": int(len(s)),
            }
        )

    def aggregate(items, minimum):
        valid = [n["value"] for n in items if n["valid"]]
        coverage = len(valid) / len(items)
        accepted = bool(valid) and coverage >= minimum
        return {
            "value": float(np.mean(valid)) if accepted else None,
            "n_valid_nodes": len(valid),
            "n_total_nodes": len(items),
            "coverage": coverage,
            "accepted": accepted,
            "missing_reason": None if accepted else "INSUFFICIENT_VALID_NODE_COVERAGE",
        }

    return {
        "metric": "signed_spearman_rho",
        "nodes": nodes,
        "global": aggregate(nodes, params["min_global_valid_fraction"]),
        "networks": {
            net: aggregate(
                [n for n in nodes if n["network_id"] == net],
                params["min_network_valid_fraction"],
            )
            for net in dict.fromkeys(n["network_id"] for n in nodes)
        },
        "preprocessing": {
            "negative_fc": "zero",
            "diagonal": "exclude",
            "sc_symmetrization": params.get("sc_symmetrization", "mean"),
            "parameters": params,
        },
    }
