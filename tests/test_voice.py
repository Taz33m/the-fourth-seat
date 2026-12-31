import io
import wave

import pytest

np = pytest.importorskip("numpy")
from split_vote import voice  # noqa: E402


def test_the_mouth_opens_with_the_sound_and_shuts_in_silence():
    rate = 24000
    t = np.arange(rate) / rate
    sound = np.concatenate([np.zeros(rate), np.sin(2 * np.pi * 200 * t) * 0.3])
    m = voice.mouth(sound, rate)
    assert len(m) == 60 and max(m[:29]) == 0 and min(m[31:]) > 0.9
    assert voice.mouth(np.zeros(rate), rate) == [0.0] * 30


def test_three_different_voices_equally_loud():
    pytest.importorskip("kokoro_onnx")
    if not (voice.FOLDER / voice.FILES[0]).exists():
        pytest.skip("the voice files are not downloaded")
    speak, loud = voice.Voice(), []
    for who in ("rule", "prec", "comp"):
        wav, secs, m = speak("NBIM voted for this last year.", who)
        with wave.open(io.BytesIO(wav)) as w:
            sound = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32767
        assert 1 < secs < 5 and len(m) == pytest.approx(secs * 30, abs=2)
        assert np.abs(sound).max() < 0.95
        loud.append(float(np.sqrt((sound**2).mean())))
    assert max(loud) / min(loud) < 1.35
    assert len({v for v, _ in voice.CAST.values()}) == 3
