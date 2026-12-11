import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from validators.matrix_qc import inspect_matrix, run_preflight


class MatrixInspectionTests(unittest.TestCase):
    def setUp(self):
        self.a = np.array([[0., .2, .3], [.2, 0., .4], [.3, .4, 0.]])

    def check(self, a, kind="FC", representation="pearson_r", n=3):
        return inspect_matrix(a, kind, n, representation)

    def codes(self, r):
        return {x["code"] for x in r["findings"]}

    def test_valid_input_and_no_mutation(self):
        original = self.a.copy()
        r = self.check(self.a)
        self.assertFalse(any(x["blocks_numeric_qc"] for x in r["findings"]))
        np.testing.assert_array_equal(self.a, original)

    def test_nan_and_inf_location_and_serialization(self):
        a = self.a.copy()
        a[0, 1] = np.nan
        a[2, 0] = np.inf
        r = self.check(a)
        q = r["findings"][0]
        self.assertEqual(q["code"], "NONFINITE_INPUT")
        self.assertEqual(q["evidence"]["nan_count"], 1)
        self.assertEqual(q["evidence"]["positive_inf_count"], 1)
        self.assertIn([1, 2], q["evidence"]["positions_1based_sample"])
        self.assertEqual(q["root_cause_status"], "unconfirmed")
        json.dumps(r, allow_nan=False)

    def test_singleton_and_non_square_rejected(self):
        for a in [np.zeros((1, 1)), np.zeros((2, 3)), np.zeros(9), np.zeros((0, 0))]:
            with self.subTest(shape=a.shape):
                self.assertIn("MATRIX_SHAPE", self.codes(self.check(a)))

    def test_roi_count_mismatch(self):
        self.assertIn("ROI_COUNT_MISMATCH", self.codes(self.check(self.a, n=400)))

    def test_complex_and_text_rejected(self):
        for a in [self.a.astype(complex), np.full((3, 3), "x")]:
            self.assertIn("MATRIX_TYPE", self.codes(self.check(a)))

    def test_r_and_z_are_not_conflated(self):
        a = self.a * 10
        self.assertIn("FC_R_OUT_OF_RANGE", self.codes(self.check(a, representation="pearson_r")))
        self.assertNotIn("FC_R_OUT_OF_RANGE", self.codes(self.check(a, representation="fisher_z")))

    def test_asymmetry_and_directed_declaration(self):
        a = self.a.copy()
        a[0, 1] += .1
        self.assertIn("ASYMMETRY", self.codes(self.check(a)))
        r = inspect_matrix(a, "FC", 3, "pearson_r", "directed")
        self.assertNotIn("ASYMMETRY", self.codes(r))

    def test_extreme_finite_values_do_not_make_invalid_json(self):
        a = self.a.copy()
        a[0, 1], a[1, 0] = 1e308, -1e308
        r = self.check(a, representation="fisher_z")
        self.assertIn("ASYMMETRY", self.codes(r))
        self.assertIsNone(r["summary"]["max_absolute_asymmetry"])
        json.dumps(r, allow_nan=False)

    def test_negative_sc_is_blocked(self):
        a = -self.a
        self.assertIn("SC_NEGATIVE_WEIGHT", self.codes(self.check(a, kind="SC")))

    def test_empty_structural_graph_is_blocked(self):
        r = self.check(np.zeros((3, 3)), kind="SC")
        self.assertIn("SC_NO_POSITIVE_EDGES", self.codes(r))
        self.assertTrue(any(x["blocks_numeric_qc"] for x in r["findings"]))

    def test_negative_fc_reported_without_mutation(self):
        a = -self.a
        r = self.check(a)
        self.assertIn("FC_NEGATIVE_PROJECT_POLICY", self.codes(r))
        self.assertEqual(r["summary"]["negative_fraction_raw"], 1)
        np.testing.assert_array_equal(a, -self.a)

    def test_isolated_and_disconnected_sc(self):
        a = self.a.copy()
        a[0] = 0
        a[:, 0] = 0
        r = self.check(a, kind="SC")
        self.assertIn("SC_ISOLATED_NODES", self.codes(r))
        self.assertIn("SC_DISCONNECTED", self.codes(r))
        self.assertEqual(r["summary"]["isolated_nodes_1based"], [1])
        self.assertEqual(sorted(r["summary"]["connected_component_sizes"]), [1, 2])

    def test_pearson_diagonal_one_is_not_an_out_of_range_error(self):
        a = self.a.copy()
        np.fill_diagonal(a, 1)
        r = self.check(a)
        self.assertEqual(r["summary"]["nonzero_diagonal_count"], 3)
        self.assertNotIn("FC_R_OUT_OF_RANGE", self.codes(r))


