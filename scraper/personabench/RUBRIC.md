# PersonaBench labelling rubric (r1)

You see one persona and one job posting. Answer two questions, in this order.

## 1. Eligible? (`eligible`: true / false)

False only when the posting itself says something that rules this person out:

- a degree above theirs that it **requires** (not "preferred", not "or equivalent experience");
- years of experience above their range by more than a year, stated as a requirement;
- a seniority stated in the title (Senior, Lead, Principal, Director, Head of, Staff engineer)
  for a student or someone with at most two years;
- an internship for someone already working with a year or more; a new-grad programme for
  someone with two or more years;
- a place they are not authorised to work, when the posting does not offer sponsorship or
  global hiring and the persona needs it;
- a licensed profession they do not hold (physician, nurse, lawyer, pharmacist, vet).

If the posting is silent on a requirement, the persona is eligible. A guess is never a reason.

## 2. How interested? (`grade`: 0 / 1 / 2)

- **2**: one of the fields they picked, in a place they named (or remote and open to them),
  at their level. They would apply today.
- **1**: close: a neighbouring field, the same field elsewhere they could work, or a level
  one step off. They might apply.
- **0**: they would scroll past it.

Write a short `note` whenever the answer is not obvious from the title.
