"""TEST ONLY: a speech-LIKE stand-in voice (syllable bursts with vowel colours) so lip-sync can be tested where no
text-to-speech is reachable. It is not speech; the real films use the bots' own recorded voices."""
import wave
import numpy as np

FORM = {"a": (800, 1200), "i": (300, 2300), "u": (320, 800), "o": (500, 900), "e": (500, 1900)}


def make(path, words=8, seed=0, f0=130, sr=22050):
    r = np.random.RandomState(seed)
    out, t = [np.zeros(int(sr * 0.25))], 0
    for w in range(words):
        for s in range(r.randint(2, 4)):
            v = r.choice(list(FORM)); d = r.uniform(0.14, 0.26); n = int(sr * d)
            tt = np.arange(n) / sr
            src = sum(np.sin(2 * np.pi * f0 * (1 + 0.06 * np.sin(tt * 5)) * k * tt) / k for k in range(1, 30))
            f1, f2 = FORM[v]
            filt = sum(np.sin(2 * np.pi * f * tt) * 0 for f in (f1,))
            spec = np.fft.rfft(src); fr = np.fft.rfftfreq(n, 1 / sr)
            g = np.exp(-((fr - f1) / 160) ** 2) * 1.0 + np.exp(-((fr - f2) / 260) ** 2) * 0.6 + 0.02
            y = np.fft.irfft(spec * g, n)
            y *= np.hanning(n) ** 0.6 * r.uniform(0.5, 1.0)
            out.append(y / (np.abs(y).max() + 1e-9) * 0.6 * (y.std() > 0))
        out.append(np.zeros(int(sr * r.uniform(0.12, 0.3))))
    x = np.concatenate(out + [np.zeros(int(sr * 0.2))])
    with wave.open(path, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr); f.writeframes((x * 32767).astype(np.int16).tobytes())
