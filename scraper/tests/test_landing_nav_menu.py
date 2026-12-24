"""The landing header is a menu now, and menus hide things.

Below 700px the five section links used to take a full-width second row, so the sticky
header was three rows tall on a phone - logo, links, then language + sign-in. They now
collapse behind a hamburger, the same control the app shell already uses for its tabs.

Collapsing a nav is a two-sided change and only one side is visible in review: the markup
says what is inside the menu, and a media query somewhere else decides when the menu
exists at all. Both sides broke once already while this was being written -

  * `.hamburger-btn{display:grid}` in the 1100px block was unscoped, and the landing
    header uses the same classes. Between 701 and 1100px it drew a hamburger next to
    links that were still laid out beside the logo.
  * the obvious tidy-up is to move the sign-in button into the collapsible <nav> along
    with everything else, which buries the only sign-in entry point behind a menu on the
    one device where it matters most.

So: assertions over the template source, not over a rendered page. Layout still belongs to
tests/test_mobile_layout_e2e.py, which needs a browser; these three don't.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "dashboard_template.html"), encoding="utf-8").read()


def menus():
    """(button id, id of the element it collapses) for every hamburger in the page."""
    return re.findall(r'class="[^"]*hamburger-btn[^"]*"\s+id="(\w+)"[^>]*'
                      r'aria-controls="(\w+)"', TPL)


class TestEveryHamburgerActuallyOpensSomething(unittest.TestCase):
    def test_there_are_three_of_them(self):
        """One for the landing header, one for the app shell's tabs, one for the B2B
        workspace header on phones. A fourth means this file is out of date."""
        self.assertEqual(["iaHdrBurger", "landingHamburger", "navHamburger"],
                         sorted(b for b, _ in menus()))

    def test_the_workspace_burger_opens_its_drawer(self):
        """The workspace menu is a dialog drawer opened through iaLayer, which keeps
        aria-expanded on the opener in step with the drawer."""
        self.assertIn('id="iaHdrBurger"', TPL)
        self.assertRegex(TPL, r'hb\.onclick = function\(\)\{ iaLayer\(d, !d\.classList\.contains\("ia-on"\), hb\)')
        self.assertIn("id='iaDrawer'", TPL.replace('"', "'"))

    def test_the_click_handler_toggles_the_element_named_in_aria_controls(self):
        """aria-expanded on one element and the class toggle on another is how a menu
        ends up announcing the opposite of what it is doing."""
        for btn, target in menus():
            if btn == "iaHdrBurger":
                continue            # a dialog drawer, covered by the test above
            m = re.search(r'case "%s":\s*var \w+ = \$\("(\w+)"\)\.classList\.toggle'
                          r'\("open"\);\s*\w+\.setAttribute\("aria-expanded"' % btn, TPL)
            self.assertIsNotNone(m, "%s has no toggle case in the click handler" % btn)
            self.assertEqual(target, m.group(1),
                             "%s says it controls #%s but toggles #%s"
                             % (btn, target, m.group(1)))
            self.assertIn('id="%s"' % target, TPL, "#%s does not exist" % target)


class TestSignInIsNeverBehindTheMenu(unittest.TestCase):
    """A signed-out visitor must always have a sign-in control outside the menu - a
    "Go to the platform" CTA pinned to the *bottom* of the open menu (see .menu-cta) is
    an extra, convenience entry point once the panel already fills the viewport, not a
    replacement for it. Only "sign-in is the ONLY way in" is the bug this guards."""

    def test_sign_in_itself_stays_outside_the_collapsible_menu(self):
        menu = TPL[TPL.index('<nav class="links" id="landingLinks">'):]
        menu = menu[:menu.index("</nav>")]
        self.assertNotIn("openClerkAuth('sign-in')", menu,
                         "the actual sign-in button is inside the collapsible menu - "
                         "on a phone that is now the only way in")
        self.assertNotIn("<select", menu,
                         "the language picker is inside the collapsible menu; someone "
                         "who cannot read the page cannot find the control that fixes it")

    def test_a_real_sign_in_button_exists_outside_the_menu(self):
        outside = TPL[:TPL.index('<nav class="links" id="landingLinks">')] + \
            TPL[TPL.index("</nav>", TPL.index('<nav class="links" id="landingLinks">')):]
        self.assertIn("openClerkAuth('sign-in')", outside)

    def test_the_bottom_cta_row_is_inside_the_menu_and_offers_sign_up(self):
        """A "get started" sign-up pinned to the bottom of the open panel, alongside the
        scrolling links, not instead of the outside sign-in button checked above. The
        organisations entry is a link in the list only; repeating it as a button beside
        sign-up was a duplicate (owner, 2026-12-15)."""
        menu = TPL[TPL.index('<nav class="links" id="landingLinks">'):]
        menu = menu[:menu.index("</nav>")]
        cta = menu[menu.index('class="menu-cta"'):]
        self.assertIn("openClerkAuth('sign-up')", cta)
        self.assertNotIn('data-i18n="nav_orgs"', cta)
        self.assertIn('data-i18n="nav_orgs"', menu[:menu.index('class="menu-cta"')])


class TestTheAppShellRuleStaysOutOfTheLandingHeader(unittest.TestCase):
    def test_the_1100px_hamburger_rule_is_scoped(self):
        """Unscoped, this fires on the landing header too - 400px before its own menu
        styles do, so the button appears beside links that have not collapsed."""
        # `\s*` after the brace, not just `{display:grid`: the landing rule is a
        # multi-line block now, and a matcher that only sees one-liners silently stops
        # checking the very rule it exists to check.
        rules = re.findall(r"^\s*([^\n{]*?)\.hamburger-btn\{\s*display:grid", TPL, re.M)
        self.assertEqual(2, len(rules), "expected one show rule per header, got %r" % rules)
        for rule in rules:
            self.assertTrue("#view-app" in rule or "#view-landing" in rule,
                            "%r is unscoped, so it applies to both headers - and they "
                            "do not collapse at the same point" % rule)

    def test_the_1100px_nav_flexwrap_rule_is_scoped(self):
        """The sibling bug the rule above was already fixed for: an unscoped
        `.nav{...flex-wrap:wrap...}` in the same @media (max-width:1100px) block forces
        the LANDING nav to visually wrap at any width <=1100px. fitLandingNav() then
        measures that forced wrap as "doesn't fit" and adds .collapsed permanently - the
        landing header gets stuck showing a hamburger across the whole laptop/tablet
        range even though nothing about its own content overflowed. Reported live as
        "landing page header is still a hamburger menu even in laptop and tab viewports."
        """
        rules = re.findall(r"^\s*([^\n{]*?)\.nav\{[^}]*flex-wrap:wrap", TPL, re.M)
        self.assertGreaterEqual(len(rules), 1, "expected the app shell's wrapped-nav rule")
        for rule in rules:
            # Any scope other than the landing page is fine: the app shell and the
            # organisation workspace (#view-org) each have their own header.
            self.assertTrue("#view-app" in rule or "#view-org" in rule,
                            "%r is unscoped, so it forces flex-wrap on the landing nav "
                            "too, defeating fitLandingNav()'s own measured collapse" % rule)


if __name__ == "__main__":
    unittest.main(verbosity=2)
