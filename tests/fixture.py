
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
    if job.get("testSync"):
        cmd[-1] = "http://127.0.0.1:8123/sync.mp4"
        if "--force-keyframes-at-cuts" in cmd:
            cmd[cmd.index("--downloader-args")+1] += " -af asetpts=PTS+0.45/TB"
    if job.get("testEncoder") and "--force-keyframes-at-cuts" in cmd:
        i = cmd.index("--downloader-args")+1
        cmd[i] += " -c:v missing_test_encoder"
    return cmd

run = execute

def execute(job,*args):
    result = run(job,*args)
    if job.get("testEncoder") or job.get("localCut"):
        assert job.get("rendered"),"local render"
    if job.get("smart"):
        assert job.get("copied",0)>0,"smart"
    if job.get("testSync"):
        assert job.get("resynced"),"timing recovery"
    return result

main()
