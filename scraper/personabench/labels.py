"""Gold judgments.

One JSON object per line, in personabench/labels/*.jsonl:

    {"persona": "engineering:new_grad:home", "job_id": 123, "eligible": true, "grade": 2,
     "by": "human:alice" | "llm:<model>@<rubric version>", "note": "...", "at": "2026-11-27"}

Labels come from people, or from an LLM run offline as a first-pass annotator against
RUBRIC.md, with a person adjudicating every disagreement and a 10% random audit. An LLM is
never called by the product; it only ever writes these files. When a human label and an LLM
label disagree, the human label wins; between two humans, the later one wins.
"""
import glob
import json
import os

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "labels")


def load(pattern: str = None) -> dict:
    """{(persona, job_id): label}"""
    out = {}
    paths = sorted(glob.glob(pattern or os.path.join(HERE, "*.jsonl")))
    for path in paths:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                lab = json.loads(line)
                key = (lab["persona"], int(lab["job_id"]))
                prev = out.get(key)
                if prev and str(prev.get("by", "")).startswith("human") and not str(lab.get("by", "")).startswith("human"):
                    continue
                out[key] = lab
    return out


def validate(lab: dict) -> list:
    """Problems with one label object (empty list = valid). Used by the labelling routine and CI."""
    errs = []
    for k in ("persona", "job_id", "eligible", "grade", "by"):
        if k not in lab:
            errs.append(f"missing {k}")
    if errs:
        return errs
    if not isinstance(lab["eligible"], bool):
        errs.append("eligible must be true/false")
    if lab["grade"] not in (0, 1, 2):
        errs.append("grade must be 0, 1 or 2")
    if not isinstance(lab["job_id"], int):
        errs.append("job_id must be an integer")
    if not str(lab["by"]).startswith(("human:", "llm:")):
        errs.append("by must start with human: or llm:")
    if lab["eligible"] is False and lab["grade"] != 0:
        errs.append("an ineligible role is grade 0")
    return errs
