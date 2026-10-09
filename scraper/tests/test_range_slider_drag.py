"""Range sliders (YOE, CGPA, "Posted within") - reported live: "still only increases in
steps instead of being freely draggable". Two independent, compounding bugs, both real:

1. Every <input type=range> in a .range/.single is `pointer-events:none` (so a
   dual-handle slider's two overlapping native inputs don't let clicking near one
   handle drag the other). The rail's own click handler only listened for
   `pointerdown`, so a genuine drag gesture moved the nearest handle once, to wherever
   the pointer FIRST went down, and then did nothing as the pointer kept moving - the
   handle could only ever land on whichever spot you started the gesture at. Fixed
   with `pointermove` tracking (+ pointer capture) for continuous follow. This also
   silently affected single-handle sliders (CGPA, "Posted within"), which had no drag
   affordance of any kind before this - the "nearest handle" rail logic was gated
   `!single` and never ran for them at all.
2. The onboarding wizard's own onChange handler for the "exp" (YOE) slider calls
   renderOnboard() - a full re-render of the current step's HTML, including the very
   slider being dragged - on every value change, to show/hide a later question. Doing
   that on every live tick of a drag tears the DOM out from under the gesture on every
   single pixel of movement, which cannot help but look and feel like discrete jumps
   however smooth the pointer-tracking fix above is on its own. Fixed by adding a
   `committed` flag to wireRanges' onChange (true only at the natural end of a
   gesture - pointerup, a keyboard nudge, a quick-pick tap) and gating the re-render
   on it.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCRAPER_DIR = Path(__file__).parent.parent
TPL = (SCRAPER_DIR / "dashboard_template.html").read_text(encoding="utf-8")


class TestPointerTrackingIsContinuousNotOneShot(unittest.TestCase):
    def test_rail_listens_for_pointermove_not_just_pointerdown(self):
        i = TPL.index('var rail = r.querySelector(".rail");')
        block = TPL[i:i + 2200]
        self.assertIn('addEventListener("pointermove"', block)

    def test_pointermove_updates_the_actual_drag_target_not_a_fixed_handle(self):
        i = TPL.index('rail.addEventListener("pointermove"')
        block = TPL[i:i + 200]
        self.assertIn("dragTarget.value = valueAt(e.clientX)", block)

    def test_single_handle_sliders_also_get_the_rail_drag(self):
        """The dual-handle-only `if (rail && !single)` guard from the first cut is
        gone - CGPA and "Posted within" (both single-handle) had no way to interact
        with the slider at all before this, since pointer-events:none applies to
        every .range input regardless of single/dual."""
        i = TPL.index('var rail = r.querySelector(".rail");')
        line = TPL[i:TPL.index("\n", i + 40)]
        self.assertNotIn("!single", line)


class TestOnboardingDoesNotRerenderMidDrag(unittest.TestCase):
    def test_wire_ranges_paint_carries_a_committed_flag(self):
        i = TPL.index("function paint(committed)")
        self.assertGreaterEqual(i, 0)

    def test_ondrag_ticks_pass_committed_false(self):
        i = TPL.index('rail.addEventListener("pointerdown"')
        j = TPL.index('rail.addEventListener("pointermove"', i)
        pointerdown_body = TPL[i:j]
        self.assertIn("paint(false)", pointerdown_body)
        k = TPL.index("pointerup", j)
        pointermove_body = TPL[j:k]
        self.assertIn("paint(false)", pointermove_body)

    def test_release_commits(self):
        i = TPL.index('["pointerup", "pointercancel"]')
        block = TPL[i:i + 300]
        self.assertIn("paint(true)", block)

    def test_onboarding_gates_its_rerender_on_committed(self):
        i = TPL.index("wireRanges($(\"obBody\")")
        block = TPL[i:i + 900]
        self.assertIn('function(n, v, committed)', block)
        self.assertIn('n === "exp" && committed', block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
