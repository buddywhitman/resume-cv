"""Sponsorship is "stated, never estimated". A false "sponsors" sends someone to apply for a
job they cannot legally take, so it is the failure these cases guard hardest against: an offer
needs the employer to say it, and a mention, a question or a duty is not an offer.

The wording below is from live postings that were published as "Sponsors visa (stated)" on
2026-12-07, plus the true positives that must survive the fix.
"""
import unittest

from hierarchical_tagger import tag_job_hierarchical
from retag_jobs import visa_row


def visa(description, title="Software Engineer"):
    return tag_job_hierarchical(title, description, "")["visa_supported"]


class Refusals(unittest.TestCase):
    CASES = {
        "gm": "GM does not provide immigration-related sponsorship for this role. Do not apply for "
              "this role if you will need GM immigration sponsorship now or in the future. This "
              "includes direct company sponsorship, entry of GM as the immigration employer of "
              "record on a government form, and any work authorization requiring a written "
              "submission or other immigration support from the company (e.g., H1-B, OPT, STEM OPT "
              "extension, CPT, TN, J-1, etc.).",
        "aecom": "This role does not provide Work Authorization / Visa sponsorship.",
        "swiss_re": "This position is not eligible for full-time telework/remote, relocation "
                    "assistance or visa sponsorship.",
        "roblox": "Roblox is not able to sponsor new employment visas for this position, or support "
                  "future H-1B sponsorship at this time.",
        "mott_macdonald": "Unfortunately, we are not currently offering sponsorship to candidates.",
        "after_the_noun": "Visa sponsorship for this position is not currently available.",
        "curly_apostrophe": "We aren’t able to offer visa sponsorship.",
        "wont": "The company won't be providing H-1B sponsorship.",
        "label_on_two_lines": "Visa Sponsorship:\nNo",
        "unavailable": "Immigration sponsorship is unavailable for this opening.",
        "neither": "We can offer neither relocation nor visa sponsorship.",
        "pwc_field": "Travel Requirements Not Specified Available for Work Visa Sponsorship? No "
                     "Government Clearance Required? No",
        "flex_field": "Is Sponsorship Available? No",
        "support_field": "Employment Type: W-2 \u30fbVisa Support: No \u30fbWorking Hours: Standard",
        "fiserv": "Individuals with temporary visas including, but not limited to, H-1B, or any "
                  "candidate requiring sponsorship, now or in the future, will not be considered.",
        "teaching_vacancies": "Visa sponsorship Visas cannot be sponsored",
        "baxter": "We are un-able to sponsor or take over sponsorship of an employment visa at this time.",
        "gp_practice": "We are unable to support candidates requiring a skilled worker visa for this post.",
    }

    def test_refusals_are_false(self):
        for name, text in self.CASES.items():
            with self.subTest(name):
                self.assertIs(visa(text), False)


class NotAStatement(unittest.TestCase):
    """Mentions that say nothing about what this employer will do: unknown, never "sponsors"."""

    CASES = {
        "form_question": "Will you now or in the future require sponsorship for employment visa "
                         "status (e.g., H-1B)?",
        "form_question_short": "Do you require visa sponsorship?",
        "form_question_authorised": "Are you legally authorized to work in the United States "
                                    "without sponsorship?",
        "hr_duty": "Requirements: 5+ years of HR experience, including H-1B, STEM OPT and green "
                   "card processing.",
        "hr_duty_support": "Provide immigration support and visa assistance to relocating employees.",
        "hr_duty_manage": "You will manage visa sponsorship for new hires.",
        "bare_h1b": "Familiarity with H1B regulations.",
        "bare_pass": "Process Employment Pass and work permit applications for staff.",
        "bare_visa_name": "Candidates on a Skilled Worker visa, EU Blue Card or STEM OPT.",
        "if_you_need": "Please tell us if you require visa sponsorship.",
        "clearance": "We will sponsor your security clearance.",
        "studies": "Sponsorship is available for professional certifications.",
        "events": "We sponsor local sports teams and community events.",
        "hedge_alone": "We are unable to sponsor visas for every role.",
        "health_plan": "No waiting period for our employer-sponsored health plan.",
        "conditional": "This role may be eligible for visa sponsorship.",
        "form_dropdowns": "-- No answer -- Yes No Will you now or in the future require visa "
                          "sponsorship * -- No answer -- Yes No If you answered yes, explain.",
        "form_field": "Is visa sponsorship available? Yes No",
        "not_all": "Not all of our roles are eligible for visa sponsorship.",
        "green_card_only": "Permanent residency sponsorship is available for current H1-B visa holders.",
        "exec_sponsors": "You will work with senior executives who sponsor these programmes.",
    }

    def test_mentions_are_unknown(self):
        for name, text in self.CASES.items():
            with self.subTest(name):
                self.assertIsNone(visa(text))


