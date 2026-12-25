"""Landing-header polish: the language dropdown restyle, button parity, docs links,
and header ordering requested together in one batch.

1. LANGUAGE DROPDOWN - was vanilla OS <select> chrome (a plain box, browser-native
   arrow). Native <select> is kept deliberately (keyboard/screen-reader support for
   free - see the CSS comment), but its own chrome is now hand-drawn: no OS arrow
   (`appearance:none` + a custom SVG caret), a bold ink border/shadow matching the
   product's `.btn` language, and the option text itself carries a flag emoji + language
   code (`mountLangPickers`), e.g. "🇫🇷 FR - Français" instead of just "Français".
2. BUTTON PARITY - "For enterprise" and "Sign in" must look like the same design,
   differing only in fill color. `.btn.primary-outline` mirrors `.btn.primary`'s
   border/shadow/hover exactly and only swaps the background.
3. DOCS BUTTONS - added to the landing nav (a plain link, not wedged between buttons)
   and to the signed-in app shell's tab row, both pointing at the real /docs route.
4. HEADER ORDER - the language picker was reported as "placed awkwardly between the
   enterprise and sign-in buttons"; it now sits BEFORE "For enterprise", so the visual
   order is [nav links] [Docs] [language] [For enterprise] [Sign in].
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _code_only(src):
    return "\n".join(ln for ln in src.splitlines()
                     if not ln.lstrip().startswith(("//", "*", "/*")))


class TestLangDropdownIsNotVanillaChrome(unittest.TestCase):
    def test_native_os_arrow_is_suppressed(self):
        i = TPL.index(".lang-pick{height:var(--ctl-h)")
        block = TPL[i:i + 500]
        self.assertIn("appearance:none", block)

    def test_a_custom_caret_and_bold_border_replace_it(self):
        i = TPL.index(".lang-pick{height:var(--ctl-h)")
        block = TPL[i:i + 500]
        self.assertIn("border:1.5px solid var(--ink)", block)
        self.assertIn("background-image:url(", block)

    def test_option_text_carries_the_language_code(self):
        """The flag itself moved to a separate SVG chip laid over the closed control
        (see test_lang_flag_icons.py) since <option> cannot host an <img>/<svg> in any
        browser - the open list stays code + name only."""
        i = TPL.index("function mountLangPickers")
        block = TPL[i:i + 1500]
        self.assertIn("langCode(l)", block)


class TestEnterpriseAndSignInButtonsMatch(unittest.TestCase):
    def test_menu_cta_is_the_sign_up_button_alone(self):
        """The open menu's bottom row is the primary sign-up only. A "For organisations"
        twin used to sit beside it, repeating the second link of the list right above it
        (owner, 2026-12-15: drop the duplicate). The entry itself stays in the list."""
        i = TPL.index('<div class="menu-cta">')
        cta = TPL[i:TPL.index("</div>", i)]
        self.assertIn('class="btn primary"', cta)
        self.assertNotIn('data-i18n="nav_orgs"', cta)
        links = TPL[TPL.index('<nav class="links" id="landingLinks">'):]
        links = links[:links.index("</nav>")]
        self.assertEqual(links.count('data-i18n="nav_orgs"'), 1)
        self.assertNotIn('class="btn sm nav-enterprise"', TPL)

    def test_outline_variant_mirrors_primarys_border_and_shadow_geometry(self):
        i = TPL.index(".btn.primary-outline{")
        outline_rule = TPL[i:i + 200]
        j = TPL.index(".btn.primary{")
        primary_rule = TPL[j:j + 300]
        # Same border/shadow geometry lifted verbatim onto the outline variant -
        # the fill color is the only thing that may differ between the two rules.
        border_px = re.search(r"border-color:[^;]+;box-shadow:(\S+? \S+? \S+?) ", outline_rule)
        self.assertIsNotNone(border_px, "outline variant defines its own border/shadow")
        self.assertIn(border_px.group(1), primary_rule)


class TestDocsIsReachableWithoutDisturbingLayout(unittest.TestCase):
    def test_landing_nav_has_a_plain_docs_link_not_wedged_between_buttons(self):
        # Docs is the last plain link after Earn coins (the two entry points now lead the row).
        i = TPL.index('<a href="#refer" class="n" data-i18n="nav_get_paid">Earn coins</a>')
        j = TPL.index('<a href="#pricing"', i)
        between = TPL[i:j]
        self.assertIn('href="/docs"', between)
        # It must sit among the plain nav links (class="n"), not between the two
        # button controls - that ordering is the specific mistake called out.
        self.assertNotIn('class="btn', between)

    def test_app_shell_header_has_no_docs_tab_it_lives_in_the_account_menu(self):
        i = TPL.index('id="view-app"')
        j = TPL.index('id="s-feed"', i)
        head = TPL[i:j]
        self.assertNotIn('class="tab" href="/docs"', head)          # not a header tab
        self.assertIn('id="docsBtn" href="/docs"', head)             # an icon in the avatar menu
        self.assertLess(head.index('id="ctlMenu"'), head.index('id="docsBtn"'))
        self.assertLess(head.index('id="docsBtn"'), head.index('id="ctlPair"'))
        self.assertLess(head.index('id="ctlPair"'), head.index('id="navHamburger"'))
        k = TPL.index('id="s-profile"')
        self.assertNotIn('pf-docs', TPL[k:k + 6000])                 # the Profile card is gone


class TestLangPickerSitsBeforeEnterpriseButton(unittest.TestCase):
    def test_order_is_links_then_docs_then_lang_then_signin(self):
        """The enterprise button now lives in the menu's CTA pair (see above), so the
        header row is links, Docs, then the language picker, then sign-in - and nothing
        button-like is wedged between the picker and sign-in."""
        i = TPL.index('<a href="#refer" class="n" data-i18n="nav_get_paid">Earn coins</a>')
        j = TPL.index('data-i18n="sign_in"', i)
        header = TPL[i:j]
        self.assertLess(header.index("/docs"), header.index('id="langPick"'))
        after_lang = header[header.index('id="langPick"'):]
        self.assertNotIn('href="/intel"', after_lang)


class TestDocsTranslationKeyExists(unittest.TestCase):
    def test_docs_link_key_is_in_english_dict(self):
        en_start = TPL.index('_name: "English",')
        en_open = TPL.rindex("en: {", 0, en_start)
        en_end = TPL.index("\n  },", en_open)
        self.assertIn("docs_link:", TPL[en_open:en_end])


if __name__ == "__main__":
    unittest.main(verbosity=2)
