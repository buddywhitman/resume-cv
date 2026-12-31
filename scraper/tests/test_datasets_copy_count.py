import unittest

import datasets

WORDS = {6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}


class DatasetsCopyCount(unittest.TestCase):
    def test_b2b_page_states_the_real_dataset_count(self):
        src = open("b2b_pages.py", encoding="utf-8").read()
        word = WORDS[len(datasets.DATASETS)]
        self.assertIn(f"{word} Parquet datasets", src)


if __name__ == "__main__":
    unittest.main()
