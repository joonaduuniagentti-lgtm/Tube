
original = arguments
resolve_public = public_host

def public_host(host):
    if host!="media.example.org":
        resolve_public(host)


def arguments(job, folder):
    cmd = original(job, folder)
    if job.get("link")=="https://media.example.org/watch":
        cmd[-1] = "http://127.0.0.1:8123/watch.html"
    elif job["key"] in ("Ab_01234-56","net_test_1"):
        cmd[-1] = "http://127.0.0.1:8123/sample.mp4"
        cmd[cmd.index("-f")+1] = "best"
    if job.get("limited"):
        cmd[-1] = "http://127.0.0.1:8123/limited.mp4"
    if job.get("testSync"):
        cmd[-1] = "http://127.0.0.1:8123/sync.mp4"
        if job.get("split"):
            cmd = original(job, folder)
            info = folder / "fixture" / "source.json"
            info.parent.mkdir(parents=True,exist_ok=True)
            info.write_text(json.dumps(dict(id=job["key"],title="Sample",duration=31,
                extractor="test",extractor_key="Test",webpage_url="http://127.0.0.1:8123/watch",
                formats=[
                    dict(format_id="v",width=320,height=240,vcodec="avc1.64001e",acodec="none",ext="mp4",
                         url="http://127.0.0.1:8123/video.mp4"),
                    dict(format_id="a",vcodec="none",acodec="mp4a.40.2",ext="m4a",
                         url="http://127.0.0.1:8123/audio.m4a")])))
            cmd[-1:] = ["--load-info-json",str(info)]
        if "--force-keyframes-at-cuts" in cmd:
            cmd[cmd.index("--downloader-args")+1] += " -af asetpts=PTS+0.45/TB"
    if job.get("testEncoder") and "--force-keyframes-at-cuts" in cmd:
        i = cmd.index("--downloader-args")+1
        cmd[i] += " -c:v missing_test_encoder"
    return cmd

run = execute

def execute(job,*args):
    if job.get("split"):
        job["expectAudio"] = False
    result = run(job,*args)
    if job.get("split"):
        assert job.get("expectAudio"),"missing audio metadata"
    if job.get("testEncoder") or job.get("localCut"):
        assert job.get("rendered"),"local render"
    if job.get("smart"):
        assert job.get("copied",0)>0,"smart"
    if job.get("testSync"):
        assert job.get("resynced"),"timing recovery"
    return result

main()
