"""Which postings are the same role, decided before a row is written (docs/database.md, "One role, one row").

The feed always hid a job board's re-post of a role the employer lists too, after storing it, tagging it and loading it into
memory. Now it is not stored: the re-post becomes a line in `job_sources`, next to the role it repeats. Two rules, both narrow,
because a wrong merge hides a real opening and a missed one only shows a role twice:

  repost  a job-board copy of a live role on the employer's own board: same employer and title once normalised, and the same
          country, or none stated by the copy.
  copy    the same posting on another board of the same employer: also the same requisition number and the same place.

A copy is judged again at every read, so when the kept row closes, the next read of the other source stores its own.
"""
import hashlib
import re

_CO_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|pvt|private|llc|llp|plc|corp|corporation|co|"
                        r"company|gmbh|ag|sa|bv|nv|pte|pty|srl|sas|oy|ab|as)\b")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_TITLE_NOISE = re.compile(r"\([^)]*\)|\[[^\]]*\]|\b(?:req(?:uisition)?|job|ref)\s*(?:id|no|number)?\s*[#:.]?\s*"
                          r"[a-z0-9-]*\d[a-z0-9-]*|\b(?:id)\s*[#:]?\s*\d+|\b[a-z]?-?\d{4,}\b")


def norm_company(name: str) -> str:
    """'Acme Technologies Pvt. Ltd.' and 'ACME TECHNOLOGIES' read as one employer."""
    s = _NON_ALNUM.sub(" ", (name or "").lower())
    return " ".join(_CO_SUFFIX.sub(" ", s).split())


def norm_title(title: str) -> str:
    """'Data Engineer (Remote) - R12345' and 'data engineer' read as one title."""
    s = _TITLE_NOISE.sub(" ", (title or "").lower())
    return " ".join(_NON_ALNUM.sub(" ", s).split())


def role_key(company: str, title: str):
    """A 64-bit key for "this employer, this title", or None when either says nothing."""
    c, t = norm_company(company), norm_title(title)
    if not c or not t:
        return None
    return int.from_bytes(hashlib.sha1(f"{c}|{t}".encode("utf-8")).digest()[:8], "big", signed=True)


def _text(v) -> str:
    return " ".join(str(v or "").lower().split())


def _countries(row: dict) -> set:
    """Every country a posting is open in: one role in the United States and India holds both, under the scope "multiple"."""
    scope = _text(row["location_scope"])
    return {_text(x) for x in row.get("location_scopes") or []} or ({scope} if scope not in ("", "unspecified") else set())


def match(new: dict, kept: list):
    """(id of the live row that already stands for `new`, "repost" | "copy"), or (None, None).

    new: is_aggregator, location_scope, location_scopes, location, job_id, target_id. kept: rows of the same role_key, the same fields and id."""
    for row in kept:
        if row["is_aggregator"]:
            continue                        # a re-post never stands for anything
        if new["is_aggregator"]:
            # A re-post names one place of a role its employer opens in several, or none at all.
            if _countries(new) <= _countries(row):
                return row["id"], "repost"
        elif (row["target_id"] != new["target_id"] and _text(new["job_id"]) and _text(new["job_id"]) == _text(row["job_id"])
              and _text(new["location"]) == _text(row["location"])):
            return row["id"], "copy"
    return None, None
