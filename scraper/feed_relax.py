"""Work-mode vocabulary for the feed.

The feed no longer loosens filters step by step: preferences and filter-pane chips only rank
(dashboard.feed_rank_sql), so the eligible set is never narrowed by them in the first place, and
the one remaining loosening (work authorisation in a small market) lives in
dashboard.build_feed_relaxed.
"""

# Two work modes, not three. What decides whether someone can take a role is whether it needs
# them at an office; "hybrid" and "in office" both do. Older saved answers and labels map here.
WORK_MODE_IDS = {
    "remote": "remote", "work from home": "remote", "wfh": "remote",
    "office": "office", "on_site": "office", "onsite": "office", "on-site": "office",
    "in office": "office", "in-office": "office", "hybrid": "office",
    "in office or hybrid": "office", "office or hybrid": "office",
}


def normalize_work_modes(values) -> list:
    """"remote" / "office" from ids or labels. Anything unrecognised is dropped, never matched.

    A saved answer of "In office" used to reach the query as the literal string and matched
    no row, which alone emptied a feed."""
    out = []
    for v in values or []:
        mode = WORK_MODE_IDS.get(str(v).strip().lower())
        if mode and mode not in out:
            out.append(mode)
    return out
