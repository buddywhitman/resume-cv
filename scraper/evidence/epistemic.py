"""Epistemic type per field: was it stated, deduced, or is it unknown?

EvidenceRank's rule is that only *stated* evidence may exclude a person; a deduction may rank but
never gate, and an unknown field says nothing at all. The tagger already knows which is which (it
records `inferred_signals`, leaves placeholders as "unspecified"), but the knowledge was implicit
in several places. This makes it one explicit map stored in the evidence trace, so PersonaBench can
bucket errors by epistemic type and a later calibration can fit each type separately.

Read-only: nothing here changes a stored tag or the feed.
"""
STATED, DEDUCED, UNKNOWN = "stated", "deduced", "unknown"
_EMPTY = ("", "unspecified", "unknown", None)


def epistemic_types(p, category: dict = None) -> dict:
    inferred = set(getattr(p, "inferred_signals", None) or [])
    out = {}

    wa = getattr(p, "work_arrangement", "")
    out["work_arrangement"] = (DEDUCED if "work_arrangement" in inferred
                               else UNKNOWN if wa in _EMPTY else STATED)

    if getattr(p, "visa_supported", None) is not None:
        out["visa"] = STATED
    else:
        out["visa"] = DEDUCED if "visa" in inferred else UNKNOWN

    edu = getattr(p, "education_req", "")
    out["education"] = (DEDUCED if inferred & {"education", "education_field"}
                        else UNKNOWN if edu in _EMPTY else STATED)

    out["experience"] = UNKNOWN if "experience" in inferred else STATED

    role = getattr(p, "role_type", "")
    out["seniority"] = (DEDUCED if "seniority" in inferred
                        else UNKNOWN if role in _EMPTY else STATED)

    out["location_scope"] = UNKNOWN if getattr(p, "location_scope", "") in _EMPTY else STATED

    if not getattr(p, "category_path", ""):
        out["category"] = UNKNOWN
    else:
        # The employer naming the role in the title is a statement; a vote over body text is a deduction.
        out["category"] = STATED if (category or {}).get("basis") == "title" else DEDUCED

    out["salary"] = STATED if getattr(p, "salary_min", None) is not None else UNKNOWN
    return out
