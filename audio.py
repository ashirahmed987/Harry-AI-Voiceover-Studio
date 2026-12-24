"""Audio helpers: join paragraph clips, waveform bars, WAV files.

Everything is 24 kHz, mono, 16-bit PCM, the format the voice service returns.
"""
import array
import wave
from pathlib import Path

RATE = 24000
GAP = 0.35            # seconds of silence between paragraphs


def seconds(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE


def silence(sec: float) -> bytes:
    return b"\x00\x00" * int(RATE * sec)


def join(clips: list) -> tuple:
    """clips: PCM bytes per paragraph (b"" for an empty paragraph).
    Returns (pcm, durations): each paragraph's duration includes the gap
    after it, so the durations add up to the whole file exactly."""
    out, durs = [], []
    last = max((i for i, c in enumerate(clips) if c), default=-1)
    for i, c in enumerate(clips):
        if not c:
            durs.append(0.0)
            continue
        out.append(c)
        d = seconds(c)
        if i < last:
            out.append(silence(GAP))
            d += GAP
        durs.append(d)
    return b"".join(out), durs


def peaks(pcm: bytes, bars: int = 96) -> list:
    """Loudness of each waveform bar, 0..1 (scaled to the loudest bar)."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if not a:
        return [0.0] * bars
    step = max(1, len(a) // bars)
    vals = []
    for b in range(bars):
        chunk = a[b * step:(b + 1) * step:8] or array.array("h", [0])
        vals.append(sum(abs(x) for x in chunk) / len(chunk))
    top = max(vals) or 1
    return [round(min(1.0, v / top), 3) for v in vals]


def write_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    tmp.replace(path)
