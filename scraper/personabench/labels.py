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
