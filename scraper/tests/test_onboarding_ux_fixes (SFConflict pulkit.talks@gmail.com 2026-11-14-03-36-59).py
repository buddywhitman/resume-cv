"""Onboarding UX fixes: a real crash on the "Edit" path, cascade scroll friction, the
missing MCA/BCA field, the college/CGPA screens, and the slider that was "a pain in the
ass to drag".

Every one of these was reported directly by a user, and one of them - reopening the
Experience question from the Profile screen - reproduces a genuine stack overflow that
crashes the tab. That is the highest-severity fix in this file, so it gets the most
scrutiny.
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class TestSourceHasNoControlCharacters(unittest.TestCase):
    """The exact trap CLAUDE.md documents: a stray byte introduced while editing (a
    shell heredoc turning a literal space into 0x08/0x00) parses and compiles fine and
    matches nothing, or in JS, silently becomes a wrong string. Checked directly here in
    addition to test_source_integrity so this file fails loudly on its own.
    """

    def test_no_control_bytes_in_the_template(self):
        raw = (ROOT / "dashboard_template.html").read_bytes()
        bad = [b for b in set(raw) if b < 0x20 and b not in (0x09, 0x0A, 0x0D)]
        self.assertEqual(bad, [], f"control bytes found: {[hex(b) for b in bad]}")


class TestExperienceSliderEditDoesNotStackOverflow(unittest.TestCase):
    """Reproduced live: opening the Profile screen's "Edit" on Experience
    (editProfileStep("exp")) crashed the tab with `RangeError: Maximum call stack size
    exceeded`. Root cause: wireRanges() fires its onChange once on setup with the value
    already on the slider (not just on a real drag), and the "exp" onChange
    unconditionally called renderOnboard() - which rebuilds the same range element,
    whose setup-time onChange fires again, forever.
    """

    def test_exp_onchange_only_rerenders_on_an_actual_value_change(self):
        i = TPL.index('$("obBody").innerHTML =')
        j = TPL.index("mountCascades(k);", i)
        block = TPL[i:j]
        self.assertIn("lastExp", block,
                      "no guard comparing the new value against the last rendered one")
        self.assertIn("if (next === lastExp) return;", block)

    def test_the_guard_sits_before_the_recursive_call(self):
        i = TPL.index('$("obBody").innerHTML =')
        j = TPL.index("mountCascades(k);", i)
        block = TPL[i:j]
        guard_pos = block.index("if (next === lastExp) return;")
        render_pos = block.index("renderOnboard();", guard_pos)
        self.assertGreater(render_pos, guard_pos)


class TestRangeSliderIsActuallyDraggable(unittest.TestCase):
    """`pointer-events:none` sat on the whole <input type=range>, with pointer-events
    restored only on ::-webkit-slider-thumb. Firefox has no ::-moz-range-thumb rule at
    all, so on Firefox nothing overrides pointer-events:none anywhere - the slider was
    not draggable there, full stop. That is almost certainly the real "pain in the ass
    to drag" complaint for anyone not on a Chromium browser."""

    def test_firefox_gets_its_own_thumb_pointer_events_override(self):
        i = TPL.index(".range input[type=range]::-webkit-slider-thumb")
        block = TPL[i:i + 1200]
        self.assertIn("::-moz-range-thumb", block)
        moz_i = block.index("::-moz-range-thumb")
        self.assertIn("pointer-events:auto", block[moz_i:moz_i + 300])

    def test_the_track_can_be_tapped_not_only_the_handle(self):
        """The two overlapping range inputs are pointer-events:none by design (so a
        click near one handle can't drag the other), which had the side effect that the
        track could never be clicked at all - only a ~20px handle. Restored as a
        pointerdown handler on .rail that moves the nearer handle."""
        i = TPL.index("function wireRanges")
        block = TPL[i:i + 6000]
        self.assertIn('addEventListener("pointerdown"', block)
        self.assertIn("Math.abs(val - a) <= Math.abs(val - b)", block)

    def test_quick_pick_chips_exist_for_the_experience_slider(self):
        """The fast path for the common case - a first-year picking "0-1 yrs" is one
        tap, not a precise two-handed drag to an exact spot."""
        i = TPL.index('name: "exp", min: 0, max: 25')
        self.assertIn("quickPicks:", TPL[i:i + 300])

    def test_quick_picks_are_wired_to_actually_move_the_handles(self):
        i = TPL.index("function wireRanges")
        block = TPL[i:i + 4000]
        self.assertIn('qpBtns.forEach', block)
        self.assertIn("lo.value = btn.dataset.lo", block)


