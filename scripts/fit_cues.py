"""Place reviewed mono WAV takes in nonoverlapping time windows."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 24000


def decode(path, tempo=1.0):
    filters = [] if tempo == 1 else ["-af", f"atempo={tempo:.9f}"]
    data = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:a:0",
         *filters, "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    )
    return np.frombuffer(data, "<f4")


def assemble(manifest, output, duration, max_tempo):
    if duration <= 0 or not 1 <= max_tempo <= 2:
        raise ValueError("Expected positive duration and maximum tempo between 1 and 2")
    canvas = np.zeros(round(duration * RATE), dtype=np.float32)
    cues = json.loads(manifest.read_text(encoding="utf-8"))
    if not cues:
        raise ValueError("Empty cue list")
    last = 0
    overflow = []
    for i, cue in enumerate(cues, 1):
        start, end = (round(cue[k] * RATE) for k in ("start", "end"))
        if not last <= start < end <= len(canvas):
            raise ValueError(f"Invalid interval at cue {i}")
        last = end
        path = manifest.parent / cue["take"]
        width = end - start
        wav = decode(path)
        if not len(wav) or not np.any(wav):
            raise ValueError(f"Empty recording at cue {i}")
        required = len(wav) / width
        if required > 1 and max_tempo > 1 and required <= max_tempo:
            wav = decode(path, min(max_tempo, required + 0.02))
            if len(wav) > width:
                wav = decode(path, max_tempo)
        if required > max_tempo or len(wav) > width:
            overflow.append(f"{i} {cue['zh']} | {width/RATE:.2f}s window, {required:.2f}× needed")
            continue
        edge = min(round(RATE * 0.004), len(wav)//2)
        wav = wav.copy()
        if edge:
            fade = np.linspace(0, 1, edge)
            wav[:edge] *= fade
            wav[-edge:] *= fade[::-1]
        at = start + (width - len(wav)) // 2
        canvas[at:at+len(wav)] = wav
    if overflow:
        raise ValueError("Shorten or reassign these cues before export\n" + "\n".join(overflow))
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        candidate = Path(directory) / "voice.wav"
        sf.write(candidate, canvas, RATE, subtype="PCM_24")
        candidate.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--duration", required=True, type=float)
    parser.add_argument("--max-tempo", type=float, default=1.12)
    assemble(**vars(parser.parse_args()))
