"""Employer-stated pay: parsing it, and refusing to invent it.

The request was to "integrate compensation data from levels.fyi ... make sure it's
accurate and reliable". Levels.fyi is not a usable source here - no public API, scraping
against its terms, and its data is keyed on a company's *internal level* ("L5", "IC3")
which a job posting does not tell us. Anything derived from it would be an estimate
wearing the costume of a salary.

`levels_fyi_benchmark.py` used to sit in this repo doing exactly that: a hand-written
table of invented ranges labelled "Levels.fyi Benchmarks", with a currency typo
("S$45k - £75k"), called from nowhere. It was deleted, and this suite exists partly to
stop it coming back through a different door.

The reliable source is the posting itself. Pay-transparency law means a real range is
published in the text - measured on live rows, 26.4% overall and 43% of US roles. The
tagger was already finding a figure and discarding it into `comp_str`.

PRECISION IS THE BAR, NOT RECALL. A missing salary renders nothing, which is the status
quo. A wrong salary is the most damaging number this product could show. Every rejection
case below came from a real false positive observed on production text.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compensation import format_compensation, parse_compensation  # noqa: E402


def q(text):
    c = parse_compensation(text)
    return (c["min"], c["max"], c["currency"], c["period"]) if c else None


class TestItRefusesThingsThatAreNotPay(unittest.TestCase):
    """All four were produced by the old SALARY_PATTERN on real postings."""

    def test_revenue_is_not_a_salary(self):
        self.assertIsNone(q("Our revenue grew to $1.3 billion last year."))

    def test_a_product_price_is_not_a_salary(self):
        self.assertIsNone(q("Buy the MIDI controller for €0.00 today"))

    def test_a_funding_round_is_not_a_salary(self):
        self.assertIsNone(q("We raised $10k in seed funding for the radiology unit"))

    def test_boilerplate_with_no_figure_yields_nothing(self):
        self.assertIsNone(q("We offer a competitive salary and great benefits"))

    def test_silence_yields_nothing(self):
        self.assertIsNone(q("Join our team of passionate engineers."))
        self.assertIsNone(q(""))
        self.assertIsNone(q(None))

    def test_an_implausible_figure_is_rejected_rather_than_shown(self):
        """Better to show nothing than a number we cannot stand behind."""
        self.assertIsNone(q("Salary: $3 per year"))
        self.assertIsNone(q("Annual salary of $900,000,000"))

    def test_two_unrelated_numbers_are_not_a_range(self):
        """A 'range' whose top is 40x its bottom is two figures that happened to be near
        each other, not a pay band."""
        self.assertIsNone(q("Salary from $2,000 to $5,000,000 annually"))


class TestTheSuffixMustBeAWholeToken(unittest.TestCase):
    """The bug that broke the first version of this parser, and the old one before it.

    `l` (lakh) matched the "L" of "Location" in "$163,000.00 - $224,000.00 Location",
    scaling $224,000 by 100,000 into 22.4 billion, which the plausibility check then
    rejected - so a perfectly well-formed US range parsed as "no pay stated". The old
    SALARY_PATTERN had the same fault, visible as the literal capture
    '$163,000.00 - $224,000.00 L'."""

    def test_a_following_word_does_not_become_a_magnitude_suffix(self):
        self.assertEqual(q("The base pay range for this role is "
                           "$163,000.00 - $224,000.00 Location"),
                         (163000.0, 224000.0, "USD", "year"))

    def test_a_real_lakh_suffix_still_scales(self):
        self.assertEqual(q("Salary 18L - 24L per annum ₹18L - ₹24L"),
                         (1800000.0, 2400000.0, "INR", "year"))

    def test_a_real_k_suffix_still_scales(self):
        self.assertEqual(q("Salary range $150k - $175k per year"),
                         (150000.0, 175000.0, "USD", "year"))


class TestItReadsTheRangeAndThePeriod(unittest.TestCase):
    def test_annual_range(self):
        self.assertEqual(q("Salary range: $150,000-175,000 per year"),
                         (150000.0, 175000.0, "USD", "year"))

    def test_hourly_range(self):
        self.assertEqual(q("Pay rate: $20 - $23 per hour"), (20.0, 23.0, "USD", "hour"))

    def test_hourly_cents_are_kept(self):
        self.assertEqual(q("Hourly pay of $15.15 - $18.15"),
                         (15.15, 18.15, "USD", "hour"))

    def test_monthly_in_another_currency(self):
        self.assertEqual(q("Compensation: £7,000-£10,000 per month"),
                         (7000.0, 10000.0, "GBP", "month"))

    def test_indian_ctc(self):
        self.assertEqual(q("Expected CTC ₹18,00,000 - ₹24,00,000 per annum"),
                         (1800000.0, 2400000.0, "INR", "year"))

    def test_a_single_stated_figure(self):
        self.assertEqual(q("The annual salary for this position is $124,000"),
                         (124000.0, 124000.0, "USD", "year"))

    def test_period_is_inferred_from_magnitude_when_unstated(self):
        """A bare "$22.50" beside the word "pay" is an hourly rate. Defaulting to
        "year" would put $22.50/yr on a card."""
        c = parse_compensation("Pay: $22.50")
        self.assertIsNotNone(c)
        self.assertEqual(c["period"], "hour")


class TestBothEndsOfARangeAreRead(unittest.TestCase):
    """2 January 2027: Greenhouse writes its pay block with a long dash, and three in four stated ranges were shown as
    their lowest figure alone, Canadian ones in US dollars."""

    def read(self, text):
        c = parse_compensation(text)
        return c and (c["min"], c["max"], c["currency"], c["period"])

    def test_every_dash_and_a_period_or_currency_between_the_figures(self):
        for text, want in (
            ("Annual Salary:\n$204,000—$280,500 USD", (204000, 280500, "USD", "year")),
            ("Pay range: $144,000 — $200,000 CAD", (144000, 200000, "CAD", "year")),
            ("Base salary $144,000 CAD – $200,000 CAD", (144000, 200000, "CAD", "year")),
            ("Our cash compensation is $136,552/yr - $165,692/yr in Denver", (136552, 165692, "USD", "year")),
            ("Compensation Range: $30.00/hour - $48.00/hour", (30, 48, "USD", "hour")),
            ("Salary Range: USD $20.00 - USD $25.00 /Hr.", (20, 25, "USD", "hour")),
            ("the compensation range is $7000 - $12000 USD per month", (7000, 12000, "USD", "month")),
            ("Salary: $85000 per year", (85000, 85000, "USD", "year")),
            ("Salary: C$90,000 - C$110,000 per year", (90000, 110000, "CAD", "year")),
        ):
            self.assertEqual(self.read(text), want, text)

    def test_brazilian_real_is_not_a_dollar(self):
        self.assertEqual(self.read("Annual base salary range: R$347.900 — R$391.400 BRL"), (347900, 391400, "BRL", "year"))
        self.assertEqual(self.read("Salary: R$ 3.500,00 per month"), (3500, 3500, "BRL", "month"))


class TestAmountsWrittenWithACodeOrInLakhs(unittest.TestCase):
    read = TestBothEndsOfARangeAreRead.read

    def test_indian_and_code_first_pay(self):
        for text, want in (
            ("Stipend: INR 30,000 per month", (30000, 30000, "INR", "month")),
            ("Salary: 15,000 - 20,000 INR per month", (15000, 20000, "INR", "month")),
            ("Stipend Rs. 10,000 pm", (10000, 10000, "INR", "month")),
            ("Rs 25000/- per month stipend", (25000, 25000, "INR", "month")),
            ("CTC: 6-8 LPA", (600000, 800000, "INR", "year")),
            ("Package 6 LPA to 8 LPA", (600000, 800000, "INR", "year")),
            ("Salary: 3.5 to 4.5 Lacs p.a.", (350000, 450000, "INR", "year")),
            ("Salary range USD 90,000 - 110,000", (90000, 110000, "USD", "year")),
            ("Salary AED 8,000 - 10,000 per month", (8000, 10000, "AED", "month")),
        ):
            self.assertEqual(self.read(text), want, text)

    def test_other_money_is_not_pay(self):
        for text in ("We manage USD 90,000,000 in assets", "Joining bonus of INR 50,000", "Insurance cover of INR 5 lakhs",
                     "A network of 40 lakh+ retailers", "loan offerings from INR 50,000 to INR 5 lakh, competitive salary",
                     "managed a monthly budget upwards of INR 50 lakhs", "sellers saved over Rs 2 Billion",
                     "maintain the forward book (~32 tranches, ~USD 160 Mn)",
                     "A stipend of 25k per month"):        # no currency stated, so none is claimed
            self.assertIsNone(parse_compensation(text), text)


class TestFormattingNeverInventsAnything(unittest.TestCase):
    def test_none_renders_as_empty(self):
        self.assertEqual(format_compensation(None), "")

    def test_annual_range_is_abbreviated(self):
        self.assertEqual(
            format_compensation({"min": 150000, "max": 175000,
                                 "currency": "USD", "period": "year"}),
            "$150k – $175k/yr")

    def test_hourly_keeps_precision(self):
        self.assertEqual(
            format_compensation({"min": 15.15, "max": 18.15,
                                 "currency": "USD", "period": "hour"}),
            "$15.15 – $18.15/hr")

    def test_monthly_pay_is_not_rounded_to_thousands(self):
        self.assertEqual(
            format_compensation({"min": 2890, "max": 3500,
                                 "currency": "EUR", "period": "month"}),
            "€2,890 – €3,500/mo")

    def test_a_single_figure_is_not_rendered_as_a_range(self):
        self.assertEqual(
            format_compensation({"min": 124000, "max": 124000,
                                 "currency": "USD", "period": "year"}),
            "$124k/yr")


class TestTheFabricatedBenchmarkStaysDeleted(unittest.TestCase):
    """It was a table of invented ranges labelled as levels.fyi data, called from
    nowhere - the same class of fabricated per-job metadata that was already stripped
    from the job cards once."""

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_the_module_is_gone(self):
        self.assertFalse(os.path.exists(os.path.join(self.ROOT, "levels_fyi_benchmark.py")))

    def test_nothing_imports_it(self):
        """Checks for a real import, not a mention - compensation.py's own docstring
        names the module while explaining why it was deleted."""
        import glob
        import re as _re
        pat = _re.compile(r"^\s*(?:import\s+levels_fyi_benchmark"
                          r"|from\s+levels_fyi_benchmark\s+import)", _re.M)
        for path in glob.glob(os.path.join(self.ROOT, "*.py")):
            src = open(path, encoding="utf-8").read()
            self.assertIsNone(pat.search(src), os.path.basename(path))

    def test_pay_is_never_marked_inferred(self):
        """Stated pay is a quote, not a deduction, so it must not be added to
        `inferred_signals` - that list drives the "estimated" chip, and pay is the one
        number that must never carry a hedge it doesn't need or lose one it does."""
        src = open(os.path.join(self.ROOT, "scraper.py"), encoding="utf-8").read()
        i = src.index("comp = compensation.parse_compensation(")
        block = src[i:i + 700]
        self.assertNotIn("inferred.append", block)


