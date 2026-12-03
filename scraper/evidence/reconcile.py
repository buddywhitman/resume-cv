"""Apply evidence atoms to what the regex tagger decided.

One direction only: an atom may turn a stated requirement into a non-gating one, or open a
role to entry candidates the employer explicitly invited. It never adds a requirement the
tagger did not find and never closes a role. That keeps the change inside the mission's first
rule (absent or soft evidence must never exclude) and means a bug here can only show someone
a role they should not see, which PersonaBench measures, never hide one they can take.

The gate in feed_index / dashboard already admits rows whose education or experience is
marked in `inferred_signals`; reconcile uses those same markers for "stated as a preference",
so both feed engines honour it without a schema change. A dedicated epistemic-type column is
Phase 2 (docs/evidencerank.md).
"""
import taxonomy

from . import cues  # noqa: F401  (re-exported for callers that inspect modality names)
from .atoms import Evidence, extract

_NO_BAR = "high_school"   # the lowest rung of the education ladder: everyone clears it


def _drop(signals: list, *names) -> list:
    return [s for s in signals if s not in names]


def _add(signals: list, name: str) -> list:
    return signals if name in signals else signals + [name]


def reconcile(job, ev: Evidence | None = None) -> Evidence:
    """Mutates `job` (a JobPosting or anything with the same attributes) and returns the
    evidence it acted on, for the trace."""
    if ev is None:
        ev = extract(job.title or "", job.description or "")
    sig = list(job.inferred_signals or [])
    changes = []

    # Education ----------------------------------------------------------------------
    edu = job.education_req or "unspecified"
    if ev.education_policy == "negated" and edu != _NO_BAR:
        job.education_req = _NO_BAR
        sig = _drop(sig, "education", "education_field")
        changes.append(f"education {edu}->{_NO_BAR} (stated not required)")
    elif ev.education_policy == "soft" and edu not in ("unspecified", _NO_BAR):
        if "education" not in sig or "education_field" in sig:
            sig = _add(_drop(sig, "education_field"), "education")
            changes.append(f"education {edu} soft (preferred / or equivalent)")

    # Years and entry-openness ---------------------------------------------------------
    label, _hint, _lead = taxonomy.classify_seniority(job.title or "")
    title_names_level = bool(label) and not getattr(job, "level_inferred", False)
    if not title_names_level:
        if ev.entry_open is True and job.role_type in ("junior", "mid"):
            if job.role_type != "junior" or (job.yoe_min or 0) != 0:
                changes.append(f"level {job.role_type}/{job.yoe_min}->junior/0 (entry candidates invited)")
            job.role_type, job.yoe_min = "junior", 0
            sig = _drop(sig, "experience", "seniority")
        elif ev.years_policy == "soft" and ev.entry_open is not False:
            if "experience" not in sig:
                sig = _add(sig, "experience")
                changes.append(f"years {job.yoe_min} soft (preferred)")
            sig = _add(sig, "seniority")
    job.inferred_signals = sig
    setattr(ev, "changes", changes)
    return ev