class TestCascadeScrollDoesNotResetOnATick(unittest.TestCase):
    """Reported directly: "ticking the same rows... resets scroll." Two independent
    causes, both in Cascade.prototype.render(): (1) it always rebuilds every column's
    innerHTML, which wipes each column's own vertical scrollTop; (2) it unconditionally
    forced `el.scrollLeft = el.scrollWidth` on every single render, including a tick
    that didn't open any new column - which could also shove the column being looked at
    off-screen, read as the cascade appearing "cropped"."""

    def test_vertical_scroll_is_snapshotted_and_restored_across_a_rebuild(self):
        i = TPL.index("Cascade.prototype.render = function")
        j = TPL.index("Cascade.prototype.click = function")
        block = TPL[i:j]
        self.assertIn("prevScrollTop", block)
        self.assertIn("c.scrollTop = prevScrollTop[c.dataset.level]", block)

    def test_horizontal_autoscroll_only_fires_when_the_open_path_actually_changed(self):
        i = TPL.index("Cascade.prototype.render = function")
        j = TPL.index("Cascade.prototype.click = function")
        block = TPL[i:j]
        self.assertIn("pathChanged", block)
        # `&& this._advance` was added afterwards - a tick that only refines an answer
        # (a second country in a region already open) must not jump either.
        self.assertIn("if (this.open.length && pathChanged && this._advance) el.scrollLeft", block)

    def test_toggle_and_drop_never_touch_open_so_they_cannot_trigger_the_jump(self):
        """toggle() (narrow-down chips) and drop() (removing a chosen chip) both call
        render() without ever assigning to this.open - the exact case that used to
        force the scroll jump on every click."""
        i = TPL.index("Cascade.prototype.toggle = function")
        block = TPL[i:i + 400]
        self.assertNotIn("this.open =", block)
        i2 = TPL.index("Cascade.prototype.drop = function")
        block2 = TPL[i2:i2 + 300]
        self.assertNotIn("this.open =", block2)


class TestCountrySelectionDoesNotAutoScrollAwayFromTheCountryColumn(unittest.TestCase):
    """Reported directly: "stop auto scrolling on selecting a country name since often
    one wants to select multiple countries before selecting a city." The generic
    _advance/pathChanged mechanism above is necessary but not sufficient - it only
    withholds the scroll for nodes NOT flagged `nav: true`, so the actual guarantee
    lives in the data: placeNodes() must mark region nodes (pure navigation, no
    complete answer of their own) as `nav: true` and leave country nodes unmarked (a
    country is a complete answer by itself, same as the workauth cascade's own
    comment already argues for that cascade)."""

    def test_region_nodes_are_nav_but_country_nodes_are_not(self):
        i = TPL.index("function placeNodes(){")
        j = TPL.index("\n}", i)
        block = TPL[i:j]
        self.assertIn('key: "region:" + r.id, label: r.name, nav: true', block,
                      "region nodes must be nav:true (they are pure navigation)")
        # The country node literal, right after the cities are built - must NOT carry
        # nav:true, or clicking a country would auto-scroll into the city column.
        country_node = re.search(r'return \{ key: c\.code,[^}]*\};', block)
        self.assertIsNotNone(country_node, "could not find the country node literal")
        self.assertNotIn("nav:", country_node.group(0),
                         "country nodes must not be nav:true, or selecting one auto-"
                         "scrolls into cities before a second country can be picked")


class TestCascadeHasAScrollAffordanceAndBreadcrumbs(unittest.TestCase):
    def test_scroll_shadow_css_exists(self):
        i = TPL.index(".cascade{display:flex")
        self.assertIn("background-attachment", TPL[i:i + 200] + TPL[i:i+1200], "")
        block = TPL[i:i + 1200]
        self.assertIn("local", block)

    def test_breadcrumb_strip_is_rendered_and_clickable(self):
        i = TPL.index("Cascade.prototype.render = function")
        j = TPL.index("Cascade.prototype.click = function")
        block = TPL[i:j]
        self.assertIn("casc-crumbs", block)
        self.assertIn("data-casccrumb", block)

    def test_a_crumb_click_scrolls_without_changing_the_open_path(self):
        i = TPL.index("Cascade.prototype.scrollToLevel")
        block = TPL[i:i + 400]
        self.assertNotIn("this.open", block)


