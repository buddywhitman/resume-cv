#!/usr/bin/env python3
"""Match a posting's own application-form questions to the canonical answers in career-kb/answers.yaml.

    python jobhunt/forms.py <application-folder>      # reads questions.json, writes form-answers.json beside it

Why: the generic answers.json held identity and availability facts but never answered the questions a form actually asks, so
"describe your kernel experience" or "tell us about a project" arrived blank. Each question now gets one of:
    ready   an exact canonical answer exists (name, phone, links, start date, kernel/low-level experience, open source ...)
    review  an answer exists but a person must read it against the posting first (work authorisation, sponsorship, consent boxes)
    hold    nothing canonical fits; the deep routine drafts it from research.md, and the application waits
No model calls. Legal, visa and demographic answers come only from answers.yaml; anything not covered is a hold, never a guess.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402


def _ans(a, *path):
    for k in path:
        a = (a or {}).get(k) if isinstance(a, dict) else None
    return a


def _one_line(s):
    return re.sub(r"\s+", " ", s or "").strip()


def answer(label, a, job, mode):
    """(answer, status, source) for one form question."""
    q = label.lower().strip()
    ident, links = a.get("identity") or {}, (a.get("identity") or {}).get("links") or {}
    sa = a.get("short_answers") or {}
    # whole-word-start matching: "city" must not fire inside "ethnicity", "rate" not inside "generated"
    has = lambda *ws: any(re.search(r"(?<![a-z0-9])" + re.escape(w), q) for w in ws)
    company = (job.get("company") or "").lower()

    if has("high school", "secondary school", "native language", "12th", "10th", "bachelor's university degree result", "degree result", "expected result", "since you graduated", "gpa scale"):
        return None, "hold", "academic-record question: answer by hand (ISC 93.8%, ICSE 96.8% are in answers.yaml yc_application.test_scores; CGPA is given only when mandatory)"
    if has("full-time position, not", "you understand that", "applying for a full-time"):
        return None, "hold", "acknowledgement: read it, then answer by hand"
    if re.search(r"(preferred|chosen|nick).{0,20}name|name you'?d prefer", q) or q in ("preferred first name",):
        return "Pulkit", "ready", "identity"
    if q in ("first name", "given name"):
        return "Pulkit", "ready", "identity"
    if q in ("last name", "surname", "family name"):
        return "Kumar", "ready", "identity"
    if q in ("name", "full name", "legal name") or has("legal name"):
        return ident.get("legal_name"), "ready", "identity"
    if has("country code", "dial code", "calling code"):
        return "India (+91)", "ready", "identity"
    if has("phone", "mobile", "contact number", "telephone"):
        return ident.get("phone_e164") or ident.get("phone"), "ready", "identity.phone_e164"
    if has("university email", "college email", "student email"):
        return ident.get("university_email"), "ready", "identity"
    if has("email", "e-mail"):
        return ident.get("email"), "ready", "identity"
    if has("linkedin"):
        return links.get("linkedin"), "ready", "identity.links"
    if has("github"):
        return links.get("github"), "ready", "identity.links"
    if has("orcid"):
        return links.get("orcid"), "ready", "identity.links"
    if has("website", "portfolio", "personal site", "homepage"):
        return links.get("portfolio"), "ready", "identity.links"
    if has("resume", "résumé", "cv "):
        return "[attach resume.pdf from this folder]", "ready", "packet"
    if has("cover letter", "why do you want", "why are you interested", "why this role", "why us", "what excites you"):
        return None, "hold", "write from research.md (answers.yaml short_answers.why_this_role_template)"
    if has("kernel", "operating system", "low level", "low-level", "hardware environment", "firmware", "embedded experience", "bare metal"):
        return _one_line(sa.get("os_kernel_low_level")), "ready", "short_answers.os_kernel_low_level"
    if has("open source", "open-source", "contribution"):
        return _one_line(sa.get("open_source")), "ready", "short_answers.open_source"
    if has("hardest", "challenging bug", "difficult bug", "debugging", "toughest"):
        return _one_line(sa.get("hardest_bug")), "ready", "short_answers.hardest_bug"
    if has("project", "something you built", "proud of", "accomplishment"):
        return _one_line(sa.get("tell_us_about_a_project")), "ready", "short_answers.tell_us_about_a_project"
    if has("how did you hear", "where did you hear", "source of application", "how did you find"):
        return a.get("how_did_you_hear"), "ready", "how_did_you_hear"
    if has("notice period"):
        return "None (available immediately)" if mode != "onsite" else "Available in-office from May 2027; remote immediately", "ready", "availability.form_mapping"
    if has("start date", "earliest", "when can you start", "availability to start"):
        fm = _ans(a, "availability", "form_mapping") or {}
        return fm.get("earliest start date (remote)" if mode != "onsite" else "earliest start date (on-site / relocation)"), "ready", "availability.form_mapping"
    if re.search(r"(expected )?graduation (date|year)|when (do|will) you graduate|year of graduation", q):
        return "July 2027", "ready", "availability.form_mapping"
    if has("nationality", "citizenship"):
        return "Indian", "ready", "work_authorization.india"
    if has("country do you currently work", "country you currently work", "country of work"):
        return "India", "ready", "identity.location"
    if has("currently a student", "currently enrolled", "enrolled in"):
        return "Yes, final year B.Tech (EEE, Minor in Data Science), until July 2027", "ready", "availability.form_mapping"
    if has("degree", "field of study", "major"):
        return _ans(a, "education", "degree") + "; " + _ans(a, "education", "minor"), "ready", "education"
    if re.search(r"(which|what|name of).{0,25}(university|college|school)|^(university|school|college|institution)\b", q):
        return _ans(a, "education", "school"), "ready", "education"
    if has("cgpa", "gpa"):
        return _ans(a, "education", "cgpa"), "review", "education.cgpa (rarely given; only when a form makes it mandatory)"
    if has("relocate", "relocation"):
        return a.get("relocation"), "review", "relocation"
    if has("sponsor", "visa "):
        wa = a.get("work_authorization") or {}
        if mode == "contractor":
            return (_ans(wa, "remote_contractor", "form_answers", "Will you now or in the future require sponsorship?")
                    or "No, for a remote engagement from India."), "review", "work_authorization.remote_contractor"
        return "Depends on the country: see work_authorization in answers.yaml (never answer 'no sponsorship' to pass a filter)", "review", "work_authorization"
    if has("authorized", "authorised", "legally", "right to work", "eligible to work", "work permit"):
        return "Answer truthfully from work_authorization in answers.yaml for the posting's country (India: yes; elsewhere: no, contractor route)", "review", "work_authorization"
    if has("country of residence", "where are you located", "where do you live", "current location", "city", "from where do you intend"):
        return "Bengaluru, Karnataka, India", "ready", "identity.location"
    if has("salary", "ctc", "compensation", "pay expectation", "hourly rate", "day rate"):
        return _ans(a, "compensation", "rule"), "review", "compensation (give a range only when forced; check market-strategy.md)"
    if has("current employer", "most recent employer", "current (or most recent) company", "most recent company", "who is your current"):
        return "Guaq AI (co-founder and CTO)", "review", "career-kb entries"
    if has("job title", "current title", "most recent title", "most recent job"):
        return "Chief Technology Officer", "review", "career-kb entries"
    if has("previously worked", "worked for", "worked at", "former employee", "consulted for", "relative", "related to anyone"):
        return "No", "review", "verify against the company named"
    if has("employment agreement", "non-compete", "restrictive covenant"):
        return "No", "review", "answers.yaml (confirm no restrictive agreements)"
    if has("gender", "veteran", "disability", "ethnic", "race", "hispanic", "pronoun", "sexual orientation"):
        eeo = a.get("eeo_optional") or {}
        key = next((k for k in ("gender", "veteran", "disability", "ethnicity") if k[:4] in q or (k == "ethnicity" and has("race", "hispanic"))), None)
        return eeo.get(key) or "Decline to state", "ready", "eeo_optional"
    if has("privacy", "i confirm", "i agree", "consent", "acknowledge", "terms and"):
        return "Yes (read what you are agreeing to first)", "review", "consent box"
    if has("anything else", "additional information", "other comments", "upload anything"):
        return "", "ready", "optional: leave blank"
    return None, "hold", "no canonical answer: draft from research.md and add it to answers.yaml if it will recur"


def fill(folder, a=None, job=None, mode="remote"):
    qs = json.load(open(os.path.join(folder, "questions.json"), encoding="utf-8"))
    a = a or kb.answers()
    job = job or {}
    out = []
    for q in qs:
        label = q.get("label") or q.get("title") or q.get("question") or ""
        text, status, source = answer(label, a, job, mode)
        out.append({"question": label, "required": bool(q.get("required")), "type": q.get("type"), "options": q.get("options") or [],
                    "answer": text, "status": status, "source": source})
    summary = {s: sum(1 for x in out if x["status"] == s) for s in ("ready", "review", "hold")}
    res = {"summary": summary, "holds": [x["question"] for x in out if x["status"] == "hold" and x["required"]], "answers": out}
    with open(os.path.join(folder, "form-answers.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    return res


if __name__ == "__main__":
    r = fill(sys.argv[1])
    print(json.dumps({"summary": r["summary"], "required_holds": r["holds"]}))
