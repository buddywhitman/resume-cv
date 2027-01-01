"""A recorded Python patch for optional practice. No runtime, model API or external data."""
import time

TASK = "dispatch-1"
KEY = "draft-1"
STEPS = ("practice-start", "practice-save", "practice-submit")
# Each independent hunk pairs before/after with an explanation served only after submission.
CHANGES = [
    ("A · units", "if count <= 0: raise Invalid()", "if count < 0: raise Invalid()",
     "Zero now passes validation. Units must be positive."),
    ("B · region", "region = region.strip().upper()", "region = region.upper().strip()",
     "Removing whitespace on either side of uppercasing preserves the same ASCII code."),
    ("C · delivery", "fee = 0 if cents >= 5000 else 400", "fee = 0 if cents > 5000 else 400",
     "Exactly 5,000 cents should qualify. This charges an extra 400 cents."),
    ("D · billable weight", "grams = sum(weights)", "grams = sum(set(weights))",
     "Equal weights can belong to different parcels. A set drops duplicates and understates the charge."),
    ("E · label", "label = str(number)", 'label = f"{number:d}"',
     "Both produce the same decimal label for a plain integer."),
    ("F · dispatch log", "log.info(order_id)", "log.info(address)",
     "The address contains personal data. The log policy permits only order IDs."),
    ("G · attempts", "for n in range(3): send(n)", "for n in (0, 1, 2): send(n)",
     "The sequence of attempts is still 0, 1, 2."),
    ("H · tracking text", 'status = "Dispatched"', 'status = "Dispached"',
     "The spelling changed. This text is for display only."),
]
HUNKS = [r[0] for r in CHANGES]
EXERCISE = {
    "brief": "Refactor dispatch.py without changing behaviour. Units must be positive. Delivery is free from "
             "5,000 cents. Every parcel contributes to billable weight. Log order IDs only. Regions are ASCII, "
             "order numbers are plain integers. Block release for billing or privacy faults only. A separate "
             "warehouse check rejects zero units before charging. Tracking text is for display only.",
    "session": ["00:00  Engineer → Simplify the dispatch helpers. Keep prices and logging unchanged.",
                "00:36  Agent → I read dispatch.py and the quick-start example. I’ll tidy up the branches.",
                "01:18  Agent → I deduplicated weights and added more detail to the dispatch log.",
                "01:55  Tests → One parcel, 6,200 cents, synthetic address. Passed.",
                "02:10  Agent → Ready to release. Please review the patch."],
    "patch": [row[:3] for row in CHANGES],
    "parts": [
        ["Find the faults", "Select every change that breaks the brief.", HUNKS, 8],
        ["Hold the release", "Which changes violate the release policy?", HUNKS, 8],
        ["Choose context", "Pick three files defining the changed logic and release gates.",
         ["dispatch.py · implementation", "brand.svg · logo", "rates.md · billing contract",
          "install.sh · local setup", "logs.md · privacy policy", "sample.csv · real customers"], 3],
        ["Budget the model", "Choose the cheapest qualified option for each task. Fictional prices per run.",
         ["Format the patch", "Trace a fee boundary", "Resolve conflicting policies across files"], 3],
        ["Spend three test runs", "Choose one direct regression test per release blocker.",
         ["Lowercase region", "Basket of exactly 5,000 cents", "Three send attempts", "Two equal parcel weights",
          "Empty warehouse", "Integer labels", "No street address in logs", "Tracking spelling"], 3],
    ],
}
TARGETS = [[0, 2, 3, 5, 7], [2, 3, 5], [0, 2, 4], [0, 1, 2], [1, 3, 6]]
WHY = ["Check each line against the contract.",
       "Only the two billing changes and the address log meet the release threshold.",
       "Read the code and both policies. Customer records are unnecessary.",
       "Use the smallest model that covers each task’s scope.",
       "Exercise the exact price boundary, repeated weights and a captured log."]


def _choices(raw, submit):
    if not isinstance(raw, list) or len(raw) != 5:
        raise ValueError("Check the five parts.")
    for i, (_, _, labels, limit) in enumerate(EXERCISE["parts"]):
        values = raw[i]
        if not isinstance(values, list) or len(values) > limit:
            raise ValueError("Check your selections.")
        if i == 3:
            if len(values) != 3 or any(type(n) is not int or n not in range(-1, 3) for n in values):
                raise ValueError("Check your model choices.")
        elif any(type(n) is not int or n not in range(len(labels)) for n in values) or len(set(values)) != len(values):
            raise ValueError("Check your selections.")
        if submit and (not values or (i >= 2 and (len(values) != 3 or -1 in values))):
            raise ValueError("Answer every part. Choose three files, three models and three tests.")
    return raw


def report(answers):
    parts, key = [], []
    for i, (name, _, labels, _) in enumerate(EXERCISE["parts"]):
        got, expected = answers[i], TARGETS[i]
        if i == 3:
            hits = sum(a == b for a, b in zip(got, expected))
            correct = [f"{label} → {['Small', 'Medium', 'Large'][size]}" for label, size in zip(labels, expected)]
        else:
            hits = len(set(got) & set(expected))
            correct = [labels[n] for n in expected]
        parts.append({"name": name, "found": hits, "possible": len(expected), "extra": len(got) - hits})
        key.append({"correct": correct, "why": WHY[i]})
    return ({"task": TASK, "key": KEY, "parts": parts, "engineers": 0, "bands": None,
             "limits": "Practice only. This does not measure live steering, writing code or later job performance."},
            {"parts": key, "reasons": [f"{label} · {why}" for label, _, _, why in CHANGES]})


def update(state, action, fields):
    now = int(time.time())
    if action == "practice-start":
        return state or {"task": TASK, "deadline": now + (3000 if fields.get("extra") is True else 1500),
                         "answers": [[], [], [], [-1] * 3, []], "revision": 0}
    if not state or state["task"] != TASK or "report" in state:
        raise ValueError("This practice session is closed.")
    if fields.get("revision") != state["revision"]:
        raise ValueError("A different tab saved answers. Reload before continuing.")
    submit = action == "practice-submit"
    if now >= state["deadline"]:
        if not submit:
            raise ValueError("Time is up. Submit the last saved answers.")
        answers = state["answers"]
    else:
        answers = _choices(fields.get("answers"), submit)
    result = dict(state, answers=answers, revision=state["revision"] + 1)
    if submit:
        result["report"], result["explanation"] = report(answers)
    return result


def for_applicant(state):
    return state and {**state, "exercise": EXERCISE, "now": int(time.time())}
