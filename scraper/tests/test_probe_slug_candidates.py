"""Which slugs a migration probe is allowed to try on someone else's ATS host.

On a shared ATS host (`boards-api.greenhouse.io/v1/boards/<slug>`,
`api.lever.co/v0/postings/<slug>`, SmartRecruiters, Ashby) the slug is the *only*
evidence about whose board this is. A wrong slug that happens to exist returns a
live, populated board belonging to somebody else, and every role on it is then
filed under our employer's name — the worst outcome this codebase has, and the
same trap as `felxport` resolving to Flexport's real board.

`slug_candidates` used to offer the bare first word of a target id. That is a
categorically different claim from the rest of the list: the others say "the same
name, spelled another way", the first word alone says "some company whose name
starts like this". Four employers were mis-resolved by it in one run, all four to
real boards with real jobs on them.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import probe_employer_boards as probe


class TestSlugCandidates(unittest.TestCase):
    # Measured, from a full verify_targets migration pass. Each of these boards
    # answered and returned roles, so no content check would have caught them.
    WRONG = {
        "us-bancorp":   ("us",     "itel International"),
        "galaxy_eye":   ("galaxy", "Galaxy Digital, Boston"),
        "fi-money":     ("fi",     "a New York company on Lever"),
        "knight-swift": ("knight", "Knight Gayles, healthcare staffing"),
    }
    # The shortenings that are legitimate: the employer really did register its
    # board under the name minus a corporate form or product qualifier.
    RIGHT = {
        "harvey-ai":            "harvey",
        "evolution-ab":         "evolution",
        "temporaltechnologies": "temporal",
        "abb-india":            "abb",
    }

    def test_bare_first_word_is_not_a_candidate(self):
        for tid, (slug, belongs_to) in self.WRONG.items():
            with self.subTest(tid):
                self.assertNotIn(
                    slug, probe.slug_candidates(tid),
                    f"{tid} would probe `{slug}`, which is {belongs_to}")

    def test_legitimate_shortenings_still_reachable(self):
        """The fix must not close the door on the boards it was added to find."""
        for tid, slug in self.RIGHT.items():
            with self.subTest(tid):
                self.assertIn(slug, probe.slug_candidates(tid))

    def test_a_dropped_token_must_be_a_known_qualifier(self):
        """The rule, stated directly: a trailing word is only droppable when it is
        a corporate form or a geography, never when it is the distinctive half of
        the name. `swift` in Knight-Swift and `bancorp` in US Bancorp are what tell
        the two companies apart from every other Knight and every other US."""
        for token in ("swift", "bancorp", "eye", "money"):
            self.assertNotIn(token, probe._ID_SUFFIXES)
        for token in ("india", "ai", "ab", "technologies"):
            self.assertIn(token, probe._ID_SUFFIXES)

    def test_exact_and_respelt_forms_are_always_offered(self):
        c = probe.slug_candidates("varda-space")
        self.assertIn("varda-space", c)
        self.assertIn("vardaspace", c)


if __name__ == "__main__":
    unittest.main()
