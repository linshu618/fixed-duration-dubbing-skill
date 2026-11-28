"""Download a source or render a verified Mandarin dub from a translated job."""
import argparse
import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from timeline import duration, media, mux, stream


def ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", *args],
                   cwd=cwd, check=True)


def fetch(url, job):
    resolver = subprocess.check_output(["yt-dlp", "--no-playlist", "--no-simulate",
        "--socket-timeout", "20", "--retries", "2", "--print", "after_move:filepath",
        "-f", "bv[ext=mp4][vcodec^=avc1][height<=1080]+ba[ext=m4a]/b[ext=mp4]/bv+ba/b",
        "--merge-output-format", "mp4", "-o", str(job/"download.%(ext)s"), "--", url],
        encoding="utf-8", errors="replace")
    file = Path(resolver.strip().splitlines()[-1])
    # Keep the downloaded picture's rate and frame times on the working MP4.
    source = job / "source.mp4"
    ffmpeg("-i", str(file), "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", str(source))
    ffmpeg("-i", str(source), "-vn", "-ac", "2", "-c:a", "aac", "-b:a", "160k", str(job/"source.m4a"))
    print(source)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def stamp(seconds):
    total, ms = divmod(round(seconds * 1000), 1000)
    minutes, seconds = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def render(job, output, max_tempo, font):
    # Import optional local audio dependencies only for render.
    from fit_cues import assemble

    source = job / "source.mp4"
    video = stream(media(source), "video")
    length = float(duration(video))
    cues = read(job/"cues.json")
    takes = {r["id"]: r for r in read(job/"takes/takes.json")}
    if not cues or len({c["id"] for c in cues}) != len(cues):
        raise ValueError("Expected a nonempty cue list with unique IDs")
    placements, lines = [], []
    for i, cue in enumerate(cues, 1):
        take = takes.get(cue["id"])
        if not take or take["zh"] != cue["zh"] or take.get("spoken") != cue.get("spoken"):
            raise ValueError(f"Synthesize the current text for cue {cue['id']}")
        name = take["take"]
        if Path(name).name != name:
            raise ValueError("Expected take file in the takes folder")
        placements.append(dict(start=cue["start"], end=cue["end"], zh=f'{cue["id"]} {cue["zh"]}',
                               take=str((job/"takes"/name).resolve())))
        lines.append(f'{i}\n{stamp(cue["start"])} --> {stamp(cue["end"])}\n{cue["zh"]}')
    with tempfile.TemporaryDirectory(dir=job) as directory:
        temp = Path(directory)
        manifest = temp/"placements.json"
        manifest.write_text(json.dumps(placements, ensure_ascii=False), encoding="utf-8")
        voice = temp/"voice.wav"
        assemble(manifest, voice, length, max_tempo)
        subtitles = temp/"captions.srt"
        subtitles.write_text("\n\n".join(lines)+"\n", encoding="utf-8")
        picture = temp/"picture.mp4"
        scale = str(Fraction(video["time_base"]).denominator)
        style = f"FontName={font},FontSize=19,Outline=2,Shadow=0,MarginV=16"
        ffmpeg("-i", str(source), "-map", "0:v:0", "-an", "-vf",
               f"subtitles=captions.srt:force_style='{style}'", "-fps_mode", "passthrough",
               "-enc_time_base", video["time_base"], "-video_track_timescale", scale,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(picture), cwd=temp)
        mixed = temp/"mixed.wav"
        ffmpeg("-i", str(voice), "-i", str(job/"background.flac"), "-filter_complex",
               "[0:a]pan=stereo|c0=c0|c1=c0,loudnorm=I=-16:TP=-2:LRA=9[v];"
               "[1:a]volume=-4dB[b];[v][b]amix=inputs=2:duration=longest:normalize=0,"
               "alimiter=limit=0.92:latency=1,aresample=48000,asetpts=N/SR/TB[a]",
               "-map", "[a]", "-c:a", "pcm_s24le", str(mixed))
        mux(source, picture, mixed, output)
        output.with_suffix(".srt").write_text(subtitles.read_text(encoding="utf-8"), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    download = commands.add_parser("fetch")
    download.add_argument("url")
    download.add_argument("job", type=Path)
    export = commands.add_parser("render")
    export.add_argument("job", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument("--max-tempo", type=float, default=1.12)
    export.add_argument("--font", default="Microsoft YaHei")
    args = parser.parse_args()
    job = args.job.resolve()
    if args.stage == "fetch":
        job.mkdir(parents=True, exist_ok=True)
        fetch(args.url, job)
    else:
        render(job, args.output.resolve(), args.max_tempo, args.font)
