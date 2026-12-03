"""PersonaBench: the feed measured per persona, not on average (docs/personabench.md).

    grid.py     the persona grid: 15 field roots x 6 career stages, each with a home country,
                a work-authorisation situation and a field of study, plus the hand-written
                personas in tests/personas.py.
    oracle.py   a row-by-row eligibility judge written from the product's stated rules, kept
                independent of feed_index's vectorised implementation so the two check each
                other, and the proxy interest grade used until gold labels exist.
    metrics.py  Leak@k, eligible recall, nDCG@k, interest inversions, ECE.
    labels.py   gold judgments (JSONL) from people or an offline LLM annotator, never prod.
    run.py      builds the index from a database, runs every persona, writes the report.
    sample.py   exports labelling packets (persona + posting + description) for judging.
"""
