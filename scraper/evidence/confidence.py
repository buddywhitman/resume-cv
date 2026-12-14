"""How sure a tag is: the runner-up and the margin the category vote used to throw away.

EvidenceRank phase 2 starts here. Nothing in this module changes a stored tag or the feed; it
only adds `category` to the evidence trace, so a later calibration step (gold sets, label model)
has the scores to calibrate and PersonaBench can bucket errors by margin.

`basis` says where the winning vote came from: "title" when the title alone carries it (the
employer named the role), "description" when only body text did, "" when nothing matched.
"""
import taxonomy

_TITLE_FLOOR = 10.0     # one title hit at depth 1 (taxonomy._W_TITLE); below it the body text led


def _related(a: str, b: str) -> bool:
    """One is an ancestor of the other: a parent always trails its own leaf, so it is not a rival."""
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def category_confidence(title: str, description: str = "", k: int = 3) -> dict:
    ranked = taxonomy.category_candidates(title or "", description or "", k=max(k, 8))
    if not ranked:
        return {"top": [], "margin": 0.0, "basis": ""}
    best, best_score = ranked[0]
    rivals = [(p, s) for p, s in ranked[1:] if not _related(p, best)]
    margin = round(best_score - (rivals[0][1] if rivals else 0.0), 2)
    title_only = taxonomy.category_candidates(title or "", "", k=1)
    basis = "title" if title_only and title_only[0][1] >= _TITLE_FLOOR else "description"
    return {"top": [[p, s] for p, s in ranked[:k]], "margin": margin, "basis": basis}
