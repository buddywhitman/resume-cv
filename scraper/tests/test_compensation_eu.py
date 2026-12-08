"""Pay written the German, French, Dutch, Spanish and Polish way.

The parser read only symbol-first amounts with comma thousands beside English pay words, so
Germany showed pay on 2.8% of postings and France 0.9%. Most wording below is lifted from
live postings. The rejections matter as much as the matches: these postings put bonuses,
subsidies and company turnover in the same currency as pay.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compensation import parse_compensation  # noqa: E402


def q(text):
    c = parse_compensation(text)
    return (c["min"], c["max"], c["currency"], c["period"]) if c else None


class Cases(unittest.TestCase):
    def check(self, cases):
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(q(text), want)


def eur(lo, hi, period):
    return (float(lo), float(hi), "EUR", period)


class TestGerman(Cases):
    def test_formats(self):
        self.check([
            ("Gehalt: 55.000 € - 65.000 € brutto pro Jahr", eur(55000, 65000, "year")),
            ("Das Jahresgehalt beträgt EUR 55.000 brutto.", eur(55000, 55000, "year")),
            ("Wir bieten ein Bruttomonatsgehalt von 3.500 Euro.", eur(3500, 3500, "month")),
            ("Stundenlohn 15,50 € brutto", eur(15.5, 15.5, "hour")),
            ("Gehalt ab 3.500 € m/w/d pro Monat", eur(3500, 3500, "month")),
            ("Gehalt ab € 3.802,93 brutto pro Monat auf Basis 38,5 h/Woche",
             eur(3802.93, 3802.93, "month")),
            ("Das Mindestgehalt beträgt € 3.000,- brutto pro Monat", eur(3000, 3000, "month")),
            ("Dieses beträgt 32.144,00 EUR brutto pro Jahr für 38,5h/Woche (Kollektivvertrag)",
             eur(32144, 32144, "year")),
            ("Einstiegsgehalt zwischen 3.200,00 € und 3.700,00 € pro Monat",
             eur(3200, 3700, "month")),
            ("Zielgehalt liegt monatlich bei EUR 2.750,- brutto. Es besteht aus einem "
             "Grundgehalt von EUR 1.950,- brutto", eur(2750, 2750, "month")),
            ("Attraktives Gehalt & Bonus 1.419 € brutto im Monat (bei 20 Stunden)",
             eur(1419, 1419, "month")),
            ("Wir bieten dir 55.000 € brutto pro Jahr.", eur(55000, 55000, "year")),
            ("zusätzliche Netto-Spesen. Unsere Einstiegsstufe liegt aktuell bei € 2.950,00 "
             "brutto pro Monat", eur(2950, 2950, "month")),
            ("Ein Jahresbruttogehalt inkl. Prämie von € 55.000,--", eur(55000, 55000, "year")),
            ("Dank übertariflicher Bezahlung - 15,14 €/Std.+ (2,50 €/Std. Zulagen)",
             eur(15.14, 15.14, "hour")),
        ])


class TestFrench(Cases):
    def test_formats(self):
        self.check([
            ("Rémunération : 35 000 € à 40 000 € brut annuel", eur(35000, 40000, "year")),
            ("Salaire de 2 100 euros brut par mois", eur(2100, 2100, "month")),
            ("Rémunération : 35 000 € à 40 000 € brut annuel",
             eur(35000, 40000, "year")),
            ("Salaire : entre 14 et 15€ brut/heure", eur(14, 15, "hour")),
            ("Un salaire à l’embauche de 1 992,17 € brut ; Prime logistique",
             eur(1992.17, 1992.17, "month")),
            ("Salaire : 1 600€ mensuel de base 13ème mois Indemnité nourriture",
             eur(1600, 1600, "month")),
            ("Gratification : 1800 € brut / mois", eur(1800, 1800, "month")),
            ("Rémunération : 45 - 55k € selon profil", eur(45000, 55000, "year")),
        ])


class TestDutchSpanishPolish(Cases):
    def test_dutch(self):
        self.check([
            ("Wij belonen je met een salaris tussen 3190 en 3304 euro bruto per maand",
             eur(3190, 3304, "month")),
            ("met een salaris van € 2.890 bruto per maand (obv 38 uur), een gegarandeerde "
             "bonus van €200 per maand", eur(2890, 2890, "month")),
            ("Een vast maandsalaris van € 2890,- (obv 38uur)", eur(2890, 2890, "month")),
        ])

    def test_dutch_range_joined_by_en(self):
        self.check([("💰 € 19,22 en € 22,55 bruto per uur exclusief toeslagen",
                     eur(19.22, 22.55, "hour"))])

    def test_four_weekly_pay_is_not_relabelled(self):
        """"per 4 weken" is neither a week nor a month."""
        self.check([
            ("Een salaris van €5.000 tot €6.000,- per vier weken", None),
            ("Salaris tussen €3.011 en €3.400 bruto per 4 weken", None),
        ])

    def test_spanish(self):
        self.check([
            ("Salario: 9,72 € brutos/hora, según Convenio Colectivo", eur(9.72, 9.72, "hour")),
            ("Salario: 20-23.000 € Bruto/año + 10% variable", eur(20000, 23000, "year")),
            ("Rango salarial: 18.000 - 19.000€ brutos al año.", eur(18000, 19000, "year")),
            ("Beca mensual: 800€ brutos /mes", eur(800, 800, "month")),
        ])

    def test_polish(self):
        self.check([
            ("Wynagrodzenie: 8 000 - 10 000 zł brutto miesięcznie",
             (8000.0, 10000.0, "PLN", "month")),
            ("Wynagrodzenie od 9.000 do 12.000 PLN brutto", (9000.0, 12000.0, "PLN", "month")),
            ("Stawka godzinowa: 31,50 zł brutto", (31.5, 31.5, "PLN", "hour")),
        ])


class TestEnglishInEuros(Cases):
    def test_formats(self):
        self.check([
            ("€60,000 - €70,000 per annum salary", eur(60000, 70000, "year")),
            ("The salary for this position starts at EUR 55.000 per year",
             eur(55000, 55000, "year")),
            ("The internship allowance is €750 gross per month", eur(750, 750, "month")),
        ])

    def test_dot_thousands_are_not_read_as_decimals(self):
        """"€ 45.500" used to come out as 45.50 an hour."""
        self.check([("Salary: € 45.500", eur(45500, 45500, "year"))])


class TestWhatIsNotPay(Cases):
    def test_bonuses_and_benefits(self):
        self.check([(t, None) for t in (
            "Zusätzlich zum Gehalt erhältst du einen Willkommensbonus von EUR 1.500,- brutto.",
            "Du kannst zusätzliche Verkaufsprämien über 2.000 € verdienen",
            "Attraktives Gehalt und 50 € monatlicher Zuschuss für ÖPNV oder Internet",
            "Faires Gehalt, Weiterbildungsbudget von 1.500 € pro Jahr",
            "Salaire attractif, prime de 1 000 € par an et tickets restaurant 9 €",
            "Rémunération attractive. Indemnités nourriture (8,70 € bruts par journée)",
            "Salaris: marktconform. Bij tekenen van het contract ontvang je een bonus van € 1.000 netto",
            "Salario competitivo. Ticket Restaurant: 220€ per month",
            "Plus Idioma : 127,59 € brutos/mensual",
            "Salaris volgens cao. Complexiteitstoeslag van €7,30 bruto per uur.",
            "Competitive salary, €2K relocation allowance if moving to Paris",
            "Salary reviews yearly. Mobile Device Grant of 400 EUR",
            "You receive 800 € as expense reimbursement per month.",
            "Competitive compensation and life insurance cover of €50,000",
            "We pay for your €1.500 learning budget",
        )])

    def test_company_figures_and_project_sizes(self):
        self.check([(t, None) for t in (
            "Gute Bezahlung. Wir erzielen einen Umsatz von 4,3 Milliarden Euro.",
            "Rémunération : selon profil. Chiffre d'affaires de 78 milliards d’euros.",
            "salary and benefits at a company with revenue of €4.3 billion",
            "Goed salaris. Grotere projecten van € 100.000 en meer",
            "Attraktives Gehalt. Du verantwortest ein Budget von 250.000 € pro Jahr",
        )])

    def test_no_figure_or_no_way_to_know_the_period(self):
        self.check([(t, None) for t in (
            "Wir bieten ein attraktives Gehalt.",
            "Gehalt: 50 €",
            "Salaire : 10 000 €",
            "Der Eintritt kostet 25 €.",
        )])

    def test_salary_after_an_apprenticeship_is_not_this_jobs_pay(self):
        self.check([
            ("Vergütung: 1. Jahr: 1.155,00 € / Monat. Nach deiner Ausbildung wartet ein "
             "Einstiegsgehalt zwischen 3.200,00 € und 3.700,00 € pro Monat",
             eur(1155, 1155, "month")),
        ])


if __name__ == "__main__":
    unittest.main()
