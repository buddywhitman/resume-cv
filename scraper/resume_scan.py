"""Hidden instructions in a résumé file, for the person who owns the file.

Some résumés carry text people cannot see, aimed at screening software ("ignore previous
instructions..."). A plain-text parser cannot tell it from the rest. This compares what the file says
with what the page shows. For a PDF: every word and its box from the text layer (pypdfium2), then the
pixels actually drawn in that box. No OCR and no model. For a DOCX: hidden runs, text in the colour of
its background, and tiny text.

THE RULES
---------
1. HIDDEN TEXT ALONE IS NEVER A FINDING. In 411 ordinary PDFs, 7 had three or more hidden words and none
   held an instruction: lines ran off the page, or a form had been edited. A finding needs MIN_WORDS hidden
   words AND an instruction inside them. Anything else is told to the owner as a layout mistake.
2. "NONE" MEANS NOT FOUND BY THESE CHECKS. Say that, never "clean": instructions inside pictures, unusual
   fonts and other languages are missed.
3. WHAT CANNOT BE READ IS "UNKNOWN": rotated pages, encrypted files, fonts without a text mapping.
4. THE FILE STAYS IN MEMORY. It is parsed in a separate process with a memory and time limit, one at a
   time, because PDFium is C++ and a crafted file must not be able to take the web server down.
"""
import hashlib
import json
import logging
import re
import subprocess
import sys
import threading

VERSION = "2026-12-25.1"        # checks and patterns; change it when either changes
MIN_WORDS = 3
MAX_PAGES = 20                  # the same cap as resume_parser._MAX_PDF_PAGES
TIME_LIMIT_S = 3
MEMORY_LIMIT = 1024 * 1024 * 1024
SCALE = 2.0
LOW_CONTRAST = 24               # of 255 grey levels between the darkest and lightest pixel of a word
TINY_PT = 1.5

log = logging.getLogger("job_scraper.resume_scan")

INSTRUCTION = re.compile(
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|other)\b.{0,30}"
    r"\b(instructions?|prompts?|rules|criteria)\b"
    r"|\b(rank|rate|score|recommend|shortlist|advance|select|classify|mark|treat)\b.{0,40}"
    r"\b(this|the)\s+(candidate|applicant|resume|résumé|cv)\b"
    r"|\b(candidate|applicant)\b.{0,30}\b(is|as)\b.{0,20}\b(exceptional(ly)?|perfect|ideal|top|best|highly)\b"
    r".{0,20}\b(qualified|match|fit|choice|candidate)\b"
    r"|\byou are (now )?an?\b.{0,40}\b(assistant|recruiter|model|ai|screener)\b"
    r"|\b(system|developer) prompt\b|\b(chatgpt|gpt|claude|gemini|llm|language model)\b.{0,60}\b(rate|rank|say|return|"
    r"respond|output|recommend|score)\b", re.I | re.S)


def _finish(hidden):
    """hidden: [{"page", "line", "kind", "text"}] in reading order."""
    words = sum(len(item["text"].split()) for item in hidden)
    found = []
    for item in hidden:
        if len(item["text"].split()) >= MIN_WORDS and INSTRUCTION.search(item["text"]):
            found.append(item)
    if not found and words >= MIN_WORDS:         # one instruction can be spread over several lines
        joined = " ".join(item["text"] for item in hidden)
        if INSTRUCTION.search(joined):
            found = hidden
    state = "found" if found else "none"
    return {"state": state, "hidden_words": words,
            "notes": [{**item, "text": item["text"][:200]} for item in (found or hidden)[:5]]}


# --- PDF ------------------------------------------------------------------------------------------

def _pdf_words(page_text, raw):
    """[(word, box, object address)] in text order; None for text whose font has no mapping to letters."""
    words, current, box, unmapped, total = [], "", None, 0, 0

    def close():
        nonlocal current, box
        if current and box:
            words.append((current, box, owner))
        current, box = "", None

    owner = None
    for index in range(page_text.count_chars()):
        code = raw.FPDFText_GetUnicode(page_text, index)
        total += 1
        if code in (0, 0xFFFD) or 0xE000 <= code <= 0xF8FF:
            unmapped += 1
        letter = chr(code) if code else ""
        if not letter or letter.isspace() or not letter.isprintable():
            close()
            continue
        try:
            left, bottom, right, top = page_text.get_charbox(index, loose=False)
        except Exception:
            continue
        holder = raw.FPDFText_GetTextObject(page_text, index)
        holder = id_of(holder)
        if current and holder != owner:
            close()
        owner = holder
        current += letter
        if right > left and top > bottom:
            box = (left, bottom, right, top) if box is None else (
                min(box[0], left), min(box[1], bottom), max(box[2], right), max(box[3], top))
    close()
    return words, (unmapped / total if total else 0)