class TestComputerApplicationsFieldOfStudy(unittest.TestCase):
    """Reported directly: a software architect with an MCA opened the postgrad
    field-of-study list and found nothing that named his degree."""

    def test_comp_apps_is_a_field_of_study_option(self):
        tax_src = (ROOT / "taxonomy.py").read_text(encoding="utf-8")
        self.assertIn('"comp_apps"', tax_src)
        self.assertIn("Computer Applications", tax_src)

    def test_it_sits_under_engineering_and_technology_next_to_cs(self):
        tax_src = (ROOT / "taxonomy.py").read_text(encoding="utf-8")
        fos = tax_src.index("FIELDS_OF_STUDY = [")
        i = tax_src.index('("engineering", "Engineering & Technology"', fos)
        block = tax_src[i:i + 1000]
        self.assertIn("comp_apps", block)
        self.assertIn('("cs", "Computer Science & IT")', block)

    def test_it_is_available_at_every_education_level_not_just_bachelors(self):
        """FIELDS_OF_STUDY is one tree reused at every level (masters, PhD, etc.) -
        adding the option once must be enough for a postgrad to see it too."""
        import taxonomy
        eng = dict((k, (label, kids)) for k, label, kids in taxonomy.FIELDS_OF_STUDY)
        kids = dict(eng["engineering"][1])
        self.assertIn("comp_apps", kids)


class TestCollegeAndCgpaAreGoneFromOnboarding(unittest.TestCase):
    """Explicitly requested: neither field is gated on anywhere in scraping/tagging/
    matching, so asking for them bought friction with no matching benefit."""

    def test_the_college_step_is_not_in_the_in_college_step_list(self):
        i = TPL.index("function steps(){")
        j = TPL.index("\n}", i)
        block = TPL[i:j]
        self.assertNotIn('{ k: "college" }', block)

    def test_the_profile_summary_no_longer_shows_a_college_row(self):
        i = TPL.index("function renderProfile(){")
        j = TPL.index("$(\"pfRows\").innerHTML", i)
        block = TPL[i:j]
        self.assertNotIn('rows.push(["college"', block)


class TestResumeImportSurvivesStepNavigation(unittest.TestCase):
    """Reported: "if I go back to the resume parsing screen from any other onboarding
    screen the resume upload is lost and I have to upload again." state.profile is one
    object that lives for the whole wizard run, so `_resumeImport` naturally survives
    Back/Next/popstate navigation on its own - the only way it was ACTUALLY getting lost
    was the resume step's own render re-drawing a blank upload picker every time instead
    of checking whether an import already happened. Guarded here as: exactly two writers
    (a real upload, and the explicit "Import a different file" button), and the resume
    step's render reads the field before deciding what to show.
    """

    def test_only_two_places_ever_write_resumeImport(self):
        writes = re.findall(r'_resumeImport\s*=\s*[^;]+;', TPL)
        self.assertEqual(2, len(writes), f"expected exactly 2 writers, found {writes!r}")
        self.assertTrue(any("= null" in w for w in writes),
                        "the explicit replace button should be the only place that clears it")
        self.assertTrue(any("filename:" in w for w in writes),
                        "a successful import should be the only place that sets it")

    def test_ordinary_navigation_never_clears_it(self):
        """obNext/obPrev advance state.ob.i and re-render; neither should touch the
        profile object's _resumeImport at all - clearing belongs to one button, not to
        movement through the wizard."""
        for fn in ("function obNext(){", "function obPrev(){"):
            if fn not in TPL:
                continue
            i = TPL.index(fn)
            j = TPL.index("\n}", i)
            self.assertNotIn("_resumeImport", TPL[i:j],
                             f"{fn} touches _resumeImport - navigation should not")

    def test_the_resume_step_render_checks_for_an_existing_import_before_showing_the_picker(self):
        i = TPL.index('if (k === "resume") {')
        j = TPL.index('if (k === "stage") {', i)
        block = TPL[i:j]
        self.assertIn("state.profile._resumeImport", block)
        # The ternary must branch on it - a blank file-picker markup rendered
        # unconditionally is exactly the reported bug.
        self.assertIn('ri ?', block)


if __name__ == "__main__":
    unittest.main()
