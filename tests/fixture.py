
original = arguments

def arguments(job, folder):
    cmd = original(job, folder)
    if job["key"] in ("Ab_01234-56","net_test_1"):
        cmd[-1] = "http://127.0.0.1:8123/sample.mp4"
        cmd[cmd.index("-f")+1] = "best"
    return cmd

main()
