"""Design brief A3: feedback voting was two ~20px arrow boxes with a score between them,
and every request showed "0 up · 0 down" in uppercase. Now one 36px upvote toggle with the
count inside, and the list sorted by votes.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn(name):
    i = TPL.index("function %s(){" % name)
    return TPL[i:TPL.index("\n}\n", i)]


class TestFeedbackUpvote(unittest.TestCase):
    def test_one_upvote_toggle_no_downvote_button(self):
        body = _fn("renderFeedback")
        self.assertIn('data-vote="up"', body)
        self.assertNotIn('data-vote="down"', body)
        self.assertIn('<span class="score">\' + i.up + \'</span></button>', body)

    def test_toggle_is_36px_tall(self):
        i = TPL.index(".vbtn.vup{")
        self.assertIn("height:36px", TPL[i:TPL.index("}", i)])

    def test_sorted_by_votes(self):
        self.assertIn("return (b.up - a.up)", _fn("renderFeedback"))

    def test_no_up_down_tally_line(self):
        self.assertNotIn("' up · ' + i.down + ' down'", _fn("renderFeedback"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
