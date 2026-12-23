import unittest

import numpy as np

from evl.noise import assess, dilate, diff_mask, noise_mask


def blank(h=40, w=60):
    img = np.full((h, w, 4), 255, dtype=np.uint8)
    return img


def with_patch(img, y, x, size=3, value=0):
    out = img.copy()
    out[y:y + size, x:x + size, :3] = value
    return out


class NoiseTest(unittest.TestCase):
    def test_diff_mask_counts_alpha_and_requires_equal_shapes(self):
        a = blank()
        b = a.copy()
        b[0, 0, 3] = 0
        self.assertEqual(int(diff_mask(a, b).sum()), 1)
        with self.assertRaises(ValueError):
            diff_mask(a, blank(10, 10))

    def test_dilate_is_exact_square(self):
        m = np.zeros((9, 9), dtype=bool)
        m[4, 4] = True
        self.assertEqual(int(dilate(m, 2).sum()), 25)
        self.assertEqual(int(dilate(m, 0).sum()), 1)
        edge = np.zeros((5, 5), dtype=bool)
        edge[0, 0] = True
        self.assertEqual(int(dilate(edge, 1).sum()), 4)  # clipped at the border, no wraparound
        with self.assertRaises(ValueError):
            dilate(m, -1)

    def test_benign_dynamics_are_within_noise_and_real_change_is_not(self):
        ref = with_patch(blank(), 5, 5)                  # ticker rendering "A"
        aa = with_patch(blank(), 5, 5, value=128)       # ticker rendering "B" in a repeat capture
        mask = noise_mask([ref, aa], radius=1)
        cur_benign = with_patch(blank(), 5, 5, value=64)
        self.assertEqual(assess(ref, cur_benign, mask)["status"], "WITHIN_NOISE")
        cur_change = with_patch(cur_benign, 30, 40, size=5)
        result = assess(ref, cur_change, mask)
        self.assertEqual(result["status"], "EXCEEDS_NOISE")
        self.assertEqual(result["outside_pixels"], 25)
        self.assertGreater(result["inside_pixels"], 0)

    def test_noise_not_observed_means_any_change_exceeds(self):
        ref = blank()
        mask = noise_mask([ref, ref.copy()])
        self.assertEqual(int(mask.sum()), 0)
        self.assertEqual(assess(ref, with_patch(ref, 1, 1, 1), mask)["status"], "EXCEEDS_NOISE")
        self.assertEqual(assess(ref, ref.copy(), mask)["status"], "WITHIN_NOISE")

    def test_indeterminate_cases_are_never_resolved_by_guessing(self):
        ref = blank()
        self.assertEqual(assess(ref, ref, None)["reason"], "NO_AA_PAIR")
        self.assertIsNone(noise_mask([ref]))
        self.assertIsNone(noise_mask([ref, blank(10, 10)]))
        mask = noise_mask([ref, with_patch(ref, 0, 0)])
        self.assertEqual(assess(ref, blank(10, 10), mask)["reason"], "SIZE_MISMATCH")
        self.assertEqual(assess(blank(10, 10), blank(10, 10), mask)["reason"], "AA_MISALIGNED")

    def test_min_pixels_is_validated_and_applied(self):
        ref = blank()
        mask = noise_mask([ref, ref.copy()])
        cur = with_patch(ref, 2, 2, size=2)
        self.assertEqual(assess(ref, cur, mask, min_pixels=5)["status"], "WITHIN_NOISE")
        self.assertEqual(assess(ref, cur, mask, min_pixels=4)["status"], "EXCEEDS_NOISE")
        for bad in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                assess(ref, cur, mask, min_pixels=bad)


if __name__ == "__main__":
    unittest.main()
