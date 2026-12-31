"""Three voices, made on this computer by Kokoro (Apache 2.0). Optional: without it the room is silent but works.

To add them: uv sync --group voice, then uv run python -m split_vote.voice"""

import io
import urllib.request
import wave
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).parent.parent / "data" / "voice"
FROM = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
CAST = {"rule": ("bm_george", 1.12), "prec": ("am_onyx", 1.16), "comp": ("am_puck", 1.12)}  # high, low and middle, so you can tell who is talking
SAY = {"NBIM's": "N B I M's", "NBIM": "N B I M", "GHG": "greenhouse gas", "CEO": "C E O"}
BEAT = 30  # mouth positions a second


def mouth(sound: np.ndarray, rate: int) -> list[float]:
    """How far open the mouth is, thirty times a second, from how loud the voice is."""
    step = rate // BEAT
    n = len(sound) // step
    if not n:
        return []
    loud = np.sqrt((sound[: n * step].reshape(n, step) ** 2).mean(1))
    top = np.percentile(loud, 95)
    return [round(float(x), 2) for x in np.clip(loud / top, 0, 1)] if top > 0 else [0.0] * n


class Voice:
    def __init__(self, cast: dict = CAST):
        from kokoro_onnx import Kokoro

        if not all((FOLDER / f).exists() for f in FILES):
            raise FileNotFoundError("the voice files are not here yet")
        self.cast, self.kokoro = cast, Kokoro(*(str(FOLDER / f) for f in FILES))

    def __call__(self, text: str, who: str) -> tuple[bytes, float, list[float]]:
        name, speed = self.cast[who]
        for a, b in SAY.items():
            text = text.replace(a, b)
        sound, rate = self.kokoro.create(text, voice=name, speed=speed, lang="en-gb" if name[0] == "b" else "en-us")
        rms = float(np.sqrt((sound**2).mean())) or 1.0
        sound = np.clip(sound * min(0.09 / rms, 0.89 / float(np.abs(sound).max() or 1)), -1, 1)  # all three equally loud
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
            w.writeframes((sound * 32767).astype("<i2").tobytes())
        return out.getvalue(), round(len(sound) / rate, 2), mouth(sound, rate)


if __name__ == "__main__":
    FOLDER.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        if not (FOLDER / f).exists():
            print(f"Fetching {f}...")
            urllib.request.urlretrieve(FROM + f, FOLDER / f"{f}.part")
            (FOLDER / f"{f}.part").rename(FOLDER / f)
    print("The voices are ready.")
