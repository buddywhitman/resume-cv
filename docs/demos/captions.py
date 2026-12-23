"""Word-for-word captions: the text is the narration script, the timing is Whisper's on the TTS audio."""
import difflib
import json
import pathlib
import re
import subprocess

import numpy as np

LINE = 46                                   # characters per caption line
_model = None
SITE = "jobs dot g u a q a i dot me".split()


def _norm(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _heard(wav):
    """[(word, start, end)] from Whisper, cached beside the wav."""
    global _model
    cf = pathlib.Path(wav).with_suffix(".words.json")
    if cf.exists():
        return json.loads(cf.read_text())
    from faster_whisper import WhisperModel
    _model = _model or WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)  # cached; a hub call dies on this NO_PROXY
    # decode with ffmpeg: faster-whisper's own decoder breaks on the installed PyAV
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    segs, _ = _model.transcribe(np.frombuffer(pcm, np.float32), language="en", word_timestamps=True)
    out = [(w.word.strip(), w.start, w.end) for s in segs for w in s.words]
    cf.write_text(json.dumps(out))
    return out


def align(text, heard, total):
    """[[script word, start, end]]. Words Whisper spelled differently (numbers, acronyms) share the gap by length."""
    words = text.split()
    times = [None] * len(words)
    m = difflib.SequenceMatcher(a=[_norm(w) for w in words], b=[_norm(h[0]) for h in heard], autojunk=False)
    for i, j, n in m.get_matching_blocks():
        for k in range(n):
            times[i + k] = (heard[j + k][1], heard[j + k][2])
    i = 0
    while i < len(words):
        if times[i]:
            i += 1
            continue
        j = i
        while j < len(words) and not times[j]:
            j += 1
        a = times[i - 1][1] if i else 0.0
        b = times[j][0] if j < len(words) else total
        size = sum(len(w) + 1 for w in words[i:j])
        for k in range(i, j):
            start = a if k == i else times[k - 1][1]
            times[k] = (start, start + max(b - a, 0) * (len(words[k]) + 1) / size)
        i = j
    return [[w, s, e] for w, (s, e) in zip(words, times)]


def spelled(words):
    """'N A A C' is written for the voice; the reader sees 'NAAC'."""
    out, run = [], False
    for w, s, e in words:
        letter = re.fullmatch(r"[A-Z][,.;:?]?", w)
        if letter and run:
            out[-1][0] += w
            out[-1][2] = e
        else:
            out.append([w, s, e])
        run = bool(letter) and len(w) == 1
    for i in range(len(out) - len(SITE) + 1):   # the voice spells the address; the reader sees it written
        part = out[i:i + len(SITE)]
        if [_norm(w) for w, _, _ in part] == SITE:
            tail = part[-1][0][len(SITE[-1]):]
            out[i:i + len(SITE)] = [["jobs.guaqai.me" + tail, part[0][1], part[-1][2]]]
            break
    return out


def lines(words):
    """Group words into one-line cues, breaking at sentence ends, late commas and the width limit."""
    out, cur = [], []
    for w in words:
        if cur and len(" ".join(x[0] for x in cur + [w])) > LINE:
            out.append(cur)
            cur = []
        cur.append(w)
        n = len(" ".join(x[0] for x in cur))
        if w[0][-1] in ".?!" or (w[0][-1] in ",;:" and n > 28):
            out.append(cur)
            cur = []
    out += [cur] if cur else []
    for a, b in zip(out, out[1:]):          # no lone last word: "... from last year's / survey."
        if len(b) == 1 and len(a) > 2 and a[-1][0][-1] not in ".?!,;:":
            b.insert(0, a.pop())
    return out


def cues(spoken, duration):
    """spoken: [(timeline start of the audio, wav, script text)] -> [[(word, start, end), ...], ...] on the timeline."""
    out = []
    for t, wav, text in spoken:
        words = spelled(align(text, _heard(wav), duration(wav)))
        out += [[(w, t + s, t + e) for w, s, e in line] for line in lines(words)]
    return out


def span(cs, i):
    """Cue i stays up until shortly after its last word, never into the next cue."""
    end = cs[i][-1][2] + 0.35
    return cs[i][0][1], min(end, cs[i + 1][0][1]) if i + 1 < len(cs) else end


def ass(cs):
    """Burned captions: the whole line, with the word being spoken in the brand lime."""
    def t(x):
        h, r = divmod(max(x, 0), 3600)
        m, s = divmod(r, 60)
        return f"{int(h)}:{int(m):02}:{s:05.2f}"
    out = ["[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n",
           "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           "Style: C,Hanken Grotesk,42,&H00FFFFFF,&H00141111,&H00141111,3,9,0,2,40,40,34,1\n",
           "[Events]\nFormat: Layer, Start, End, Style, Text"]
    for i, c in enumerate(cs):
        start, end = span(cs, i)
        for k in range(len(c)):
            a = start if k == 0 else c[k][1]
            b = c[k + 1][1] if k + 1 < len(c) else end
            if b <= a:
                continue
            text = " ".join(("{\\c&H33FFCC&}" + w + "{\\c&HFFFFFF&}") if j == k else w for j, (w, _, _) in enumerate(c))
            out.append(f"Dialogue: 0,{t(a)},{t(b)},C,{text}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    heard = [("News", 0.0, 0.4), ("shows", 0.4, 0.8), ("5", 0.8, 1.2), ("headlines.", 1.2, 2.0)]
    got = spelled(align("News shows five headlines.", heard, 2.0))
    assert [w for w, _, _ in got] == ["News", "shows", "five", "headlines."], got
    assert got[2][1:] == [0.8, 1.2], got
    assert [w for w, _, _ in spelled([[c, 0, 1] for c in "for N A A C and".split()])] == ["for", "NAAC", "and"]
    url = spelled([[w, k, k + 1] for k, w in enumerate("at jobs dot g u a q a i dot me.".split())])
    assert url == [["at", 0, 1], ["jobs.guaqai.me.", 1, 11]], url
    two = lines([[w, 0, 1] for w in "Most regional plans start from last year's survey.".split()])
    assert [len(c) for c in two] == [6, 2], two
    print("ok")
