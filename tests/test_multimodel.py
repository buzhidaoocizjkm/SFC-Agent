"""Numerical oracles, actual native smoke and full record×model API contracts."""

import copy, io, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.linalg import eigh
from scipy.signal import convolve2d
from computation import communication, graph_harmonic, multilayer, biophysical
from computation.fastdmf_native import simulate, status
from schemas.model_parameters import ModelParameters
from schemas.contracts import Coordinates
from tests import test_project as fixtures
from workers.runner import Worker
from services.security import DomainError, Context
from services.result_analysis import describe_results, narrate_analysis


def fixture(n=24):
    rng = np.random.default_rng(765)
    sc = rng.uniform(0.01, 0.12, (n, n))
    sc = (sc + sc.T) / 2
    keep = rng.uniform(size=(n, n)) > 0.4
    keep = np.triu(keep, 1)
    keep |= keep.T
    sc *= keep
    np.fill_diagonal(sc, 0)
    ts = rng.normal(size=(n, 160))
    fc = np.corrcoef(ts)
    np.fill_diagonal(fc, 0)
    order = [str(i + 1) for i in range(n)]
    atlas = [
        dict(roi_id=s, network_id="A" if i < n // 2 else "B")
        for i, s in enumerate(order)
    ]
    xyz = rng.normal(size=(n, 3)) * 50
    coords = dict(
        rows=[
            dict(roi_id=s, x=float(v[0]), y=float(v[1]), z=float(v[2]))
            for s, v in zip(order, xyz)
        ],
        units="mm",
        space="synthetic_test_only",
        provenance="fixed random fixture; not participant coordinates",
        roi_order_confirmed=True,
    )
    return (
        dict(
            name="synthetic_multimodel",
            atlas=atlas,
            fc_representation="pearson_r",
            sc_preprocessing="mean_symmetrize",
            coordinates=coords,
            records=[
                dict(
                    subject_id="synthetic_only",
                    sc=sc.tolist(),
                    fc=fc.tolist(),
                    sc_roi_ids=order,
                    fc_roi_ids=order,
                )
            ],
        ),
        sc,
        fc,
        xyz,
    )


def settings():
    return ModelParameters(
        graph_harmonic={"low_mode_end": 5},
        biophysical={
            "tr": 0.1,
            "nb_steps": 20000,
            "evaluations": 2,
            "ssim_window": 3,
            "search": "grid",
        },
    ).model_dump()


class NumericalModels(unittest.TestCase):
    def test_harmonic_matches_independent_projection_and_r2_variant(self):
        data, sc, fc, _ = fixture()
        p = settings()["graph_harmonic"]
        common = fixtures.parameters()
        actual = graph_harmonic.calculate(sc, fc, p, data["atlas"], common)
        _, v = eigh(np.diag(sc.sum(1)) - sc)
        f = np.maximum(fc, 0)
        expected = []
        for i in range(len(sc)):
            keep = np.arange(len(sc)) != i
            x = np.column_stack([np.ones(keep.sum()), v[keep, 1:5]])
            y = f[keep, i]
            residual = y - x @ np.linalg.pinv(x) @ y
            expected.append(
                np.sqrt(1 - residual @ residual / np.sum((y - y.mean()) ** 2))
            )
        np.testing.assert_allclose(
            [n["value"] for n in actual["nodes"]], expected, atol=1e-12
        )
        other = graph_harmonic.calculate(
            sc, fc, dict(p, metric="low_r2"), data["atlas"], common
        )
        np.testing.assert_allclose(
            [n["value"] for n in other["nodes"]], np.square(expected), atol=1e-12
        )

    def test_harmonic_rejects_ambiguous_cutoff(self):
        sc = np.ones((8, 8)) - np.eye(8)
        fc = sc * 0.1
        atlas = [dict(roi_id=str(i), network_id="A") for i in range(8)]
        with self.assertRaisesRegex(ValueError, "DEGENERATE"):
            graph_harmonic.calculate(
                sc,
                fc,
                dict(settings()["graph_harmonic"], low_mode_end=3),
                atlas,
                fixtures.parameters(),
            )

    def test_multilayer_true_zero_and_missing_are_distinct(self):
        sc = np.array([[0, 1, 0, 0], [1, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 0]], float)
        fc = np.array(
            [[0, -0.9, 0.5, 0], [-0.9, 0, 0.7, 0], [0.5, 0.7, 0, 0], [0, 0, 0, 0]]
        )
        atlas = fixtures.dataset_fixture()["atlas"]
        out = multilayer.calculate(
            sc, fc, settings()["multilayer"], atlas, fixtures.parameters()
        )
        self.assertEqual(out["nodes"][0]["value"], 0.0)
        self.assertAlmostEqual(out["nodes"][1]["value"], 1 / np.sqrt(2))
        self.assertIsNone(out["nodes"][3]["value"])
        self.assertEqual(out["global"]["coverage"], 0.75)
        self.assertFalse(out["global"]["accepted"])

    def test_communication_34_features_analytical_paths_and_matching(self):
        w = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], float)
        pl, si, pt = communication.path_predictors(w, "inv")
        self.assertEqual(pl[0, 2], 2)
        self.assertAlmostEqual(si[0, 2], 1.0)
        self.assertAlmostEqual(communication.matching_index(w)[0, 2], 1.0)
        self.assertAlmostEqual(communication.mfpt(w)[0, 2], 4.0)
        data, sc, fc, xyz = fixture()
        p = settings()["communication"]
        mats, names = communication.predictors(sc, xyz, p)
        self.assertEqual(mats.shape, (24, 24, 34))
        self.assertEqual(len(set(names)), 34)
        out = communication.calculate(
            sc, fc, p, data["atlas"], fixtures.parameters(), xyz
        )
        self.assertTrue(out["global"]["accepted"], out)
        # Independent per-node PCA projection against the actual 34 predictor matrices.
        for i, node in enumerate(out["nodes"]):
            mask = np.arange(24) != i
            x = mats[mask, i]
            y = np.maximum(fc[mask, i], 0)
            feature = np.mean(np.isfinite(x), axis=0) >= 0.8
            x = x[:, feature]
            rows = np.isfinite(x).all(1)
            x = x[rows]
            y = y[rows]
            sd = x.std(0, ddof=1)
            x = x[:, sd > 1e-12]
            x = (x - x.mean(0)) / x.std(0, ddof=1)
            u, _, _ = np.linalg.svd(x, full_matrices=False)
            design = np.column_stack([np.ones(len(y)), u[:, :3]])
            predicted = design @ np.linalg.pinv(design) @ y
            expected = 1 - np.sum((y - predicted) ** 2) / np.sum((y - y.mean()) ** 2)
            self.assertAlmostEqual(node["value"], expected, places=11)

    def test_ssim_matches_independent_valid_convolution(self):
        rng = np.random.default_rng(10)
        a = rng.uniform(size=(20, 20))
        b = rng.uniform(size=(20, 20))
        sigma = 1.5
        window = 11
        x = np.arange(window) - (window - 1) / 2
        w = np.exp(-x * x / (2 * sigma * sigma))
        w /= w.sum()
        w = w[:, None] * w[None, :]
        blur = lambda x: convolve2d(x, w, mode="valid")
        ma = blur(a)
        mb = blur(b)
        va = blur(a * a) - ma * ma
        vb = blur(b * b) - mb * mb
        cov = blur(a * b) - ma * mb
        expected = np.mean(
            (2 * ma * mb + 0.01**2)
            * (2 * cov + 0.03**2)
            / ((ma * ma + mb * mb + 0.01**2) * (va + vb + 0.03**2))
        )
        self.assertAlmostEqual(biophysical.ssim(a, b), expected, places=12)
        self.assertAlmostEqual(biophysical.ssim(a, a), 1.0, places=12)

    def test_native_actual_finite_seeded_run(self):
        if not status()["available"]:
            self.skipTest("先构建本机FastDMF核心")
        sc = np.ones((4, 4)) * 0.01
        np.fill_diagonal(sc, 0)
        a = simulate(sc, 0.1, 0.2, 42, 20000)
        b = simulate(sc, 0.1, 0.2, 42, 20000)
        self.assertEqual(a.shape, (4, 200))
        self.assertTrue(np.isfinite(a).all())
        np.testing.assert_array_equal(a, b)

    def test_bio_all_failed_no_fake_best_and_explicit_retry(self):
        data, sc, fc, _ = fixture(8)
        p = settings()["biophysical"]
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "computation.biophysical.simulate_trial",
                side_effect=TimeoutError("test timeout"),
            ):
                with self.assertRaises(DomainError) as error:
                    biophysical.calculate(
                        sc,
                        fc,
                        p,
                        data["atlas"],
                        fixtures.parameters(),
                        directory,
                        "pearson_r",
                    )
                self.assertEqual(error.exception.code, "BIO_ALL_TRIALS_FAILED")
            self.assertEqual(
                len(
                    json.loads((Path(directory) / "trials.json").read_text())["trials"]
                ),
                2,
            )
            rng = np.random.default_rng(123)
            with patch(
                "computation.biophysical.simulate_trial",
                return_value=rng.normal(size=(8, 200)),
            ):
                out = biophysical.calculate(
                    sc,
                    fc,
                    p,
                    data["atlas"],
                    fixtures.parameters(),
                    directory,
                    "pearson_r",
                    retry_failed=True,
                )
            self.assertEqual(out["valid_candidates"], 2)


