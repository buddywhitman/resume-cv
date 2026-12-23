"""Original score for the GTM films: felt-style plucks, sub bass, soft pulse. Pure numpy, no samples, nothing to licence.

100 BPM (a beat is 0.6 s). Scene lengths are whole beats, so every cut lands on one."""
import numpy as np
from scipy.signal import butter, sosfilt

SR, BEAT = 48000, 0.6
CHORDS = [(45, [57, 60, 64, 67]), (41, [57, 60, 65, 69]), (48, [55, 60, 64, 71]), (43, [55, 59, 62, 69])]   # Am7 Fmaj C(maj7) G(9)
ARP = [0, 2, 1, 3, 2, 1, 3, 2]
hz = lambda m: 440 * 2 ** ((m - 69) / 12)


def _add(buf, t, x, pan=0.0):
    i = int(t * SR)
    x = x[:max(0, buf.shape[0] - i)]
    buf[i:i + len(x), 0] += x * np.sqrt((1 - pan) / 2)
    buf[i:i + len(x), 1] += x * np.sqrt((1 + pan) / 2)


def pluck(m, d=1.6, g=.16):
    t = np.arange(int(d * SR)) / SR
    f = hz(m)
    x = sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * (2.6 + 2.4 * k)) for k, a in ((1, 1), (2, .38), (3, .14), (4, .05)))
    return g * x * np.minimum(t / .006, 1)


def pad(ms, d, g=.028):
    t = np.arange(int(d * SR)) / SR
    x = sum(np.sin(2 * np.pi * hz(m) * (1 + e) * t) for m in ms for e in (-.0016, .0013))
    return g * x * np.minimum(t / .9, 1) * np.minimum((d - t) / .9, 1)


def score(total, cuts, reveal):
    """total seconds; cuts = scene starts; reveal = index of the scene where the pulse comes in."""
    n = int((total + .5) * SR)
    dry, rng = np.zeros((n, 2)), np.random.default_rng(7)
    start, last = cuts[reveal], cuts[-1]
    bar = 4 * BEAT
    for b in range(int(total / bar) + 1):
        t0, (root, ch) = b * bar, CHORDS[b % 4]
        if t0 >= total - .2:
            break
        _add(dry, t0, pad(ch[:3], bar + .8))
        _add(dry, t0, pluck(root - 12 if t0 >= start else root, 2.4, .3))
        for k, s in enumerate(ARP):
            t = t0 + k * BEAT / 2
            if t < start and k % 2:        # opening: half as many notes
                continue
            if t < total - 1.2:
                _add(dry, t, pluck(ch[s] + (12 if k in (3, 6) else 0), g=.15 if k % 4 == 0 else .1), (-.35, .3)[k % 2])
        for k in range(4):
            t = t0 + k * BEAT
            if start <= t < last:
                e = np.arange(int(.22 * SR)) / SR
                _add(dry, t, .34 * np.sin(2 * np.pi * (48 * e + 26 * (1 - np.exp(-e * 38)) / 38 * 2)) * np.exp(-e * 17))
                h = sosfilt(butter(2, 7000, "hp", fs=SR, output="sos"), rng.normal(size=int(.05 * SR)))
                _add(dry, t + BEAT / 2, .028 * h * np.exp(-np.arange(len(h)) / SR * 90), .2)
    for c in cuts[1:]:                     # a breath of air into each cut
        d = .55
        t = np.arange(int(d * SR)) / SR
        w = sosfilt(butter(2, [500, 3200], "bp", fs=SR, output="sos"), rng.normal(size=len(t))) * (t / d) ** 2.6
        _add(dry, max(c - d + .1, 0), .075 * w)
    wet = np.zeros_like(dry)               # small room: a few decaying taps
    for dl, g, sw in ((.031, .28, 0), (.047, .24, 1), (.083, .2, 0), (.127, .16, 1), (.211, .11, 0), (.307, .08, 1)):
        k = int(dl * SR)
        wet[k:] += g * (dry[:-k, ::-1] if sw else dry[:-k])
    x = dry + .8 * wet
    t = np.arange(n) / SR
    x *= np.minimum(np.maximum((total - t) / 1.8, 0), 1)[:, None]
    return .6 * x / np.abs(x).max()


if __name__ == "__main__":
    x = score(30, [0, 6, 12, 24], 1)
    assert x.shape == (int(30.5 * SR), 2) and np.isfinite(x).all() and .59 < np.abs(x).max() <= .6
    print("ok")
