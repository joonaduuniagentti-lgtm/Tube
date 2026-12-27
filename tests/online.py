import re

import subprocess
import tempfile
from pathlib import Path
from desktop.host import arguments

job = dict(key="YE7VzlLtp-4", format="mp4", quality=360, start=15000, end=18500, mute=True)
with tempfile.TemporaryDirectory() as work:
    args = arguments(job, Path(work))
    assert args[args.index("-f") + 1].startswith("bv[")
    cmd = ["yt-dlp", "--js-runtimes", "deno", *args]
    p = subprocess.run(cmd, capture_output=True, timeout=160, text=True)
    if p.returncode:
        reason = next((v for v in ("Sign in", "bot", "403", "429", "not available", "Requested format", "network", "SSL", "No video formats") if v.lower() in p.stderr.lower()), "unknown")
        print("Remote check:", reason)
        print(re.sub(r"https?://\S+", "...",p.stderr[-750:]))
        raise SystemExit(1)
    target = next(Path(work).glob("*.mp4"))
    stats = subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-count_frames",
        "-show_entries","stream=width,height,nb_read_frames","-of","csv=p=0",str(target)], text=True)
    assert int(stats.strip().split(",")[-1]) >= 10
    subprocess.run(["ffmpeg","-v","error","-i",str(target),"-frames:v","5","-f","null","-"],check=True)
    print("Remote check: OK",target.stat().st_size,stats.strip())
