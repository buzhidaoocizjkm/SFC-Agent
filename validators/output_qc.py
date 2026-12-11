import json
import math
from statistics import mean


def validate_statistical_output(results, dataset, params):
    if len(results) != len(dataset["records"]):
        raise ValueError("RESULT_RECORD_COUNT")
    atlas = dataset["atlas"]
    roi_order = [r["roi_id"] for r in atlas]
    nets = list(dict.fromkeys(r["network_id"] for r in atlas))
    for result, record in zip(results, dataset["records"]):
        if any(result[k] != record[k] for k in ["subject_id", "session_id", "run_label"]):
            raise ValueError("RESULT_IDENTITY")
        nodes = result["nodes"]
        if [n["roi_id"] for n in nodes] != roi_order or [n["network_id"] for n in nodes] != [
            a["network_id"] for a in atlas
        ]:
            raise ValueError("RESULT_ROI_ORDER")
        if result["metric"] != "signed_spearman_rho" or set(result["networks"]) != set(nets):
            raise ValueError("RESULT_METRIC_OR_NETWORK")
        for node in nodes:
            value = node["value"]
            if node["valid"] != (value is not None):
                raise ValueError("RESULT_VALID_MASK")
            if value is None and not node["missing_reason"]:
                raise ValueError("UNEXPLAINED_NODE_NAN")
            if value is not None and (not math.isfinite(value) or abs(value) > 1.0000000001):
                raise ValueError("RESULT_RANGE")
        groups = [(nodes, result["global"], params["min_global_valid_fraction"])]
        groups.extend(
            (
                [n for n in nodes if n["network_id"] == net],
                result["networks"][net],
                params["min_network_valid_fraction"],
            )
            for net in nets
        )
        for items, aggregate, minimum in groups:
            valid = [n["value"] for n in items if n["value"] is not None]
            accepted = bool(valid) and len(valid) / len(items) >= minimum
            if (
                aggregate["n_valid_nodes"] != len(valid)
                or aggregate["n_total_nodes"] != len(items)
                or not math.isclose(aggregate["coverage"], len(valid) / len(items))
            ):
                raise ValueError("RESULT_COVERAGE")
            if aggregate["accepted"] != accepted:
                raise ValueError("RESULT_ACCEPTANCE")
            if accepted:
                if aggregate["value"] is None or not math.isclose(
                    aggregate["value"], mean(valid), abs_tol=1e-12
                ):
                    raise ValueError("RESULT_AGGREGATION")
            elif aggregate["value"] is not None:
                raise ValueError("RESULT_INVALID_AGGREGATE")
    json.dumps(results, allow_nan=False)
