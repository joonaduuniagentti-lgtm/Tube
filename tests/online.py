import concurrent.futures
import json
import sys
from pathlib import Path
import shutil
import subprocess
import tempfile
from desktop import host

samples = {
    "Bilibili":"www.bilibili.com/video/BV1vL411G7N7/",
    "Vimeo":"vimeo.com/1084537",
    "Dailymotion":"www.dailymotion.com/video/x9yfz8u",
    "Twitch":"www.twitch.tv/videos/6528877",
    "Instagram":"www.instagram.com/reel/Chunk8-jurw/",
    "TikTok":"www.tiktok.com/@patroxofficial/video/6742501081818877190",
    "Facebook":"www.facebook.com/cnn/videos/10155529876156509/",
    "X":"x.com/starwars/status/665052190608723968",
    "Reddit":"www.reddit.com/r/videos/comments/6rrwyj/that_small_heart_attack/",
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
                    job.update(quality=360,start=15000,end=18500,verify=True,videoOnlyTest=True)
                file = host.execute(job,tools,folder/"out",[],folder/"work")
                return "verified" if file=="verified" else f"verified {file.stat().st_size}"
            opts = host.arguments(dict(job,start=0,end=-1,mute=False,quality=4320),folder)
            p = subprocess.run(["yt-dlp","--js-runtimes","deno",*opts[:-1],"--simulate","--skip-download",
                            "--retries","1","-J",opts[-1]],capture_output=True,timeout=70,text=True)
            if p.returncode:
                return host.diagnosis(p.stderr)
            info = json.loads(p.stdout)
            item = (info.get("entries") or [info])[0]
            if any(f.get("acodec")=="none" and f.get("vcodec") not in (None,"none") for f in item.get("formats") or []):
                opts = host.arguments(job,folder)
                opts[opts.index("-f")+1]="bv[acodec=none][height<=?1080]"
                clip = subprocess.run(["yt-dlp","--js-runtimes","deno",*opts],capture_output=True,timeout=80,text=True)
                output=next(folder.glob("*.mp4"),None)
                if clip.returncode or not output:
                    return "formats OK, clip failed "+host.diagnosis(clip.stderr)
                subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(output),"-map","0:V:0","-f","null","-"],check=True)
                return f"verified {output.stat().st_size}"
            return "formats OK" if item.get("formats") or item.get("url") else "no formats"
    except Exception as exc:
        return host.diagnosis(str(exc))


if __name__=="__main__":
    host.report = lambda *a,**kw: None
    names = sys.argv[1:] or list(samples)
    if names==["File"]:
        tools = {t:shutil.which(t) for t in ("yt-dlp","ffmpeg","ffprobe","deno")}
        status = check("YouTube")
        if status.startswith("verified"):
            print("Remote check YouTube",status)
        else:
            print("::warning::YouTube test incomplete",status[:160])
        for source,url in [("Yle","https://areena.yle.fi/1-76073132")]:
            job = dict(spec("YouTube"),format="preview",lookup="test",start=0,end=-1)
            if url:
                job.update(key="net_test_1",link=url)
            with tempfile.TemporaryDirectory() as work:
                try:
                    data = host.execute(job,tools,Path(work),[],Path(work))
                    print("Metadata",source,data["blocked"] or ("available" if data["available"] else "unknown"),data["height"])
                except (RuntimeError,ValueError) as err:
                    print("Metadata",source,host.diagnosis(str(err)))
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        results = dict(zip(names,pool.map(check,names)))
    for name,value in results.items():
        print("Remote check",name,value[:170])
    if not all((v.startswith("verified") or v=="formats OK") for v in results.values()):
        raise SystemExit(1)