class MultiModelAPI(unittest.TestCase):
    setUp = fixtures.ProjectTests.setUp
    post = fixtures.ProjectTests.post
    get = fixtures.ProjectTests.get
    dataset = fixtures.ProjectTests.dataset
    inspected = fixtures.ProjectTests.inspected
    submit = fixtures.ProjectTests.submit

    def make_plan(self, models=None, custom=None, data=None):
        d, q = self.inspected(data or fixture()[0])
        self.assertTrue(q["passed"])
        response = self.post(
            "/plans",
            dict(
                dataset_id=d["id"],
                expected_dataset_hash=d["dataset_hash"],
                models=models
                or ["statistical", "communication", "graph_harmonic", "multilayer"],
                parameters=fixtures.parameters(),
                model_parameters=custom or settings(),
            ),
        )
        self.assertEqual(response.status_code, 200, response.text)
        p = response.json()
        self.post(
            "/plans/" + p["id"] + "/confirm", dict(expected_plan_hash=p["plan_hash"])
        )
        return d, p

    def test_four_models_really_compute_separate_metrics_and_export(self):
        _, p = self.make_plan()
        job = self.submit(p).json()
        Worker(self.db).run_one()
        job = self.get("/runs/" + job["id"]).json()
        self.assertEqual(job["status"], "completed", job)
        result = self.get("/runs/" + job["id"] + "/results").json()
        self.assertEqual(len(result["results"]), 4)
        self.assertEqual(len(set(r["metric"] for r in result["results"])), 4)
        overview = self.get("/runs/" + job["id"] + "/overview").json()
        self.assertEqual(len(overview["global_rows"]), 4)
        out = describe_results(
            Context(self.db, self.owner["user_id"], self.pid), job["id"]
        )
        self.assertEqual(len(out["model_summaries"]), 4)
        self.assertIsNone(out["global_mean"])
        text = narrate_analysis(out)
        self.assertIn("统计模型", text)
        self.assertIn("图谐波", text)
        self.assertEqual(
            self.get("/runs/" + job["id"] + "/files/subject_sfc.csv").status_code, 200
        )

    def test_partial_failure_retries_only_failed_model(self):
        _, p = self.make_plan(["statistical", "multilayer"])
        job = self.submit(p).json()
        from computation.registry import calculate as original

        def faulty(model, *args, **kwargs):
            if model == "multilayer":
                raise ValueError("FORCED_TEST_FAILURE")
            return original(model, *args, **kwargs)

        with patch("workers.multimodel_runner.calculate", side_effect=faulty):
            Worker(self.db).run_one()
        first = self.get("/runs/" + job["id"]).json()
        self.assertEqual(first["status"], "partial")
        self.assertEqual(
            self.post(
                "/runs/" + job["id"] + "/retry", {"expected_plan_hash": p["plan_hash"]}
            ).status_code,
            200,
        )
        seen = []

        def tracked(model, *args, **kwargs):
            seen.append(model)
            return original(model, *args, **kwargs)

        with patch("workers.multimodel_runner.calculate", side_effect=tracked):
            Worker(self.db).run_one()
        self.assertEqual(seen, ["multilayer"])
        self.assertEqual(self.get("/runs/" + job["id"]).json()["status"], "completed")
        self.assertEqual(
            len(self.get("/runs/" + job["id"] + "/results").json()["results"]), 2
        )

    def test_xyz_new_version_preserves_old_hash(self):
        data = fixture()[0]
        coords = data.pop("coordinates")
        d = self.dataset(data)
        new = self.post("/datasets/" + d["id"] + "/coordinates", coords).json()
        self.assertNotEqual(new["dataset_hash"], d["dataset_hash"])
        self.assertEqual(
            self.db.get("dataset", d["id"], self.pid)["dataset_hash"], d["dataset_hash"]
        )
        bad = copy.deepcopy(coords)
        bad["rows"].reverse()
        self.assertEqual(
            self.post("/datasets/" + d["id"] + "/coordinates", bad).status_code, 422
        )

    def test_missing_tr_and_roi_rgb_rejected(self):
        data = fixture()[0]
        d = self.dataset(data)
        response = self.post(
            "/plans",
            dict(
                dataset_id=d["id"],
                expected_dataset_hash=d["dataset_hash"],
                models=["biophysical"],
                parameters=fixtures.parameters(),
            ),
        )
        self.assertEqual(response.json()["code"], "BIO_TR_REQUIRED")
        from ui.parsing import parse_coordinates

        with self.assertRaises(ValueError):
            parse_coordinates(
                b"1 7Networks_LH_Vis_1 120 18 134", "MNI", "RGB not XYZ", True
            )

    def test_all_five_native_actual_and_artifact_paths(self):
        if not status()["available"]:
            self.skipTest("先构建本机FastDMF核心")
        _, p = self.make_plan(
            [
                "statistical",
                "communication",
                "graph_harmonic",
                "multilayer",
                "biophysical",
            ]
        )
        job = self.submit(p).json()
        Worker(self.db).run_one()
        done = self.get("/runs/" + job["id"]).json()
        self.assertEqual(done["status"], "completed", done)
        result = self.get("/runs/" + job["id"] + "/results").json()
        self.assertEqual(len(result["results"]), 4)
        self.assertEqual(len(result["biophysical"]), 1)
        for name in [
            "biophysical.csv",
            "biophysical/0/rep0/bold.npy",
            "biophysical/0/rep0/simulated_fc.npy",
        ]:
            self.assertEqual(
                self.get("/runs/" + job["id"] + "/files/" + name).status_code, 200, name
            )
        bio_only = dict(result, results=[])
        self.db.put("result", self.pid, bio_only, result["id"])
        text = narrate_analysis(
            describe_results(
                Context(self.db, self.owner["user_id"], self.pid), job["id"]
            )
        )
        self.assertIn("最优G", text)
        self.assertNotIn("秩相关", text)
