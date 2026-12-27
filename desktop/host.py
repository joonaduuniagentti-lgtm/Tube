import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent
PROFILES = json.loads((ROOT.parent / "ui/profiles.json").read_text(encoding="utf-8"))
WINDOWS = os.name == "nt"


def read(stream):
    head = stream.read(4)
    if not head:
        return None
    size, = struct.unpack("=I", head)
    if not 0 < size <= 16384:
        raise ValueError("Invalid size")
    return json.loads(stream.read(size))


def report(state, detail, percent=-1):
    data = json.dumps(dict(state=state, detail=detail, percent=percent)).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


def arguments(job, folder):
    key, fmt, quality = job["key"], job["format"], job["quality"]
    start, end = job["start"], job["end"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", key):
        raise ValueError("Tarkista linkki.")
    if fmt not in ("mp4", "mkv", "mp3", "m4a", "opus") or quality not in (360, 480, 720, 1080, 1440, 2160):
        raise ValueError("Tarkista asetukset.")
    if not (type(start) is int and type(end) is int and 0 <= start < 360000000 and
            (end == -1 or start < end < 360000000)):
        raise ValueError("Tarkista ajat.")
    section = start > 0 or end != -1
    exact = section and job.get("exact")
    profile = "avc" if exact and fmt == "mp4" else fmt
    if job.get("mute") and fmt == "mp4":
        profile = "silent"
    args = PROFILES["base"] + [s.replace("@", str(quality)) for s in PROFILES[profile]]
    stamp = ""
    if section:
        until = "inf" if end == -1 else str(end/1000)
        stamp = f" [{start}-{end if end != -1 else ''}]"
        args += ["--download-sections", f"*{start/1000}-{until}"]
        if exact:
            args.append("--force-keyframes-at-cuts")
    else:
        if job.get("meta"):
            args.append("--embed-metadata")
        if job.get("subs") and fmt in ("mp4", "mkv"):
            args += PROFILES["subs"]
    template = str(folder).replace("%", "%%") + os.sep + "%(title).65B [%(id)s]" + stamp + ".%(ext)s"
    return args + ["--encoding", "utf-8", "-o", template, "https://www.youtube.com/watch?v=" + key]


def publish(file, out):
    for i in range(1000):
        target = out / (file.name if i == 0 else f"{file.stem} ({i}){file.suffix}")
        try:
            os.link(file, target)
            return target
        except FileExistsError:
            continue
        except OSError:
            try:
                handle = target.open("xb")
            except FileExistsError:
                continue
            try:
                with file.open("rb") as src, handle:
                    shutil.copyfileobj(src, handle)
                return target
            except Exception:
                target.unlink(missing_ok=True)
                raise
    raise FileExistsError("Liian monta samannimistä tiedostoa.")


def stop(proc):
    if proc.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def execute(job, tools, out, cancelled):
    out.mkdir(exist_ok=True, parents=True)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(Path(p).parent) for p in tools.values()] + [env.get("PATH", "")])
    with tempfile.TemporaryDirectory(dir=out, prefix=".work-") as work:
        args = [tools["yt-dlp"], "--ffmpeg-location", str(Path(tools["ffmpeg"]).parent),
                "--js-runtimes", "deno:" + tools["deno"]] + arguments(job, Path(work))
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", env=env, start_new_session=not WINDOWS,
                                creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
        finished = threading.Event()

        def watch():
            while not finished.wait(.15):
                if cancelled.is_set():
                    stop(proc)
                    return

        threading.Thread(target=watch, daemon=True).start()
        error = "Käsittely epäonnistui."
        last = 0
        try:
            report("running", "Rajataan…" if job["start"] or job["end"] >= 0 else "Haetaan…")
            for line in proc.stdout:
                if "ERROR:" in line:
                    error = re.sub(r"https?://\S+", "…", line.strip())[:210]
                progress = re.search(r"\[download\]\s+([\d.]+)%", line)
                if progress and time.monotonic() - last >= .4:
                    last = time.monotonic()
                    report("running", line[10:].strip()[:100], int(float(progress[1])))
                elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoRemuxer]")):
                    report("running", "Viimeistellään…")
            code = proc.wait()
        finally:
            finished.set()
            stop(proc)
            proc.wait()
            proc.stdout.close()
        if cancelled.is_set():
            return report("cancel", "Peruttu")
        if code:
            raise RuntimeError(error)
        paths = [p for p in Path(work).glob("*." + job["format"]) if p.is_file() and p.stat().st_size]
        if not paths:
            raise RuntimeError("Tiedostoa ei muodostunut.")
        result = publish(max(paths, key=lambda p:p.stat().st_size), out)
        report("done", result.name, 100)


def main():
    if WINDOWS:
        import msvcrt
        for stream in (sys.stdin, sys.stdout):
            msvcrt.setmode(stream.fileno(), os.O_BINARY)
    job = read(sys.stdin.buffer)
    if not job:
        return
    cancel = threading.Event()

    def control():
        try:
            os.read(sys.stdin.fileno(), 4)
        finally:
            cancel.set()

    threading.Thread(target=control, daemon=True).start()
    try:
        tools = json.loads((Path.home() / ".fi.tube.app" / "paths.json").read_text(encoding="utf-8"))
        execute(job, tools, Path.home() / "Downloads" / "Tube", cancel)
    except Exception as exc:
        report("error", str(exc)[:240])


if __name__ == "__main__":
    main()
