"""The shares fleet.py reports are the ones probability predicts, and the relay's are exact."""

import unittest

import fleet


class Shares(unittest.TestCase):
    def test_hashing_lands_on_the_owner_one_time_in_n(self):
        for n in (3, 10):
            rows = fleet.run(n, 4000)
            for name in ("hash, modulo N", "hash, jump consistent"):
                first, moved, _ = rows[name]
                self.assertAlmostEqual(first, 1 / n, delta=0.03)
                self.assertAlmostEqual(moved, 1 / n, delta=0.03)
            self.assertEqual(rows["relay, reads the ufrag"], (1.0, 1.0, 0.0))

    def test_adding_a_server_moves_n_over_n_plus_1_with_modulo_and_1_over_n_plus_1_with_jump(self):
        for n in (3, 10):
            rows = fleet.run(n, 6000)
            self.assertAlmostEqual(rows["hash, modulo N"][2], n / (n + 1), delta=0.04)
            self.assertAlmostEqual(rows["hash, jump consistent"][2], 1 / (n + 1), delta=0.04)


if __name__ == "__main__":
    unittest.main()