if __name__ == "__main__":
    unittest.main()


class TestTheTwoWrongNumbersItPutOnProduction(unittest.TestCase):
    """Both were caught by inspecting real parsed rows rather than trusting the suite.

    They are the reason this module exists at all: a wrong salary is the most damaging
    number this product can show, and both of these were wrong by a wide margin.
    """

    AIRBNB = ("The pay range shown below is monthly, is subject to change and may be "
              "modified in the future. Mexico Monthly Pay Range $43,500 - $48,333 MXN "
              "Offices: Mexico City, Mexico")

    TRIO = ("Christmas Closure 2 weeks paid personal/sick time Health, Dental, Vision & "
            "Life Insurance premiums paid by TRIO Flexible working hours Monthly internet "
            "allowance Up to 5% RRSP Matching Program Pay Range $105,000.00 to "
            "$140,000.00 annually - Salary to be influenced by the education, experience")

    def test_a_trailing_iso_code_beats_the_dollar_sign(self):
        """Stored as 43,500 USD/month - about 23x the truth. "$" is not a currency, it is
        a family of them, and $43,500 MXN/month is roughly 2,500 USD, entirely normal for
        the role and country."""
        c = parse_compensation(self.AIRBNB)
        self.assertIsNotNone(c)
        self.assertEqual(c["currency"], "MXN")
        self.assertEqual((c["min"], c["max"], c["period"]), (43500.0, 48333.0, "month"))

    def test_a_non_usd_salary_is_not_discarded_as_implausible(self):
        """The corollary: once the currency is right, the plausibility bounds have to be
        right for that currency, or an ordinary Mexican salary gets thrown away."""
        self.assertIsNotNone(parse_compensation(self.AIRBNB))

    def test_the_period_word_next_to_the_figure_wins(self):
        """Stored as $105,000-$140,000 per MONTH. "annually" sits immediately after the
        range; "Monthly internet allowance" is a benefits bullet further up. The first
        version returned whichever pattern appeared first in the list, so month beat
        year regardless of distance."""
        c = parse_compensation(self.TRIO)
        self.assertIsNotNone(c)
        self.assertEqual(c["period"], "year")
        self.assertEqual((c["min"], c["max"], c["currency"]), (105000.0, 140000.0, "USD"))

    def test_a_qualifier_after_the_amount_beats_an_equidistant_one_before(self):
        """"$120,000 annually" is the normal phrasing; a word trailing the figure is
        describing it."""
        c = parse_compensation("hourly rate review. Salary $120,000 annually")
        self.assertIsNotNone(c)
        self.assertEqual(c["period"], "year")


