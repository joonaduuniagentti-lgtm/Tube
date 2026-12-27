import concurrent.futures
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from desktop import host

samples = {
    "Bilibili":"www.bilibili.com/video/BV1bK411W797?p=1",
    "Vimeo":"vimeo.com/33951933",
    "Dailymotion":"www.dailymotion.com/video/x5kes7",
    "Twitch":"www.twitch.tv/videos/6528877",
    "Instagram":"www.instagram.com/reel/Chunk8-jurw/",
    "TikTok":"www.tiktok.com/@patroxofficial/video/6742501081818877190",
    "Facebook":"www.facebook.com/cnn/videos/10155529876156509/",
    "X":"x.com/BTNBrentYarina/status/705235433198714880",
    "Reddit":"www.reddit.com/r/aww/comments/90bu6w/heat_index_was_110_degrees_so_we_offered_him_a/",
    "File":"developer.mozilla.org/shared-assets/videos/flower.mp4",
    "YouTube":None,
}


def spec(name):
    job = dict(key="YE7VzlLtp-4",format="mp4",quality=1080,start=0,end=2000,exact=True,mute=True)
    if samples[name]:
        job.update(link="https://"+samples[name],key="net_sample_1")
    return job


def check(name):
    try:
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            job = spec(name)
            if name in ("File","YouTube"):
                tools = {t:shutil.which(t) for t in ("yt-dlp","ffmpeg","ffprobe","deno")}
                if name=="YouTube":
                    job.update(quality=360,start=15000,end=18500)
                file = host.execute(job,tools,folder/"out",[],folder/"work")
                return f"verified {file.stat().st_size}"
            opts = host.arguments(dict(job,start=0,end=-1,mute=False,quality=4320),folder)
            p = subprocess.run(["yt-dlp","--js-runtimes","deno",*opts[:-1],"--simulate","--skip-download",
                            "--retries","1","-J",opts[-1]],capture_output=True,timeout=70,text=True)
            if p.returncode:
                return host.diagnosis(p.stderr)
            info = json.loads(p.stdout)
            item = (info.get("entries") or [info])[0]
            return "formats OK" if item.get("formats") or item.get("url") else "no formats"
    except Exception as exc:
        return host.diagnosis(str(exc))


if __name__=="__main__":
    host.report = lambda *a,**kw: None
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        results = dict(zip(samples,pool.map(check,samples)))
    for name,value in results.items():
        print("Remote check",name,value[:170])
    if not all(v.startswith(("verified","formats OK")) for v in results.values()):
        raise SystemExit(1)