class RunTests(unittest.TestCase):
    def create_inputs(self, root, bad=False, duplicate=False):
        sc = np.array([[0., .2, .3], [.2, 0., .4], [.3, .4, 0.]])
        fc = -sc.copy()
        if bad:
            fc[1, 0] = np.nan
        np.save(root / "SC.npy", sc)
        np.save(root / "FC.npy", fc)
        manifest = root / "subjects.csv"
        with manifest.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["subject_id", "sc_file", "fc_file"])
            w.writeheader()
            w.writerow({"subject_id": "synthetic_01", "sc_file": "SC.npy", "fc_file": "FC.npy"})
            if duplicate:
                w.writerow({"subject_id": "synthetic_01", "sc_file": "SC.npy", "fc_file": "FC.npy"})
        return manifest

    def test_end_to_end_reports_logs_readonly_and_negative_preview(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.create_inputs(root)
            digest = hashlib.sha256((root / "FC.npy").read_bytes()).hexdigest()
            out = root / "qc"
            r = run_preflight(manifest, out, 3, "pearson_r")
            self.assertTrue(r["numeric_qc_passed"])
            self.assertFalse(r["full_analysis_submission_ready"])
            self.assertFalse(r["roi_identity_verified"])
            self.assertEqual(hashlib.sha256((root / "FC.npy").read_bytes()).hexdigest(), digest)
            self.assertIn("FC_CONSTANT_AFTER_CLIPPING", {x["code"] for x in r["records"][0]["findings"]})
            events = [json.loads(l) for l in (out / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([e["sequence"] for e in events], list(range(1, len(events) + 1)))
            starts = {e["details"]["step_id"] for e in events if e["event"] == "started"}
            ends = {e["details"]["step_id"] for e in events if e["event"] in {"finished", "failed"} and "step_id" in e["details"]}
            self.assertEqual(starts, ends)
            self.assertTrue(any(e["stage"] == "FC.project_negative_preview" for e in events))
            self.assertTrue(any(e["stage"] == "qc.finding" for e in events))
            json.loads((out / "qc_summary.json").read_text(encoding="utf-8"))

    def test_bad_matrix_blocks_and_has_complete_location_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = self.create_inputs(root, bad=True)
            r = run_preflight(m, root / "qc", 3, "fisher_z")
            self.assertFalse(r["numeric_qc_passed"])
            self.assertEqual(r["blocked_records"], 1)
            with (root / "qc/nonfinite_locations.csv").open(encoding="utf-8-sig") as f:
                locations = list(csv.DictReader(f))
            self.assertEqual(len(locations), 1)
            self.assertEqual((locations[0]["row_1based"], locations[0]["column_1based"]), ("2", "1"))

    def test_duplicate_record_id_is_not_silently_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            r = run_preflight(self.create_inputs(root, duplicate=True), root / "qc", 3, "pearson_r")
            self.assertEqual(r["blocked_records"], 2)
            self.assertEqual(len(r["records"]), 2)

    def test_file_read_failure_is_logged_and_record_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = self.create_inputs(root)
            (root / "SC.npy").unlink()
            r = run_preflight(m, root / "qc", 3, "pearson_r")
            self.assertFalse(r["numeric_qc_passed"])
            self.assertIn("FILE_READ_ERROR", {x["code"] for x in r["records"][0]["findings"]})
            events = [json.loads(l) for l in (root / "qc/events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(any(x["stage"] == "SC.hash_and_load" and x["event"] == "failed" for x in events))

    def test_pair_shape_mismatch_is_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = self.create_inputs(root)
            np.save(root / "FC.npy", np.zeros((4, 4)))
            r = run_preflight(m, root / "qc", 3, "pearson_r")
            codes = {x["code"] for x in r["records"][0]["findings"]}
            self.assertIn("ROI_COUNT_MISMATCH", codes)
            self.assertIn("SC_FC_SHAPE_MISMATCH", codes)

    def test_output_directory_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = self.create_inputs(root)
            run_preflight(m, root / "qc", 3, "pearson_r")
            old = (root / "qc/events.jsonl").read_bytes()
            with self.assertRaises(ValueError):
                run_preflight(m, root / "qc", 3, "pearson_r")
            self.assertEqual(old, (root / "qc/events.jsonl").read_bytes())

    def test_manifest_error_logged_and_not_zero_record_success(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "bad.csv").write_text("wrong\nvalue\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                run_preflight(root / "bad.csv", root / "qc", 3, "pearson_r")
            r = json.loads((root / "qc/qc_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(r["status"], "failed")
            self.assertFalse(r["numeric_qc_passed"])
            self.assertIn('"event": "failed"', (root / "qc/events.jsonl").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
