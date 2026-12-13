"""map_pin_precision.split: where a city's roles sit (no network)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.audits.map_pin_precision import split  # noqa: E402


class Split(unittest.TestCase):
    def test_four_ways(self):
        s = split({"pins": [{"co": "A", "n": 5, "office": "A Campus"},
                            {"co": "B", "n": 6, "office": "B 1", "of": 3, "w": 2.0},
                            {"co": "C", "n": 4, "area": "whitefield"},
                            {"co": "D", "n": 7}]})
        self.assertEqual(s, {"office": 5, "spread": 2.0, "area": 4, "city": 7})


if __name__ == "__main__":
    unittest.main()
