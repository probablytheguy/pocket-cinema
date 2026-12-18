#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate the original, freely distributable example sounds (CC0).

All sounds are synthesized from scratch with simple oscillators; no recorded
or third-party audio is used. Output is deterministic:
16000 Hz, 16-bit, mono PCM WAV.

    python3 tools/make_examples.py [OUTDIR]
"""
import math
import struct
import sys
import wave
from pathlib import Path

RATE = 16000


def tone(freq, dur, wave_type="sine", vol=1.0, freq_end=None, vibrato=0.0):
    n = int(RATE * dur)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / RATE
        f = freq if freq_end is None else freq + (freq_end - freq) * (i / max(1, n - 1))
        if vibrato:
            f *= 1 + 0.03 * math.sin(2 * math.pi * vibrato * t)
        phase += 2 * math.pi * f / RATE
        if wave_type == "sine":
            s = math.sin(phase)
        elif wave_type == "square":
            s = 0.6 * (1 if math.sin(phase) >= 0 else -1)
        elif wave_type == "tri":
            s = 2 / math.pi * math.asin(math.sin(phase))
        else:  # warm: sine + harmonics
            s = math.sin(phase) + 0.35 * math.sin(2 * phase) + 0.15 * math.sin(3 * phase)
            s /= 1.5
        # 8 ms attack, 25 ms release to avoid clicks
        env = min(1.0, i / (0.008 * RATE), (n - i) / (0.025 * RATE))
        out.append(s * env * vol)
    return out


def silence(dur):
    return [0.0] * int(RATE * dur)


def seq(*parts):
    out = []
    for p in parts:
        out.extend(p)
    return out


def mix(a, b):
    n = max(len(a), len(b))
    a = a + [0.0] * (n - len(a))
    b = b + [0.0] * (n - len(b))
    return [x + y for x, y in zip(a, b)]


def write(path, samples, peak_db=-1.0):
    peak = max(abs(s) for s in samples) or 1.0
    gain = 10 ** (peak_db / 20) / peak
    frames = b"".join(struct.pack("<h", int(round(max(-1, min(1, s * gain)) * 32767))) for s in samples)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)


def notes(freqs, dur, gap=0.03, kind="warm"):
    return seq(*[seq(tone(f, dur, kind), silence(gap)) for f in freqs])


SOUNDS = {
    # rising "projector starting" arpeggio with a shimmer
    "startup": lambda: mix(notes([392, 494, 587, 784], 0.16), seq(silence(0.55), tone(1568, 0.5, "sine", 0.25, vibrato=6))),
    # falling arpeggio, slow fade
    "shutdown": lambda: notes([784, 587, 494, 392, 294], 0.17, kind="warm"),
    # low urgent pulses: throttle
    "throttle_warning": lambda: seq(*[seq(tone(330, 0.14, "square"), silence(0.08)) for _ in range(4)]),
    # two-tone hi/lo alert: switches
    "switch_warning": lambda: seq(*[seq(tone(880, 0.12, "square"), tone(660, 0.12, "square"), silence(0.05)) for _ in range(3)]),
    # upward sweep + confirmation double beep
    "armed": lambda: seq(tone(300, 0.35, "tri", freq_end=1200), silence(0.05), tone(1200, 0.08), silence(0.05), tone(1200, 0.08)),
    # downward sweep, "powering down"
    "disarmed": lambda: seq(tone(1200, 0.45, "tri", freq_end=250), silence(0.04), tone(250, 0.12, "warm")),
    # warbling dropout
    "telemetry_lost": lambda: seq(tone(700, 0.4, "square", vibrato=14), silence(0.06), tone(520, 0.4, "square", vibrato=14)),
    # bright ascending chime
    "telemetry_recovered": lambda: notes([660, 880, 1320], 0.11, gap=0.02, kind="sine"),
    # alternating siren "pull up"
    "turtle": lambda: seq(*[seq(tone(600, 0.18, "tri", freq_end=900), tone(900, 0.18, "tri", freq_end=600)) for _ in range(4)]),
}


def main():
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "examples"
    outdir.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        path = outdir / f"{name}.wav"
        write(path, make())
        print("wrote", path)


if __name__ == "__main__":
    main()
