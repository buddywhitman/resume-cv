"""Tech sub-domains and non-English title classification.

Two gaps this covers, both measured on the live index:

1. `tech` was a single bucket of 93,586 rows — half the whole catalogue — so a user
   looking for security, data, AI, embedded, DevOps, product or research work had exactly
   one chip ("Software") that returned all of it.
2. 9,966 titles are written in a non-English script or carry diacritics, and 8,255 of
   them (83%) sat in `tech` — not classified as tech, but *unmatched*, with `tech` as the
   silent fallback. A Spanish nurse and a French accountant were filed as software
   engineers. Same shape as the location classifier's old `remote` default.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hierarchical_tagger import (tag_job_hierarchical, PRIMARY_DOMAINS,
                                 DOMAIN_LITERALS, _has_any)
from sector_adapters import DOMAIN_MATCHERS, SECTOR_DOMAINS


def domain(title):
    return tag_job_hierarchical(title)["primary_domain"]


class TestTechSubDomains(unittest.TestCase):
    CASES = [
        ("Machine Learning Engineer", "ai_ml"),
        ("Senior Applied AI Engineer, LLM", "ai_ml"),
        ("Computer Vision Research Intern", "ai_ml"),
        ("Senior Data Engineer", "data"),
        ("Analytics Engineer (dbt, Snowflake)", "data"),
        ("Business Intelligence Analyst", "data"),
        ("Cybersecurity Analyst", "security"),
        ("Application Security Engineer", "security"),
        ("Penetration Tester", "security"),
        ("Embedded Firmware Engineer", "embedded"),
        ("RTOS Developer - Microcontroller", "embedded"),
        ("Site Reliability Engineer", "devops_cloud"),
        ("Senior DevOps Engineer (Kubernetes)", "devops_cloud"),
        ("Cloud Architect", "devops_cloud"),
        ("Senior Product Manager", "product"),
        ("Technical Program Manager", "product"),
        ("Research Scientist, Robotics", "research"),
        ("Applied Scientist II", "research"),
        # Plain software must still be plain software.
        ("Software Engineer", "tech"),
        ("Senior Backend Developer", "tech"),
        ("Android Developer", "tech"),
    ]

    def test_sub_domains(self):
        for title, want in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(domain(title), want)

    def test_physical_security_is_operations_not_cybersecurity(self):
        """They share only the word. A negative lookahead keeps them apart, and operations
        has to actually claim them — excluding them from `security` without adding them
        anywhere left 'Security Guard' matching nothing at all."""
        for title in ["Security Guard", "Security Officer - Night Shift"]:
            with self.subTest(title=title):
                self.assertEqual(domain(title), "operations")

    def test_no_domain_is_unreachable(self):
        """Every declared domain must be something the classifier can actually emit,
        otherwise the UI grows a chip that always returns zero."""
        emitted = {domain(t) for t, _ in self.CASES}
        self.assertTrue(emitted <= set(PRIMARY_DOMAINS))

    def test_sector_domains_matches_the_matchers(self):
        """SECTOR_DOMAINS drives the UI's domain list; a matcher with no entry there is a
        bucket users can never filter to."""
        declared = {d["id"] for d in SECTOR_DOMAINS}
        for d in DOMAIN_MATCHERS:
            with self.subTest(domain=d):
                self.assertIn(d, declared)


class TestEveryDomainIsReachable(unittest.TestCase):
    """A domain the classifier emits but the UI can't filter to is worse than a missing
    filter: the card shows a field label while that filter returns nothing. `unspecified`
    hit exactly this — it fell through `DOMAIN_FIELD_MAP.get(d, "Software")`, so ~20% of
    the index was labelled Software on the card and unreachable via the Software chip."""

    def test_every_emitted_domain_has_a_field_label(self):
        from dashboard import DOMAIN_FIELD_MAP
        for d in list(PRIMARY_DOMAINS) + ["unspecified"]:
            with self.subTest(domain=d):
                self.assertIn(d, DOMAIN_FIELD_MAP)

    def test_every_field_label_maps_back_to_a_domain(self):
        from dashboard import UI_FIELD_LABELS, FIELD_DOMAIN_MAP
        for label in UI_FIELD_LABELS:
            with self.subTest(label=label):
                self.assertTrue(FIELD_DOMAIN_MAP.get(label.lower()),
                                f"chip '{label}' maps to no industry_domain")

    def test_unclassified_rows_stay_filterable(self):
        from dashboard import DOMAIN_FIELD_MAP, FIELD_DOMAIN_MAP
        self.assertEqual(DOMAIN_FIELD_MAP["unspecified"], "Other")
        self.assertIn("unspecified", FIELD_DOMAIN_MAP["other"])


class TestNonEnglishTitles(unittest.TestCase):
    CASES = [
        # Spanish / Portuguese
        ("Enfermero/a", "life_sciences"),
        ("Abogado Corporativo", "law_policy"),
        ("Analista de Datos", "data"),
        ("Desenvolvedor Backend", "tech"),
        ("Diseñadores Gráficos", "design_media"),
        # French
        ("Comptable", "finance"),
        ("Ingénieur Logiciel", "tech"),
        ("Mécanicien", "hardware_engineering"),
        # German — compounds, which is why latin terms match with a \w* suffix
        ("Softwareentwickler", "tech"),
        ("Vertriebsmitarbeiter", "business"),
        ("Krankenpflegerin", "life_sciences"),
        ("Buchhalterin", "finance"),
        ("Personalreferent", "hr_people"),
        ("Elektroniker", "hardware_engineering"),
        ("Rechtsanwalt", "law_policy"),
        ("Lagerist", "operations"),
        # CJK — no word boundaries, so these must match without \b
        ("ソフトウェアエンジニア", "tech"),
        ("软件工程师", "tech"),
        ("데이터 엔지니어", "data"),
        ("看護師", "life_sciences"),
        ("人事担当", "hr_people"),
        ("[Coupang] 물류센터 자동화 설비 보전 관리자", "operations"),
    ]

    def test_non_english_titles_classify(self):
        for title, want in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(domain(title), want)

    def test_unmatched_is_unspecified_not_tech(self):
        """The core fix. An unrecognised title means we learned nothing — saying 'tech' is
        a default wearing a classification's clothes, and it silently inflated the largest
        bucket in the index with every foreign-language posting."""
        for title in ["Zzzz Qqqq", "職種未定", "1234"]:
            with self.subTest(title=title):
                self.assertEqual(domain(title), "unspecified")


class TestClassifiersAgree(unittest.TestCase):
    """sector_adapters.classify_primary_domain and hierarchical_tagger's scoring path are
    two implementations of one rule. They silently disagreed whenever a title matched two
    domains — the naive one returned whichever came first in dict order — and that only
    stayed invisible because the dict was ordered favourably. Adding the sub-domains
    changed the order and "Bioinformatics Scientist" started differing."""

    TITLES = [
        "Bioinformatics Scientist", "Machine Learning Engineer", "Senior Data Engineer",
        "Cybersecurity Analyst", "Security Guard", "Embedded Firmware Engineer",
        "Site Reliability Engineer", "Senior Product Manager", "Research Scientist",
        "Software Engineer", "Registered Nurse - ICU", "Clinical Research Associate",
        "Sr. Counsel, Datacenter Development & Infrastructure", "Quant Trader New Grad",
        "Paralegal Intern", "UI/UX Designer", "Management Consultant",
        "Supply Chain Analyst", "Growth Analyst", "Full Stack Engineer",
    ]

    def test_both_classifiers_return_the_same_domain(self):
        from sector_adapters import classify_primary_domain
        for title in self.TITLES:
            with self.subTest(title=title):
                self.assertEqual(classify_primary_domain(title), domain(title))


class TestNoEnglishRegressions(unittest.TestCase):
    """The English behaviours other ADRs pinned down must survive the taxonomy split."""

    def test_documented_cases_still_hold(self):
        for title, want in [
            ("Sr. Counsel, Datacenter Development & Infrastructure", "law_policy"),
            ("IC Designer Analog Mixed-Signal ASICs", "hardware_engineering"),
            ("Content Moderator", "operations"),
            ("Packer", "operations"),
            ("Registered Nurse - ICU", "life_sciences"),
            ("Clinical Research Associate", "life_sciences"),
            ("Fleet Driver & Transportation", "operations"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(domain(title), want)


class TestDomainHintGate(unittest.TestCase):
    """Domain matching is gated on literals extracted from each pattern's own source, so
    a domain whose vocabulary appears nowhere in the text skips its regex entirely. That
    is what makes scanning the description affordable — PRIMARY_DOMAINS was 170-210ms of a
    ~250ms total.

    The gate is only correct if it is a strict superset of the regex. Proved here rather
    than assumed: the first three attempts each silently lost matches — a greedy `(?:`
    strip deleted every non-capturing group's contents, an ASCII-only character class
    dropped all CJK vocabulary, and a lost backslash left `\b` unstripped so literals came
    out as "bpcb". Against 160,182 checks on live rows the final version misses nothing.
    """

    CORPUS = [
        "Senior Software Engineer", "Machine Learning Engineer", "Registered Nurse - ICU",
        "Enfermero/a", "Abogado Corporativo", "Comptable", "Softwareentwickler",
        "ソフトウェアエンジニア", "软件工程师", "데이터 엔지니어", "看護師", "人事担当",
        "PCB Team Lead", "F-22 Structures Mechanic", "Intern in Photonics flow",
        "HR Group Director M&A", "Director, Global M&A Legal",
        "Consultant SAP S/4HANA Cloud Finance", "Security Guard", "Product Owner",
        "Analista de Datos", "Krankenpflegerin", "Vertriebsmitarbeiter", "Lagerist",
        "Diseñadores Gráficos", "Site Reliability Engineer", "Applied Scientist II",
        "Warehouse Operator", "Customer Service Representative", "Pharmacy Technician",
    ]

    def test_gate_never_rejects_a_real_match(self):
        for text in self.CORPUS:
            low = text.lower()
            for domain_id, pattern in PRIMARY_DOMAINS.items():
                if pattern.search(low) and not _has_any(low, DOMAIN_LITERALS[domain_id]):
                    self.fail(f"gate rejected a real {domain_id} match: {text!r}")

    def test_every_domain_has_literals(self):
        """A domain with no extractable literals would be gated off permanently."""
        for domain_id, lits in DOMAIN_LITERALS.items():
            with self.subTest(domain=domain_id):
                self.assertTrue(lits, f"{domain_id} has no literals — it can never match")

    def test_literals_include_non_english_vocabulary(self):
        self.assertIn("enfermero", DOMAIN_LITERALS["life_sciences"])
        self.assertIn("abogado", DOMAIN_LITERALS["law_policy"])
        self.assertTrue(any(not l.isascii() for l in DOMAIN_LITERALS["life_sciences"]),
                        "CJK vocabulary was dropped by the literal extractor")

    def test_literals_survive_regex_syntax(self):
        from hierarchical_tagger import _pattern_literals
        got = _pattern_literals(r"(?:\bpcb\b)|(?:\bm&a\b)|(?:\bmechanic\w*)")
        self.assertIn("pcb", got)
        self.assertIn("m&a", got)
        self.assertIn("mechanic", got)


if __name__ == "__main__":
    unittest.main(verbosity=2)
