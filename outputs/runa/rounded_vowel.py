"""Conservative sustained U lip shape from the existing Codex playback tap."""
import sys
from pathlib import Path

# Existing installations can have a private copy of NumPy.
RUNTIME = Path.home()/".local/share/runa-codex/laugh-runtime"


class RoundedVowel:
    """Keep a 40 ms analysis window, independent of the sound server's chunk size."""
    def __init__(self):
        if RUNTIME.is_dir() and str(RUNTIME) not in sys.path:
            sys.path.append(str(RUNTIME))
        import numpy as np
        self.np = np
        self.window = np.hanning(640)
        self.pcm = bytearray()
        self.matches = 0

    def _rounded(self):
        # 16 kHz mono, 25 Hz bins. A held U has strong low harmonics but
        # little upper-formant energy. Reject silence, hum and unvoiced noise.
        np = self.np
        x = np.frombuffer(self.pcm, dtype="<i2", count=640)
        x = x - x.mean()
        if x.dot(x) < len(x) * (32768 * .0055) ** 2:
            return False
        power = abs(np.fft.rfft(x * self.window)) ** 2
        total = power.sum()
        peak = int(power.argmax())
        middle = power[20:48].sum()
        return (4 <= peak <= 17 and power[4:20].sum() > .74 * total
                and .001 < middle / total < .25
                and power[48:].sum() < .0008 * total)

    def detect(self, data):
        self.pcm.extend(data)
        while len(self.pcm) >= 1280:
            self.matches = min(4, self.matches + 1) if self._rounded() else 0
            del self.pcm[:640]  # 20 ms hop, 100 ms minimum for full rounding
        # Start closing AA on the first matching frame. Require sustained
        # evidence before committing to the full VRoid mouth shape.
        return (0., .36, .62, .82, 1.)[self.matches]