class TestAQualifierMustBeNextToTheNumber(unittest.TestCase):
    """Third variant of the period bug, from a live posting:

        "Salary: $75,000- $85,000  Medical, Dental, Vision, and Life Insurance  Fully
         remote, full-time position  Monthly work-from-home stipend  Generous paid time
         off"

    "Monthly" is ~85 characters away and belongs to a benefits bullet, but it was the
    only period word in the window - so proximity alone still chose it and stored an
    $85,000 ANNUAL salary as monthly. A word only qualifies a number it is next to.
    """

    SCALEMEDIA = ("What We Offer Salary: $75,000- $85,000 Medical, Dental, Vision, and "
                  "Life Insurance Fully remote, full-time position Monthly "
                  "work-from-home stipend Generous paid time off program")

    def test_a_distant_period_word_does_not_win(self):
        c = parse_compensation(self.SCALEMEDIA)
        self.assertIsNotNone(c)
        self.assertEqual(c["period"], "year")
        self.assertEqual((c["min"], c["max"]), (75000.0, 85000.0))

    def test_an_adjacent_period_word_still_wins(self):
        """The guard must not break the phrasings that made it necessary."""
        c = parse_compensation("Mexico Monthly Pay Range $43,500 - $48,333 MXN")
        self.assertEqual(c["period"], "month")
        self.assertEqual(c["currency"], "MXN")

    def test_a_six_figure_monthly_salary_is_not_plausible_in_usd(self):
        """Belt and braces behind the distance rule."""
        self.assertIsNone(parse_compensation("Salary: $150,000 per month"))
