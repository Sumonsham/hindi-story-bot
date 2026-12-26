"""Voice -> mouth shapes, language independent (works for Bengali): loudness decides how far the mouth opens,
the sound's colour (spectral centroid) decides round (oo / o) or wide (ee / e); silence = closed lips.
Documented approximation - not a phoneme aligner."""
import subprocess
import numpy as np
from .mouths import CLOSED, SMALL, MID, BIG, ROUND, WIDE


def read(path, sr=16000):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768, sr


class Voice:
    def __init__(self, path, fps=24):
        x, sr = read(path)
        self.dur = len(x) / sr
        hop, win = sr // 100, 400
        env, cen = [], []
        fr = np.fft.rfftfreq(win, 1 / sr)
        for i in range(0, max(1, len(x) - win), hop):
            s = x[i:i + win] * np.hanning(win)
            rms = float(np.sqrt((s ** 2).mean()))
            sp = np.abs(np.fft.rfft(s))
            c = float((sp * fr).sum() / (sp.sum() + 1e-9))
            env.append(rms)
            cen.append(c)
        env, cen = np.array(env), np.array(cen)
        k = np.ones(5) / 5
        env, cen = np.convolve(env, k, "same"), np.convolve(cen, k, "same")
        top = np.percentile(env, 95) + 1e-9
        self.env, self.cen, self.top = env / top, cen, top
        self.thr = 0.12
        self.cmed = float(np.median(cen[env / top > 0.25])) if (env / top > 0.25).any() else 1000.0
        self.fps = fps
        self.shapes = self._shapes()

    def _shapes(self):
        n = int(self.dur * self.fps) + 2
        out, prev, hold = [], CLOSED, 0
        for f in range(n):
            t = f / self.fps
            i = min(int(t * 100), len(self.env) - 1)
            w = slice(max(0, i - 2), i + 3)
            e, c = float(self.env[w].mean()), float(self.cen[w].mean())
            if e < self.thr:
                s = CLOSED
            elif e < 0.32:
                s = SMALL
            elif e < 0.6:
                s = MID
            else:
                s = BIG
            if SMALL <= s <= MID and e > 0.2:        # the colour of the vowel
                if c < self.cmed * 0.78:
                    s = ROUND
                elif c > self.cmed * 1.25:
                    s = WIDE
            if s != prev and hold < 2 and s != CLOSED and prev != CLOSED:
                s, hold = prev, hold + 1             # a shape stays at least 2 frames (no flicker)
            else:
                hold = 0 if s != prev else hold + 1
            prev = s
            out.append(s)
        return out

    def shape(self, t):
        if t < 0:
            return None
        f = int(t * self.fps)
        return self.shapes[f] if f < len(self.shapes) else CLOSED