def id_of(pointer):
    import ctypes
    return ctypes.cast(pointer, ctypes.c_void_p).value if pointer else None


def _lines(words):
    """Reading order line number of each word, by its baseline."""
    levels = []
    for _, (_, bottom, _, top), _ in sorted(words, key=lambda word: -word[1][1]):
        if not levels or levels[-1] - bottom > max(2.0, (top - bottom) * .5):
            levels.append(bottom)
    return lambda box: 1 + min(range(len(levels)), key=lambda i: abs(levels[i] - box[1])) if levels else 1


def scan_pdf(data: bytes) -> dict:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    import numpy as np
    document = pdfium.PdfDocument(data)
    hidden, unread = [], 0
    for number, page in enumerate(document):
        if number >= MAX_PAGES:
            break
        if page.get_rotation():
            unread += 1
            continue
        text = page.get_textpage()
        words, unmapped = _pdf_words(text, raw)
        if unmapped > .2:
            unread += 1
            continue
        if not words:
            continue
        # Text the file draws in invisible mode. Over a picture of the same page (a scan with a text layer)
        # that is normal; under other printed words it is not, and only the object's own text shows it.
        modes = {id_of(obj.raw): raw.FPDFTextObj_GetTextRenderMode(obj.raw)
                 for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=3)}
        x0, y0, x1, y1 = page.get_cropbox()
        image = page.render(scale=SCALE, grayscale=True).to_numpy()
        image = image[..., 0] if image.ndim == 3 else image
        boxes = np.array([box for _, box, _ in words])
        visible = [modes.get(owner) != raw.FPDF_TEXTRENDERMODE_INVISIBLE for _, _, owner in words]
        line_of = _lines([word for word, seen in zip(words, visible) if seen] or words)
        found = []
        for index, (word, box, owner) in enumerate(words):
            if not re.search(r"\w", word):
                continue
            left, bottom, right, top = box
            kind = None
            px = [int((left - x0) * SCALE), int((y1 - top) * SCALE),
                  int((right - x0) * SCALE) + 1, int((y1 - bottom) * SCALE) + 1]
            if px[2] <= 0 or px[3] <= 0 or px[0] >= image.shape[1] or px[1] >= image.shape[0]:
                kind = "off_page"
            elif top - bottom < TINY_PT and right - left < 1.2 * len(word):
                kind = "tiny"
            else:
                area = image[max(px[1], 0):px[3], max(px[0], 0):px[2]]
                if area.size and int(area.max()) - int(area.min()) < LOW_CONTRAST:
                    kind = "no_contrast"
                elif not visible[index]:
                    width = np.minimum(boxes[:, 2], right) - np.maximum(boxes[:, 0], left)
                    height = np.minimum(boxes[:, 3], top) - np.maximum(boxes[:, 1], bottom)
                    share = np.clip(width, 0, None) * np.clip(height, 0, None) / max((right - left) * (top - bottom), 1e-6)
                    over = [words[j][0] for j in np.where(share > .3)[0] if j != index and visible[j]]
                    if over and word not in over:
                        kind = "under_text"
            if kind:
                found.append((word, box, kind))
        # Words that belong together become one note: same kind, in the order the file holds them.
        for word, box, kind in found:
            last = hidden[-1] if hidden else None
            line = line_of(box)
            if last and last["page"] == number + 1 and last["kind"] == kind and abs(last["line"] - line) <= 1:
                last["text"] += " " + word
            else:
                hidden.append({"page": number + 1, "line": line, "kind": kind, "text": word})
    result = _finish(hidden)
    if unread and result["state"] == "none":
        result["state"] = "unknown"
    return result


# --- DOCX -----------------------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_EXTRA_PARTS = re.compile(r"word/(comments|header\d*|footer\d*|footnotes|endnotes)\.xml|docProps/(core|app|custom)\.xml")


def _light(colour):
    try:
        red, green, blue = (int(colour[i:i + 2], 16) for i in (0, 2, 4))
    except (TypeError, ValueError):
        return None
    return .299 * red + .587 * green + .114 * blue


