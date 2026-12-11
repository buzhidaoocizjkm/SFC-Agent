"""Two-layer neighbourhood overlap; fixes negative-edge and isolated-node bugs."""

import numpy as np
from computation.aggregation import prepare, aggregate_nodes


def calculate(sc, fc, params, atlas, common):
    sc, fc = prepare(sc, fc, params)
    a = sc > 0
    b = fc > params["fc_threshold"]
    np.fill_diagonal(a, False)
    np.fill_diagonal(b, False)
    da = a.sum(1)
    db = b.sum(1)
    both = (a & b).sum(1)
    denominator = np.sqrt(da * db)
    values = [
        float(both[i] / denominator[i]) if denominator[i] > 0 else None
        for i in range(len(a))
    ]
    out = aggregate_nodes(
        values,
        atlas,
        common,
        "two_layer_topological_overlap",
        ["ISOLATED_IN_SC_OR_FC"] * len(a),
    )
    out["diagnostics"] = {
        "sc_degrees": da.tolist(),
        "fc_degrees": db.tolist(),
        "common_neighbours": both.tolist(),
        "isolated_nodes_1based": (np.flatnonzero(denominator == 0) + 1).tolist(),
    }
    return out
