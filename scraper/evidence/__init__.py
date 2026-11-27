"""EvidenceRank, layers 1-2 (see docs/evidencerank.md).

A posting is read as a ledger of typed evidence instead of a bag of keywords:

  zones.py      L1  which part of the posting a sentence is in (requirements, nice to have,
                    benefits, about the company, legal), so a degree under "Nice to have" or a
                    word in the EEO footer is not read as a requirement.
  cues.py       L2  negation and modality, one mechanism for every field: "not required",
                    "preferred", "a plus", "or equivalent experience", "new grads encouraged".
  atoms.py      L2  the evidence atoms themselves (education, years, entry-open) with their
                    polarity, modality, zone and span.
  reconcile.py      applies the atoms to what the regex tagger decided, only ever in the
                    direction of *not excluding* someone the employer said may apply.
  variants.py       typo-tolerant rescue for titles no taxonomy phrase matched.
  boilerplate.py    employer-contrastive boilerplate: sentences an employer repeats across
                    most of its postings say nothing about any one job.

Everything here is deterministic and pure-Python: no model, no network, no database.
"""
from .atoms import Evidence, extract  # noqa: F401
from .reconcile import reconcile  # noqa: F401

VERSION = "er-0.1"