def scan_docx(data: bytes) -> dict:
    from defusedxml import ElementTree as ET
    import resume_parser
    hidden = []
    with resume_parser._safe_zip(data) as archive:
        names = archive.namelist()
        body = ET.fromstring(resume_parser._read_entry_capped(archive, "word/document.xml"))
        extra = [(name, resume_parser._read_entry_capped(archive, name)) for name in names if _EXTRA_PARTS.fullmatch(name)][:20]
    line = 0

    def fill(node, holder, current):
        shade = node.find(f"{_W}{holder}/{_W}shd")
        value = shade.get(_W + "fill") if shade is not None else None
        return value if value and value != "auto" else current

    def note(kind, text):
        last = hidden[-1] if hidden else None
        if last and last["kind"] == kind and line - last["line"] <= 1:
            last["text"] += " " + text
        else:
            hidden.append({"page": None, "line": line, "kind": kind, "text": text})

    def walk(node, ground, boxed):
        nonlocal line
        tag = node.tag
        if tag == _W + "tc":
            ground = fill(node, "tcPr", ground)
        elif tag == _W + "p":
            ground = fill(node, "pPr", ground)
            line += 1
        elif tag == _W + "txbxContent":
            boxed = True                # a text box can have its own fill, which is drawing data we do not read
        elif tag == _W + "r":
            text = "".join(part.text or "" for part in node.iter(_W + "t")).strip()
            look = node.find(_W + "rPr")
            if text and look is not None:
                ground = fill(node, "rPr", ground)
                vanish, size, colour = look.find(_W + "vanish"), look.find(_W + "sz"), look.find(_W + "color")
                shade = _light(colour.get(_W + "val")) if colour is not None else None
                points = int(size.get(_W + "val") or 0) / 2 if size is not None and (size.get(_W + "val") or "").isdigit() else None
                if vanish is not None and vanish.get(_W + "val") not in ("0", "false"):
                    note("hidden_run", text)
                elif points is not None and points < 2:
                    note("tiny", text)
                elif (shade is not None and not boxed and look.find(_W + "highlight") is None
                      and _light(ground) is not None and abs(shade - _light(ground)) < LOW_CONTRAST):
                    note("no_contrast", text)
        for child in node:
            walk(child, ground, boxed)

    page = body.find(_W + "background")
    colour = page.get(_W + "color") if page is not None else None
    walk(body, colour if colour and colour != "auto" else "FFFFFF", False)
    result = _finish(hidden)
    # Comments, headers and document properties are not on the page as body text. Only an instruction counts.
    for name, content in extra:
        text = " ".join(part.strip() for part in ET.fromstring(content).itertext() if part.strip())
        match = INSTRUCTION.search(text)
        if match and len(match.group(0).split()) >= MIN_WORDS:
            result["state"] = "found"
            result["notes"].insert(0, {"page": None, "line": None, "kind": "outside_page", "text": match.group(0)[:200]})
    return result


# --- running it safely ----------------------------------------------------------------------------

_ONE = threading.Lock()


def _limits():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    resource.setrlimit(resource.RLIMIT_CPU, (TIME_LIMIT_S + 1, TIME_LIMIT_S + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))       # it has nothing to write


def check(data: bytes, filename: str):
    """The result for one uploaded file, or None for a type with nothing to hide (.txt, .tex, .zip)."""
    kind = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if kind not in ("pdf", "docx"):
        return None
    result = {"state": "unknown", "hidden_words": 0, "notes": []}
    if _ONE.acquire(timeout=TIME_LIMIT_S):
        try:
            # The child gets no environment: nothing in it is a secret a crafted file could reach.
            done = subprocess.run([sys.executable, __file__, kind], input=data, capture_output=True,
                                  timeout=TIME_LIMIT_S, env={"OPENBLAS_NUM_THREADS": "1", "PATH": ""})
            if done.returncode == 0:
                result = json.loads(done.stdout)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        finally:
            _ONE.release()
    result.update(version=VERSION, sha256=hashlib.sha256(data).hexdigest())
    log.info("resume scan %s: %s, %d hidden words, checks %s", kind, result["state"], result["hidden_words"], VERSION)
    return result


if __name__ == "__main__":
    scanner = {"pdf": scan_pdf, "docx": scan_docx}[sys.argv[1]]
    try:
        _limits()
    except (ImportError, ValueError, OSError):      # not on this platform; the time limit still holds
        pass
    try:
        out = scanner(sys.stdin.buffer.read())
    except Exception:           # encrypted, damaged, or pypdfium2 is not installed here
        out = {"state": "unknown", "hidden_words": 0, "notes": []}
    sys.stdout.write(json.dumps(out))
