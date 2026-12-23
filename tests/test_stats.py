import unittest

from experiments.stats import cluster_bootstrap, cohen_kappa, macro_average, wilson


class StatsTest(unittest.TestCase):
    def test_kappa_known_table(self):
        # 2x2 table [[20, 5], [10, 15]]: po = 0.7, pe = 0.5 -> kappa = 0.4 (classic worked example)
        a = ["y"] * 20 + ["y"] * 5 + ["n"] * 10 + ["n"] * 15
        b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
        self.assertAlmostEqual(cohen_kappa(a, b), 0.4)

    def test_kappa_extremes_and_undefined(self):
        x = ["a", "b", "a", "b"]
        self.assertAlmostEqual(cohen_kappa(x, x), 1.0)
        self.assertAlmostEqual(cohen_kappa(x, ["b", "a", "b", "a"]), -1.0)
        self.assertIsNone(cohen_kappa(["a"] * 4, ["a"] * 4))
        with self.assertRaises(ValueError):
            cohen_kappa(["a"], ["a", "b"])

    def test_wilson_known_values(self):
        lo, hi = wilson(0, 10)   # zero observed events still has a nonzero upper bound
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.2775, places=3)
        lo, hi = wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)
        self.assertIsNone(wilson(0, 0))
        for bad in ((-1, 5), (6, 5)):
            with self.assertRaises(ValueError):
                wilson(*bad)

    def test_macro_average_excludes_empty_clusters_visibly(self):
        mean, used, excluded = macro_average([(1, 2), (3, 4), (0, 0)])
        self.assertAlmostEqual(mean, 0.625)
        self.assertEqual((used, excluded), (2, 1))
        self.assertEqual(macro_average([(0, 0)]), (None, 0, 1))

    def test_bootstrap_invariants(self):
        same = cluster_bootstrap([(1, 2)] * 5, n_boot=200, seed=1)
        self.assertEqual((same["estimate"], same["lo"], same["hi"]), (0.5, 0.5, 0.5))
        mixed = [(0, 10), (10, 10), (5, 10), (2, 10)]
        one = cluster_bootstrap(mixed, n_boot=500, seed=7)
        two = cluster_bootstrap(mixed, n_boot=500, seed=7)
        self.assertEqual(one, two)                       # seeded and reproducible
        self.assertAlmostEqual(one["estimate"], 17 / 40)
        self.assertLessEqual(one["lo"], one["estimate"])
        self.assertGreaterEqual(one["hi"], one["estimate"])
        self.assertGreater(one["hi"] - one["lo"], 0)
        many = [(i % 7, 7 + i % 3) for i in range(15)]
        self.assertNotEqual(cluster_bootstrap(many, n_boot=300, seed=1), cluster_bootstrap(many, n_boot=300, seed=2))

    def test_bootstrap_empty_and_zero_denominator(self):
        self.assertIsNone(cluster_bootstrap([])["estimate"])
        self.assertIsNone(cluster_bootstrap([(0, 0), (0, 0)])["estimate"])
        sparse = cluster_bootstrap([(1, 1), (0, 0), (0, 0), (0, 0)], n_boot=300, seed=3)
        self.assertGreater(sparse["dropped_resamples"], 0)   # all-empty resamples are counted, not hidden


if __name__ == "__main__":
    unittest.main()
