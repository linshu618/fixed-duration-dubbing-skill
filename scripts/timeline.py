"""Check frame timing and package a mixed dub on a zero-start MP4 timeline."""

import argparse
import json
import math
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path


def probe(path, *options):
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", *options, "-of", "json", str(path)]
    )
    return json.loads(raw)


def media(path):
    return probe(path, "-show_streams", "-show_format")


def stream(info, kind):
    return next((s for s in info["streams"] if s["codec_type"] == kind), None)


def duration(track):
    return int(track["duration_ts"]) * Fraction(track["time_base"])


def frame_times(path, video):
    packets = probe(path, "-select_streams", "v:0", "-show_packets",
                    "-show_entries", "packet=pts")["packets"]
    time_base = Fraction(video["time_base"])
    return sorted(int(packet["pts"]) * time_base for packet in packets)


def check_picture(reference, picture):
    a, b = stream(media(reference), "video"), stream(media(picture), "video")
    if not a or not b:
        raise ValueError("Both files must contain video")
    if duration(a) != duration(b):
        raise ValueError("Video stream durations differ")
    pts = frame_times(reference, a)
    if not pts or pts != frame_times(picture, b):
        raise ValueError("Video frame presentation times differ")
    return len(pts), duration(a)


def verify(reference, output):
    count, picture_length = check_picture(reference, output)
    expected, actual = media(reference), media(output)
    src_sound, dst_sound = stream(expected, "audio"), stream(actual, "audio")
    if dst_sound is None or int(dst_sound.get("start_pts", -1)) != 0:
        raise ValueError("Output requires a zero-start audio stream")
    if src_sound is not None and duration(src_sound) != duration(dst_sound):
        raise ValueError("Audio stream durations differ")
    source_length = Fraction(expected["format"]["duration"])
    result_length = Fraction(actual["format"]["duration"])
    tolerance = Fraction(1, 1_000_000) if src_sound else Fraction(1, int(dst_sound["sample_rate"]))
    if abs(source_length-result_length) > tolerance:
        raise ValueError("Container durations differ")
    print(f"{count} picture packets at original times, picture {float(picture_length):.6f}s, "
          f"container {float(result_length):.6f}s")


def mux(reference, picture, audio, output):
    check_picture(reference, picture)
    info = media(reference)
    sound, video = stream(info, "audio"), stream(info, "video")
    if int(video.get("start_pts", -1)) != 0 or (sound and int(sound.get("start_pts", -1)) != 0):
        raise ValueError("This helper requires a zero-start source timeline")
    rate = int(sound["sample_rate"]) if sound else 48000
    length = duration(sound) if sound else duration(video)
    exact_samples = length * rate
    if sound and exact_samples.denominator != 1:
        raise ValueError("Reference audio duration is not a whole number of samples")
    samples = round(exact_samples)
    video_scale = Fraction(video["time_base"]).denominator
    movie_scale = math.lcm(rate, video_scale)
    # Encode continuous PCM first. A timeline discontinuity from an input filter
    # can otherwise survive atrim as an unexpectedly long MP4 audio track.
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        pcm = Path(directory) / "mix.wav"
        candidate = Path(directory) / "candidate.mp4"
        filters = f"aresample={rate},asetpts=N/SR/TB,apad,atrim=end_sample={samples},asetpts=N/SR/TB"
        base = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y"]
        subprocess.run([*base, "-i", str(audio), "-map", "0:a:0", "-af", filters,
                        "-c:a", "pcm_s24le", str(pcm)], check=True)
        pcm_sound = stream(media(pcm), "audio")
        if duration(pcm_sound) * rate != samples:
            raise ValueError("PCM sample count differs from target")
        subprocess.run([*base, "-i", str(picture), "-i", str(pcm), "-map", "0:v:0",
                        "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-video_track_timescale", str(video_scale), "-movie_timescale", str(movie_scale),
                        "-metadata:s:a:0", "language=zho", "-movflags", "+faststart", str(candidate)], check=True)
        verify(reference, candidate)
        subprocess.run([*base, "-i", str(candidate), "-f", "null", "-"], check=True)
        candidate.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, args in (("verify", ("reference", "output")),
                          ("mux", ("reference", "picture", "audio", "output"))):
        command_parser = commands.add_parser(command)
        for arg in args:
            command_parser.add_argument(arg, type=Path)
    arguments = vars(parser.parse_args())
    command = arguments.pop("command")
    (mux if command == "mux" else verify)(**arguments)
