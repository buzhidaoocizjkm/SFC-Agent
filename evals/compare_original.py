"""Compare the new adapter to the two reviewed functions from the uploaded script.
Only the pure function definitions are compiled; the original file's main body is never executed.
"""

import ast
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.stats import pearsonr, spearmanr
from computation.statistical import calculate, preprocess
from ui.parsing import parse_atlas


def original_functions():
    path = Path(__file__).resolve().parents[1] / "reference/statistical_original.py.txt"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    names = {"preprocess_sc_fc", "compute_coupling_for_subject"}
    selected = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names
    ]
    assert len(selected) == 2
    scope = {"np": np, "pearsonr": pearsonr, "spearmanr": spearmanr}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), scope)
    return scope, path


def compare():
    root = Path(__file__).resolve().parents[1]
    sample = root / "examples/real_pair"
    sc = np.loadtxt(sample / "SC/sub-a005.txt")
    fc = np.loadtxt(sample / "FC/sub-a005.txt")
    atlas = parse_atlas(
        (sample / "Schaefer2018_400Parcels_7Networks_order.txt").read_bytes()
    )
    scope, path = original_functions()
    original_sc, original_fc = scope["preprocess_sc_fc"](sc, fc)
    expected = scope["compute_coupling_for_subject"](original_sc, original_fc)
    params = {
        "sc_symmetrization": "mean",
        "vector_axis": "column",
        "retain_zero_sc_edges": True,
        "sc_threshold": 0.0,
        "sc_normalization": "none",
        "min_global_valid_fraction": 1.0,
        "min_network_valid_fraction": 1.0,
    }
    actual = calculate(sc, fc, params, atlas)
    nodes = np.array(
        [n["value"] if n["value"] is not None else np.nan for n in actual["nodes"]]
    )
    assert np.allclose(nodes, expected, rtol=1e-12, atol=1e-12, equal_nan=True)
    expected_global = float(np.nanmean(expected))
    assert abs(expected_global - actual["global"]["value"]) < 1e-12
    network_error = {}
    for network in actual["networks"]:
        indices = [i for i, a in enumerate(atlas) if a["network_id"] == network]
        reference = float(np.nanmean(expected[indices]))
        network_error[network] = abs(reference - actual["networks"][network]["value"])
        assert network_error[network] < 1e-12
    normalized = calculate(sc, fc, dict(params, sc_normalization="max"), atlas)
    norm_error = float(
        np.nanmax(np.abs(np.array([n["value"] for n in normalized["nodes"]]) - nodes))
    )
    after, _ = preprocess(sc, fc, params)
    report = {
        "scope": "uploaded_real_pair_original_statistical_function_and_Take3_native_nanmean_reference_not_clinical_validation",
        "original_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "original_preprocess": "diagonal_zero; FC_negative_zero; SC_mean_symmetrize; threshold_disabled; no_normalization",
        "subject_id": "sub-a005",
        "valid_nodes": int(np.isfinite(nodes).sum()),
        "original_global_sfc": expected_global,
        "new_global_sfc": actual["global"]["value"],
        "original_six_decimal_export_then_Take3_mean": float(
            np.nanmean([float(f"{x:.6f}") for x in expected])
        ),
        "node_max_absolute_error": float(np.nanmax(np.abs(nodes - expected))),
        "network_mean_errors": network_error,
        "SC_asymmetry_before": float(np.max(np.abs(sc - sc.T))),
        "SC_asymmetry_after": float(np.max(np.abs(after - after.T))),
        "max_normalization_node_error": norm_error,
        "old_unsymmetrized_reference": 0.11379437441585455,
        "roi_identity_independently_verified": False,
        "normalization_required_by_original_script": False,
    }
    (root / "evals/v0_3_original_reference.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
