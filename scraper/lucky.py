"""'I'm feeling lucky': the roles furthest from the user's own fields, still open to them.

The feed already applies eligibility (where they can work, visa, level). This module only picks
which eligible roles to show when someone asks for something unexpected: roles whose category sits
outside the fields they chose, ordered from least to most similar to their profile. A role with no
category is left out, because we cannot say it is outside anyone's fields.
"""

LUCKY_ROWS = 15


def _norm(path) -> str:
    return str(path or "").strip().strip("/").lower()


def in_my_fields(category_path, my_categories) -> bool:
    """True when the role's category is one of the user's categories or sits beneath one."""
    cp = _norm(category_path)
    for c in my_categories or []:
        c = _norm(c)
        if c and (cp == c or cp.startswith(c + "/") or c.startswith(cp + "/")):
            return True
    return False


def pick(jobs: list[dict], my_categories, n: int = LUCKY_ROWS) -> list[dict]:
    """The n eligible roles outside the user's fields, least similar first."""
    outside = [j for j in jobs
               if _norm(j.get("category_path")) and not in_my_fields(j.get("category_path"), my_categories)]
    outside.sort(key=lambda j: (j.get("match", 0), j.get("checked_mins", 0)))
    return outside[:n]
