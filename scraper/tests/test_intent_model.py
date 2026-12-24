import random
import unittest

from personabench import intent as I


def make(n=600, seed=5, bias_eta=1.0):
    """Relevance (title_match) truly drives clicks; position decides who looks."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        tm, noise = rng.random(), rng.random()
        rank = rng.randint(1, 30)
        relevant = rng.random() < (0.05 + 0.6 * tm * tm)
        examined = rng.random() < I.examination(rank, bias_eta)
        out.append({"x": {"title_match": tm, "noise": noise}, "y": relevant and examined, "rank": rank})
    return out


class IntentModel(unittest.TestCase):
    def test_examination_and_weights(self):
        self.assertEqual(I.examination(1), 1.0)
        self.assertLess(I.examination(10), I.examination(2))
        self.assertGreater(I.ips_weight(10), I.ips_weight(2))
        self.assertEqual(I.ips_weight(10_000), 20.0)          # clipped

    def test_learns_the_driver_and_ignores_noise(self):
        ex = make()
        m = I.fit(ex, ["title_match", "noise"], eta=1.0)
        tm = [s for _, s in m.shape("title_match")]
        self.assertGreater(tm[-1], tm[0] + 0.5)                # clicks rise with title match
        spread = lambda f: max(s for _, s in m.shape(f)) - min(s for _, s in m.shape(f))
        self.assertGreater(spread("title_match"), 2 * spread("noise"))
        test = make(seed=99)
        self.assertGreater(I.auc([(m.score(e["x"]), e["y"]) for e in test]), 0.6)

    def test_roundtrip_and_prob_range(self):
        m = I.fit(make(200), ["title_match"])
        again = I.Additive.from_json(m.to_json())
        x = {"title_match": 0.7}
        self.assertAlmostEqual(m.score(x), again.score(x), places=9)
        self.assertTrue(0 < m.prob(x) < 1)

    def test_empty_and_unseen_feature(self):
        self.assertEqual(I.fit([], ["a"]).score({"a": 1}), 0.0)
        m = I.fit(make(100), ["title_match"])
        m.score({})                                            # missing feature reads as 0, no crash


if __name__ == "__main__":
    unittest.main()
