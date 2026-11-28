"""Run a bounded, resumable dubbing phase in an authenticated Colab CLI session."""
import argparse
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

WORKER = Path(__file__).with_name("cloud_worker.py")


def cli(session, *args, code=None, attempts=3, timeout=120):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    env.setdefault("COLAB_CLI_ASSIGN_RETRIES", "1")
    message = ""
    for attempt in range(attempts):
        try:
            result = subprocess.run(["colab", *args, "-s", session], input=code, text=True,
                                    encoding="utf-8", errors="replace", capture_output=True,
                                    timeout=timeout, env=env)
            if not result.returncode:
                return result.stdout.strip()
            message = re.sub(r"(?:https?|wss?)://\S+|eyJ[\w.-]+", "[endpoint]", result.stdout + result.stderr)
        except subprocess.TimeoutExpired:
            message = f"Colab CLI {args[0]} timed out"
        if attempt + 1 < attempts:
            time.sleep(3 * (attempt+1))
    raise RuntimeError(message[-1300:])


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def run(phase, job, gpu, minutes, only):
    job = job.resolve()
    session = f"dub-{uuid.uuid4().hex[:10]}"
    print(f"Colab session {session} ({gpu})", flush=True)
    if phase == "prepare":
        items = [job / "source.m4a"]
        dependencies = ["demucs", "openai-whisper"]
    else:
        items = [job / "reference.wav"]
        dependencies = ["qwen-tts"]
    with tempfile.TemporaryDirectory(dir=job) as dirname:
        temp = Path(dirname)
        if phase == "synthesize":
            cues = read_json(job / "cues.json")
            if only:
                cues = [cue for cue in cues if cue["id"] in only]
                if {cue["id"] for cue in cues} != set(only):
                    raise ValueError("Unknown cue ID in --only")
            if not cues or any(not re.fullmatch(r"[A-Za-z0-9_-]+", c["id"]) for c in cues):
                raise ValueError("Use a unique alphanumeric cue ID, with optional hyphens or underscores")
            if len({cue["id"] for cue in cues}) != len(cues):
                raise ValueError("Duplicate cue IDs")
            (temp / "cues.json").write_text(json.dumps(cues, ensure_ascii=False), encoding="utf-8")
            items.append(temp / "cues.json")
        bundle = temp / "input.tgz"
        with tarfile.open(bundle, "w:gz") as archive:
            for path in [WORKER, *items]:
                archive.add(path, arcname=path.name)
        started = False
        try:
            cli(session, "new", "--gpu", gpu, attempts=1, timeout=330)
            started = True
            cli(session, "upload", str(bundle), "/content/input.tgz", attempts=5, timeout=240)
            shell = ("set -e; cd /content; tar -xzf input.tgz; "
                     f"python -m pip install -q {' '.join(dependencies)}; "
                     f"python -u cloud_worker.py {phase} /content")
            code = f"""from pathlib import Path
import subprocess, shlex
flag = Path('/content/started')
if not flag.exists():
    command = {shell!r}
    status = '; code=$?; printf %s "$code" > /content/status.part; mv /content/status.part /content/status'
    log = open('/content/job.log', 'w')
    job = subprocess.Popen(['bash', '-c', 'bash -c ' + shlex.quote(command) + status],
                           stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    flag.write_text(str(job.pid))
print(flag.read_text())
"""
            cli(session, "exec", "--timeout", "100", code=code, attempts=4, timeout=185)
            deadline = time.monotonic() + minutes * 60
            last = ""
            while time.monotonic() < deadline:
                try:
                    cli(session, "download", "/content/status", str(temp/"status"), attempts=1, timeout=45)
                except RuntimeError:
                    try:
                        cli(session, "download", "/content/job.log", str(temp/"log"), attempts=1, timeout=35)
                        log = (temp/"log").read_text(encoding="utf-8", errors="replace")
                        status = log.splitlines()[-1][:180] if log.splitlines() else ""
                        if status and status != last:
                            print(status, flush=True)
                            last = status
                    except RuntimeError:
                        pass
                    time.sleep(12)
                    continue
                if (temp/"status").read_text().strip() != "0":
                    cli(session, "download", "/content/job.log", str(job/"colab-error.log"))
                    raise RuntimeError(f"Remote worker failed. See {job/'colab-error.log'}")
                result = temp / "result.tgz"
                cli(session, "download", "/content/result.tgz", str(result), timeout=240)
                with tarfile.open(result) as archive:
                    archive.extractall(temp / "result", filter="data")
                if phase == "synthesize":
                    destination = job / "takes"
                    destination.mkdir(exist_ok=True)
                    index = destination / "takes.json"
                    records = {r["id"]: r for r in read_json(index)} if index.exists() else {}
                    new = read_json(temp/"result/takes.json")
                    if {r["id"] for r in new} != {c["id"] for c in cues}:
                        raise ValueError("Incomplete downloaded take index")
                    for record in new:
                        (temp/"result"/record["take"]).replace(destination/record["take"])
                        records[record["id"]] = record
                    part = index.with_suffix(".part")
                    part.write_text(json.dumps(list(records.values()), ensure_ascii=False), encoding="utf-8")
                    part.replace(index)
                else:
                    for name in ("vocals.flac", "background.flac", "transcript.json"):
                        (temp/"result"/name).replace(job/name)
                print(f"{phase} complete: {job}", flush=True)
                return
            raise TimeoutError(f"Colab job exceeded {minutes} minutes")
        finally:
            if started:
                cli(session, "stop", attempts=4)
                print(f"Stopped {session}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["prepare", "synthesize"])
    parser.add_argument("job", type=Path)
    parser.add_argument("--gpu", default="T4")
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--only", nargs="+", metavar="CUE_ID")
    run(**vars(parser.parse_args()))
