import functools
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from desktop import host


class Local(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass


class Media(unittest.TestCase):
    def test_estimate(self):
        info = host.inspect_video(dict(title="A",duration=8,formats=[
            dict(height=720,ext="mp4",filesize=500000,vcodec="avc1")]),0)
        self.assertEqual(info["duration"],8000)
        self.assertEqual(info["rates"],[[720,500,"mp4"]])
        self.assertIn("vahvistusta",host.diagnosis("Sign in to confirm"))
        self.assertFalse(host.safe_image("https://i.ytimg.com.invalid/x"))

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"),"CI")
    def test_stream(self):
        tools = {name: shutil.which(name) for name in ("ffmpeg","ffprobe","yt-dlp","deno")}
        self.assertTrue(all(tools.values()))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x240:r=24","-t","6",
                "-c:v","libx264","-g","12","-movflags","+faststart",str(path/"sample.mp4")],check=True)
            server = ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Local,directory=temp))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            build = host.arguments
            def args(*params):
                values = build(*params)
                values[-1] = "http://127.0.0.1:%s/sample.mp4"%server.server_port
                values[values.index("-f")+1]="best"
                return values
            job = dict(key="Ab_01234-56",quality=720,start=500,end=2500,exact=True)
            with patch.object(host,"arguments",args),patch.object(host,"report"):
                for fmt in ["gif","jpg","mp4"]:
                    spec = dict(job,format=fmt)
                    if fmt=="mp4":
                        spec["pieces"]=[dict(start=500,end=2500),dict(start=3000,end=4000)]
                    target = host.execute(spec,tools,path/"out",[],path/fmt)
                    self.assertTrue(target.stat().st_size>100)
                    subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(target),"-f","null","-"],check=True)
                    if fmt!="jpg":
                        length = subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
                                                         "-of","csv=p=0",str(target)])
                        self.assertAlmostEqual(float(length),3 if fmt=="mp4" else 2,delta=.18)
