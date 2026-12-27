
original = arguments

def arguments(job, folder):
    cmd = original(job, folder)
    if job["key"] == "Ab_01234-56":
        cmd[-1] = "http://127.0.0.1:8123/sample.mp4"
        cmd[cmd.index("-f")+1] = "best"
    return cmd

main()
