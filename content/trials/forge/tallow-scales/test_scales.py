"""Run with:  python -m unittest -v"""
import unittest

from scales import weigh


class WeighTests(unittest.TestCase):
    def test_kilograms(self):
        self.assertEqual(weigh(1500)["kg"], 1.5)

    def test_pounds(self):
        self.assertEqual(weigh(453.59237)["pounds"], 1.0)

    def test_verdicts(self):
        self.assertEqual(weigh(999)["verdict"], "light")
        self.assertEqual(weigh(1000)["verdict"], "fair")
        self.assertEqual(weigh(25000)["verdict"], "fair")
        self.assertEqual(weigh(25001)["verdict"], "heavy")

    def test_negative_is_refused(self):
        with self.assertRaises(ValueError):
            weigh(-1)


if __name__ == "__main__":
    unittest.main()
