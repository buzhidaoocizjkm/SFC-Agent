import numpy as np


def aggregate_nodes(values, atlas, common, metric, reasons=None, n_pairs=None):
    reasons = reasons or [None] * len(values)
    nodes = []
    for i, (v, a) in enumerate(zip(values, atlas)):
        valid = v is not None and bool(np.isfinite(v))
        nodes.append(
            dict(
                roi_id=a["roi_id"],
                network_id=a["network_id"],
                value=float(v) if valid else None,
                valid=valid,
                missing_reason=None if valid else reasons[i] or "MODEL_UNDEFINED",
                n_pairs=int(n_pairs[i]) if n_pairs is not None else len(values) - 1,
            )
        )

    def mean(items, minimum):
        valid = [n["value"] for n in items if n["valid"]]
        coverage = len(valid) / len(items)
        accepted = bool(valid) and coverage >= minimum
        return dict(
            value=float(np.mean(valid)) if accepted else None,
            n_total_nodes=len(items),
            n_valid_nodes=len(valid),
            coverage=coverage,
            accepted=accepted,
            missing_reason=None if accepted else "INSUFFICIENT_VALID_NODE_COVERAGE",
        )

    return dict(metric=metric, nodes=nodes) | {
        "global": mean(nodes, common["min_global_valid_fraction"]),
        "networks": {
            net: mean(
                [n for n in nodes if n["network_id"] == net],
                common["min_network_valid_fraction"],
            )
            for net in dict.fromkeys(a["network_id"] for a in atlas)
        },
    }


def prepare(sc, fc, params):
    sc = np.asarray(sc, dtype=float).copy()
    fc = np.asarray(fc, dtype=float).copy()
    if not np.isfinite(sc).all() or not np.isfinite(fc).all():
        raise ValueError("NONFINITE_INPUT")
    sc = (sc + sc.T) / 2.0
    fc = (fc + fc.T) / 2.0
    np.fill_diagonal(sc, 0)
    np.fill_diagonal(fc, 0)
    fc[fc < 0] = 0
    sc[sc < params.get("sc_threshold", 0)] = 0
    if params.get("sc_normalization") == "max":
        if sc.max() <= 0:
            raise ValueError("EMPTY_SC")
        sc /= sc.max()
    return sc, fc
