"""Colab worker for source preparation and Qwen voice synthesis."""
import argparse
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path


def command(*args):
    subprocess.run(args, check=True)


def prepare(folder):
    import whisper

    source = folder / "source.m4a"
    command(sys.executable, "-m", "demucs.separate", "-n", "htdemucs", "--two-stems=vocals",
            "-d", "cuda", "-o", str(folder / "separated"), str(source))
    stems = folder / "separated/htdemucs/source"
    vocals, background = folder / "vocals.flac", folder / "background.flac"
    command("ffmpeg", "-v", "error", "-y", "-i", str(stems/"vocals.wav"), "-ac", "1",
            "-ar", "24000", str(vocals))
    command("ffmpeg", "-v", "error", "-y", "-i", str(stems/"no_vocals.wav"), str(background))
    model = whisper.load_model(os.environ.get("DUB_WHISPER_MODEL", "turbo"), device="cuda")
    raw = model.transcribe(str(vocals), word_timestamps=True, fp16=True)
    words = [w for s in raw["segments"] for w in s.get("words", []) if w["word"].strip()]
    if not words:
        raise ValueError("No timed speech found")
    groups = [[words[0]]]
    for word in words[1:]:
        group = groups[-1]
        previous = group[-1]
        gap = word["start"] - previous["end"]
        length = previous["end"] - group[0]["start"]
        punct = previous["word"].rstrip().endswith((".", "?", "!", "。", "？", "！"))
        if gap >= .50 or length >= 7 or (punct and length >= 1.6):
            groups.append([word])
        else:
            group.append(word)
    cues = []
    for group in groups:
        start, end = float(group[0]["start"]), float(group[-1]["end"])
        if cues:
            start = max(start, cues[-1]["end"])
        if end > start:
            cues.append(dict(start=round(start, 3), end=round(end, 3),
                             text="".join(w["word"] for w in group).strip()))
    text = folder / "transcript.json"
    text.write_text(json.dumps(dict(language=raw["language"], cues=cues, words=words),
                               ensure_ascii=False, indent=2), encoding="utf-8")
    return [vocals, background, text]


def synthesize(folder):
    import hashlib
    import re
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    model_id = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    model = Qwen3TTSModel.from_pretrained(model_id, device_map="cuda:0", dtype=dtype)
    reference = folder / "reference.wav"
    prompt = model.create_voice_clone_prompt(ref_audio=str(reference), x_vector_only_mode=True)
    cues = json.loads((folder / "cues.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(reference.read_bytes() + model_id.encode()).hexdigest()
    digits = str.maketrans("0123456789", "零一二三四五六七八九")
    output = []
    records = []
    for offset in range(0, len(cues), 4):
        batch = cues[offset:offset+4]
        texts = [c.get("spoken") or re.sub(r"(?<!\d)\d{4}(?=\s*年)",
                 lambda m: m[0].translate(digits), c["zh"]) for c in batch]
        waves, rate = model.generate_voice_clone(text=texts, language=["Chinese"]*len(texts),
                                                  voice_clone_prompt=prompt*len(texts), max_new_tokens=300)
        if len(waves) != len(batch):
            raise RuntimeError("Incomplete voice batch")
        for cue, wave, text in zip(batch, waves, texts):
            key = hashlib.sha256((digest + text).encode()).hexdigest()[:12]
            target = folder / f"{cue['id']}-{key}.wav"
            # Preserve consonants and trailing syllables when removing model padding.
            wave = np.asarray(wave, dtype=np.float32).flatten()
            peak = np.max(np.abs(wave), initial=0)
            active = np.flatnonzero(np.abs(wave) > max(.001, peak*.012))
            if not len(active):
                raise ValueError(f"Silent voice take {cue['id']}")
            wave = wave[max(0, active[0]-round(rate*.035)):active[-1]+1+round(rate*.045)]
            sf.write(target, wave, rate, subtype="PCM_24")
            output.append(target)
            records.append(dict(id=cue["id"], zh=cue["zh"], spoken=cue.get("spoken"), take=target.name))
        print(f"{min(offset+4, len(cues))}/{len(cues)} takes", flush=True)
    index = folder / "takes.json"
    index.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    return [*output, index]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["prepare", "synthesize"])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    files = (prepare if args.phase == "prepare" else synthesize)(args.folder)
    part = args.folder / "result.part"
    with tarfile.open(part, "w:gz") as archive:
        for file in files:
            archive.add(file, arcname=file.name)
    part.replace(args.folder / "result.tgz")