class Offers(unittest.TestCase):
    CASES = {
        "anthropic": "Visa sponsorship: We do sponsor visas! However, we aren't able to "
                     "successfully sponsor visas for every role and every candidate. But if we make "
                     "you an offer, we will make every reasonable effort to get you a visa, and we "
                     "retain an immigration lawyer to help with this.",
        "nhs": "Applications from job seekers who require current Skilled worker sponsorship to "
               "work in the UK are welcome and will be considered alongside all other applications.",
        "available": "Visa sponsorship is available for this position.",
        "will_sponsor": "We will sponsor H-1B visas for the right candidate.",
        "we_offer": "We offer visa sponsorship and relocation.",
        "label": "Visa sponsorship: Yes",
        "employment_pass": "Employment Pass will be provided.",
        "eligible": "This post is eligible for Skilled Worker sponsorship.",
        "perk_list": "Relocation and visa sponsorship",
        "pwc_field": "Available for Work Visa Sponsorship? Yes Government Clearance Required? No",
        "teaching_vacancies": "Visa sponsorship Skilled Worker visas can be sponsored",
        "aecom_run_on": "Support project teams with controls platforms and similar systems used across "
                        "the wider programme Additional Information Sponsorship is provided for this role.",
        "borgwarner": "BorgWarner does provide sponsorship for employment visa status based on business need.",
        "opportunities": "H1-B/ Visa Sponsorship Opportunities Available",
        "n26": "A relocation package with visa support for those who need it.",
        "run_on_list": "Healthy lunches Commuter benefits You may bring a dog Paid leave with no "
                       "waiting period Perks galore Additional Information: We do sponsor and take over "
                       "sponsorship of employment visas for this role.",
        "zero_width": "For the right candidate, we will provide assistance with visa sponsorship and "
                      "relocation as required.\u200b\u200b Why you may love working with us",
    }

    def test_offers_are_true(self):
        for name, text in self.CASES.items():
            with self.subTest(name):
                self.assertIs(visa(text), True)

    def test_a_refusal_anywhere_beats_an_offer(self):
        self.assertIs(visa("We offer visa sponsorship for some teams.\n"
                           "This role does not provide visa sponsorship."), False)


class Retag(unittest.TestCase):
    """retag_jobs.py --visa: what a stored row becomes."""

    def row(self, visa_supported):
        return {"title": "IT Site Support Engineer", "location": "Roanoke, Indiana", "company": "General Motors",
                "location_scope": "us", "role_type": "mid", "org_type": "mnc", "employment_type": "full_time",
                "work_arrangement": "on_site", "hires_globally": None, "inferred_signals": ["education"],
                "visa_supported": visa_supported}

    def test_stored_false_positive_becomes_a_refusal(self):
        new = visa_row(self.row(True), Refusals.CASES["gm"])
        self.assertEqual(new, (False, 0.0, "explicit_no", ["education"]))

    def test_a_sponsors_nobody_can_check_drops_to_unknown(self):
        stated, likelihood, basis, signals = visa_row(self.row(True), None)
        self.assertIsNone(stated)
        self.assertNotEqual(basis, "explicit_yes")
        self.assertLess(likelihood, 1.0)
        self.assertIn("visa", signals)

    def test_rows_that_already_agree_are_left(self):
        self.assertIsNone(visa_row(self.row(True), Offers.CASES["available"]))
        self.assertIsNone(visa_row(self.row(False), None))


if __name__ == "__main__":
    unittest.main()
