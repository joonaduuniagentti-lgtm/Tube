import functools
import json
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from desktop import host


class Local(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/limited.mp4","/stream-limit.mp4"):
            print("Local limit",self.path,self.headers.get("Range"),flush=True)
            self.server.limited = getattr(self.server,"limited",0)+1
            self.send_error(429)
            return
        if self.path=="/expired.mp4":
            self.server.expired += 1
            self.send_error(403)
            return
        if self.path=="/watch":
            body = b'<html><head><title>Fixture</title></head><body><video controls src="/sample.mp4"></video></body></html>'
            self.send_response(200)
            self.send_header("Content-Type","text/html")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path=="/watch.html":
            return super().do_GET()
        path = Path(self.directory)/(self.path[1:] if self.path in ("/sync.mp4","/video.mp4","/audio.m4a") else "sample.mp4")
        size = path.stat().st_size
        r = self.headers.get("Range")
        start = int(r[6:].split("-")[0]) if r else 0
        self.send_response(206 if r else 200)
        if r:
            self.send_header("Content-Range",f"bytes {start}-{size-1}/{size}")
        self.send_header("Content-Type","audio/mp4" if self.path=="/audio.m4a" else "video/mp4")
        self.send_header("Accept-Ranges","bytes")
        self.send_header("Content-Length",str(size-start))
        self.end_headers()
        with path.open("rb") as stream:
            stream.seek(start)
            try:
                while data:=stream.read(8192):
                    self.wfile.write(data)
                    self.server.sent += len(data)
                    time.sleep(.002)
            except (BrokenPipeError,ConnectionResetError):
                pass

    def log_message(self,*args):
        pass


def serve(folder):
    server = ThreadingHTTPServer(("127.0.0.1",8123),functools.partial(Local,directory=folder))
    server.sent=0
    server.serve_forever()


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
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=320x240:r=24","-f","lavfi","-i","anullsrc","-t","45",
                "-c:v","libx264","-preset","ultrafast","-bf","2","-c:a","aac","-g","48","-movflags","+faststart",str(path/"sample.mp4")],check=True)
            server = ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Local,directory=temp))
            server.sent=0
            threading.Thread(target=server.serve_forever,daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            build = host.arguments
            def args(*params):
                values = build(*params)
                if params[0].get("link"):
                    values[-1] = "http://127.0.0.1:%s/watch"%server.server_port
                    return values
                values[-1] = "http://127.0.0.1:%s/sample.mp4"%server.server_port
                if params[0].get("testExpiry") and "--check-formats" not in values:
                    values[-1] = "http://127.0.0.1:%s/expired.mp4"%server.server_port
                values[values.index("-f")+1]="best"
                if params[0].get("testEncoder") and "--force-keyframes-at-cuts" in values:
                    values[values.index("--downloader-args")+1]+=" -c:v missing_test_encoder"
                return values
            job = dict(key="Ab_01234-56",quality=720,start=500,end=2500,exact=True)
            with patch.object(host,"arguments",args),patch.object(host,"report"):
                spec = dict(job,format="mp4",smart=True,start=19250,end=24250)
                smart=host.execute(spec,tools,path/"out",[],path/"smart")
                total=(path/"sample.mp4").stat().st_size
                print("Transfer",server.sent,total,spec.get("copied"))
                self.assertLess(server.sent,total*.75)
                self.assertEqual(spec["copied"],96)
                def digest(file,n):
                    return subprocess.check_output(["ffmpeg","-v","error","-i",str(file),"-vf",f"select=eq(n\\,{n})",
                        "-frames:v","1","-an","-f","hash","-"])
                self.assertEqual(digest(smart,18),digest(path/"sample.mp4",480))
                self.assertTrue(smart.stat().st_size>100)
                server.expired=0
                recovered=host.execute(dict(job,format="mp4",testExpiry=True,start=0,end=3000),tools,path/"out",[],path/"expired")
                self.assertGreater(server.expired,0)
                self.assertTrue(host.media.layout(recovered))
                print("Recovery 403 OK")
                for method in ("testEncoder","localCut"):
                    spec = dict(job,format="mp4",quality=1080,start=0,end=3000,**{method:True})
                    output = host.execute(spec,tools,path/"out",[],path/method)
                    self.assertTrue(spec.get("rendered"))
                    self.assertTrue(host.media.layout(output))
                    streams = subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=codec_name,duration",
                                                       "-of","csv=p=0",str(output)],text=True)
                    self.assertIn("h264,3.0",streams)
                    self.assertIn("aac",streams)
                    print("Recovery",method,streams.strip())
                preview=host.execute(dict(job,format="preview",play=True),tools,path/"out",[],path/"preview")
                self.assertEqual(preview["rate"],24)
                with patch.object(host,"details",side_effect=lambda info:dict(info,duration=45)):
                    last = host.execute(dict(job,format="preview",play=True,start=44999,end=-1),tools,path/"out",[],path/"last")
                self.assertGreater(len(last["times"]),120)
                self.assertAlmostEqual(last["origin"],39000,delta=100)
                self.assertTrue(2000<len(preview["clip"])<950000)
                with patch.object(host,"public_host"):
                    page = dict(job,link="https://media.example.org/watch",key="net_page_1")
                    card = host.execute(dict(page,format="preview",lookup="test"),tools,path/"out",[],path/"card")
                    self.assertTrue(card["available"])
                    self.assertIn("Fixture",card["title"])
                    for fmt in ["mp4","mkv","mp3","m4a","opus"]:
                        output = host.execute(dict(page,format=fmt),tools,path/"out",[],path/("page-"+fmt))
                        self.assertEqual(output.suffix,"."+fmt)
                        length = subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
                                                          "-of","csv=p=0",str(output)])
                        self.assertAlmostEqual(float(length),2,delta=.2)
                        print("Page",fmt,output.stat().st_size)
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

    def test_rate(self):
        job=dict(key="Ab_01234-56",format="mp4",quality=720,start=0,end=-1)
        import urllib.error
        with patch.object(host,"image",side_effect=urllib.error.HTTPError("url",429,"limit",{},None)) as image:
            host.summary(dict(thumbnails=[dict(url="https://i.ytimg.com/"+i) for i in ("x","y")]))
            image.assert_called_once()
        for msg in ("HTTP Error 429","HTTP/1.1 429","Server returned 429","Too Many Requests"):
            e=host.download_error(["HTTP error 403",msg,"ffmpeg exited with code 8"])
            self.assertFalse(e.retry)
            self.assertIn("rajoittaa",str(e))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            guard=host.Requests(root,job)
            other=host.Requests(root,dict(job,link="https://vimeo.com/123"))
            self.assertNotEqual(other.path,guard.path)
            self.assertEqual(host.Requests(root,dict(job,link="https://youtu.be/123")).path,guard.path)
            check=lambda:None
            with patch.object(host.time,"time",return_value=1000000000):
                with self.assertRaisesRegex(host.RateLimit,"1000001201"):
                    with guard.hold(check) as (start,limited):
                        start()
                        limited("HTTP 429 Retry-After: 1200")
                with self.assertRaises(host.RateLimit):
                    with host.Requests(root,job).hold(check):
                        self.fail("service should be cooling down")
                with other.hold(check) as (start,_):
                    start()
            with patch.object(host.time,"time",return_value=1000001202):
                with self.assertRaisesRegex(host.RateLimit,"1000003003"):
                    with guard.hold(check) as (start,limited):
                        start()
                        limited("HTTP 429")
            with guard.hold(check):
                pass
            entry=dict(id=job["key"],availability="public",extractor_key="Youtube",formats=[dict(url="url")])
            for change in (dict(availability="private"),dict(cookies="secret"),dict(is_live=True)):
                guard.remember(dict(entry,**change))
                self.assertIsNone(guard.recent())
            guard.remember(entry)
            self.assertEqual(guard.recent(),entry)
            self.assertIsNone(host.Requests(root,dict(job,key="Xb_01234-56")).recent())
            os.utime(guard.cache,(1,1))
            self.assertIsNone(guard.recent())
            self.assertFalse(guard.cache.exists())

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"),"CI")
    @patch.object(host,"report")
    def test_pressure(self,report):
        from concurrent.futures import ThreadPoolExecutor
        tools = {name: shutil.which(name) for name in ("ffmpeg","ffprobe","yt-dlp","deno")}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d).resolve()
            server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Local,directory=d))
            server.sent=server.limited=0
            threading.Thread(target=server.serve_forever,daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            url="http://127.0.0.1:%s/"%server.server_port
            job=dict(key="Ab_01234-56",quality=720,start=500,end=2500,format="mp4",exact=True)
            original=host.arguments
            def opts(spec,folder):
                args=original(spec,folder)
                args[-1]=url+"limited.mp4"
                return args
            # Reproduce 4.3: three independent jobs, no shared pause.
            for _ in range(3):
                result=subprocess.run([tools["yt-dlp"],"--ignore-config","--no-playlist","--no-simulate",
                    "--retries","4","--fragment-retries","5","-N","3","--download-sections","*0.5-2.5",
                    "--force-keyframes-at-cuts",url+"limited.mp4"],capture_output=True,timeout=25,cwd=d)
                self.assertIn(b"429",result.stderr)
            before=server.limited
            self.assertGreaterEqual(before,3)
            server.limited=0
            with patch.object(host,"arguments",opts):
                def attempt(i):
                    spec = dict(job,smart=i==0) if i!=1 else dict(job,format="preview",lookup="probe")
                    with self.assertRaises(host.RateLimit) as caught:
                        host.execute(spec,tools,path/"out",[],path/str(i))
                    return str(caught.exception)
                with ThreadPoolExecutor(2) as pool:
                    first,second=pool.map(attempt,[0,1])
                self.assertEqual(first,second)
                self.assertEqual(attempt(2),first)
                print("HTTP 429 requests before/after",before,server.limited)
                self.assertEqual(server.limited,1)
                # Reuse a public extraction and reselect at the actual requested quality.
                guard=host.Requests(path,job)
                guard.path.unlink()
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x120:r=24","-t","4",
                    "-c:v","libx264","-movflags","+faststart",str(path/"sample.mp4")],check=True)
                entry=dict(id=job["key"],title="Sample",availability="public",extractor_key="Youtube",
                    extractor="youtube",duration=4,webpage_url=url+"limited.mp4",
                    formats=[dict(format_id="v",ext="mp4",width=160,height=120,vcodec="avc1",
                                  acodec="none",url=url+"sample.mp4")])
                guard.remember(entry)
                for i in [3,4]:
                    card=host.execute(dict(job,format="preview",lookup=str(i)),tools,path/"out",[],path/str(i))
                    self.assertTrue(card["available"])
                output=host.execute(job,tools,path/"out",[],path/"5")
                self.assertTrue(host.media.layout(output))
                self.assertEqual(server.limited,1)
                print("Cache hits OK")
                entry["formats"][0]["url"]=url+"stream-limit.mp4"
                guard.remember(entry)
                report.reset_mock()
                with patch.object(host,"download_error",wraps=host.download_error) as errors:
                    with self.assertRaises(host.RateLimit):
                        host.execute(job,tools,path/"out",[],path/"6")
                    if server.limited!=2:
                        print("Local diagnostics",str(errors.call_args)[:650],str(report.call_args_list)[-350:])
                self.assertEqual(server.limited,2)
                self.assertFalse(guard.cache.exists())
                print("HTTP 429 during clip OK")

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"),"CI")
    def test_choice(self):
        import yt_dlp
        def choose(policy,limit,codec="source"):
            args=host.arguments(dict(key="Ab_01234-56",format="mp4",quality=limit,
                                     start=0,end=-1,policy=policy,codec=codec),Path("."))
            params=yt_dlp.parse_options(args).ydl_opts
            formats=[dict(format_id=name,width=h*16//9,height=h,vcodec=c,acodec="none",ext="mp4",
                          url="https://example.invalid/"+name) for name,h,c in
                     [("avc",1080,"avc1.640028"),("av1",1080,"av01.0.08M.08"),("vp9",2160,"vp9")]]
            if limit==4320:
                formats.append(dict(format_id="hdr",vcodec="av01.0.08M.08",acodec="none",height=4320,width=7680,
                                    dynamic_range="HDR10",ext="mp4",url="https://example.invalid/hdr"))
            formats.append(dict(format_id="audio",vcodec="none",acodec="mp4a.40.2",ext="m4a",
                                url="https://example.invalid/a"))
            with yt_dlp.YoutubeDL(dict(params,quiet=True)) as engine:
                result=engine.process_ie_result(dict(id="sample",title="sample",formats=formats,
                    extractor="test",extractor_key="Test",webpage_url="https://example.invalid/"),download=False)
                return result["requested_formats"][0]["format_id"]
        job = dict(key="Ab_01234-56",format="mp4",quality=360,start=0,end=-1)
        for mute,audio in [(True,"mp4a.40.2"),(False,"none")]:
            args=host.arguments(dict(job,mute=mute),Path("."))
            params=yt_dlp.parse_options(args).ydl_opts
            with yt_dlp.YoutubeDL(dict(params,quiet=True)) as engine:
                single=dict(format_id="18",width=640,height=360,vcodec="avc1",acodec=audio,
                            ext="mp4",url="https://example.invalid/single")
                result=engine.process_ie_result(dict(id="s",title="s",formats=[single],
                    extractor="test",extractor_key="Test",webpage_url=single["url"]),download=False)
                self.assertEqual(result["format_id"],"18")
        self.assertEqual(choose("auto",4320,"hdr"),"hdr")
        self.assertEqual(choose("auto",1080,"av1"),"av1")
        self.assertEqual(choose("auto",1080),"avc")
        self.assertEqual(choose("quality",1080),"av1")
        for mode in host.media.POLICIES:
            self.assertEqual(choose(mode,2160),"vp9")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
    @patch.object(host,"report")
    def test_repair(self,report):
        tools = {name: shutil.which(name) or name for name in ("ffmpeg","ffprobe","yt-dlp","deno")}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve()
            source = path/"sample.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x120:r=24","-f","lavfi",
                "-i","anullsrc","-t","5","-c:v","mpeg4","-g","120","-c:a","aac",str(source)],check=True)
            data = source.read_bytes()
            def digest(file,stream):
                return subprocess.check_output(["ffmpeg","-v","error","-i",str(file),"-map","0:"+stream,
                                                "-c","copy","-f","hash","-"])
            for mode in ["quality","compatible"]:
                work=path/mode
                work.mkdir()
                (work/"selection").write_text(str(source),encoding="utf-8")
                result=host.execute(dict(format="repair",policy=mode),tools,path,[],work)
                self.assertEqual(data,source.read_bytes())
                self.assertTrue(host.media.layout(result))
                self.assertEqual(digest(source,"a"),digest(result,"a"))
                if mode=="quality":
                    self.assertEqual(digest(source,"v"),digest(result,"v"))
                else:
                    frames=subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-skip_frame","nokey",
                        "-show_entries","frame=pts_time:stream=codec_name","-of","csv=p=0",str(result)],text=True)
                    self.assertIn("h264",frames)
                    times=[float(line.split(",")[0]) for line in frames.splitlines() if line[:1].isdigit()]+[5]
                    self.assertGreaterEqual(len(times),4)
                    self.assertLessEqual(max(b-a for a,b in zip(times,times[1:])),2)

    def test_timing(self):
        clock=host.media.Timeline()
        for line in ("#tb 0: 1/1000","#tb 1: 1/1000","0,0,0,100,20,0","1,0,0,100,12,0"):
            clock.feed(line)
        clock.verify(.1,1)
        clock.feed("1,100,100,450,12,0")
        with self.assertRaisesRegex(host.media.TimingError,"äänen"):
            clock.verify(.1,1)

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg")
    def test_splice(self):
        def command(args,feed=None,trace=False):
            p=subprocess.run(args,capture_output=True,text=True,check=True)
            if feed:
                for line in p.stdout.splitlines():
                    feed(line)
            return p.stdout+p.stderr
        ff=["ffmpeg","-v","error","-y"]
        def frames(file):
            data=command(ff+["-i",str(file),"-an","-f","framemd5","-"])
            return [x.split(",")[-1] for x in data.splitlines() if x.startswith("0,")]
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            source=path/"sample.mp4"
            out=path/"out.mp4"
            command(ff+["-f","lavfi","-i","testsrc2=s=160x120:r=24","-f","lavfi","-i","anullsrc",
                        "-t","6","-c:v","libx264","-g","48","-c:a","aac",str(source)])
            copied=host.media.cut(ff,source,out,500,5500,command,lambda *_:None)
            self.assertEqual(copied,48)
            encoded=frames(out)
            self.assertEqual(len(encoded),120)
            self.assertEqual(encoded[36:84],frames(source)[48:96])
            def part(i):
                folder=path/str(i)
                folder.mkdir()
                return folder/"part.mp4"
            files=[part(0),part(1)]
            out.rename(files[0])
            self.assertEqual(host.media.cut(ff,source,files[1],100,800,command,lambda *_:None),0)
            host.join_video(ff,files,out,command,{})
            self.assertAlmostEqual(host.media.probe(ff,out,command)[0],5.7,delta=.1)
            host.media.audit(ff,out,command,5.7,1)
            sub=path/"a.srt"
            sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nTube\n")
            mkv=path/"test.mkv"
            command(ff+["-i",str(source),"-i",str(sub),"-c","copy",str(mkv)])
            host.media.finish(mkv,out,"quality",ff,command,lambda *_:None,repair=True)
            self.assertIn("mov_text",command(ff+["-v","info","-i",str(out),"-t","0","-f","null","-"]))
            long_audio=path/"long.mp4"
            command(ff+["-t","3","-i",str(source),"-i",str(source),"-map","0:v","-map","1:a","-c","copy",str(long_audio)])
            host.media.finish(long_audio,out,"auto",ff,command,lambda *_:None,mute=True)
            self.assertEqual(host.media.probe(ff,out,command)[2],[])

    def test_log_order(self):
        for tail in ["Output #0, null\nStream #0:1 Audio: aac\nStream mapping:",
                     "Stream mapping:\nOutput #0, null\nStream #0:1 Audio: aac"]:
            log = "Stream #0:0 Video: h264\nStream #0:1 Audio: aac\n"+tail
            self.assertEqual(host.media.probe([],Path("clip"),lambda *a,**kw:log)[2],["aac"])
        for text in ["Cannot map both video and audio streams","Error at bottom of frame","Catalog index damaged"]:
            self.assertNotIn("kirjautum",host.diagnosis(text))
        with self.assertRaises(host.media.TimingError):
            host.media.Timeline().feed("0,NOPTS,0,1,1")
        clock=host.media.Timeline()
        for line in ["#tb 0: 1/1000","0,1000,1000,0,1","0,1100,2500,100,1","0,1200,1100,100,1"]:
            clock.feed(line)
        clock.verify(1.6,0)
        clock=host.media.Timeline()
        for line in ["#tb 0: 1/1000","0,0,0,40,1","0,40,120,40,1","0,80,40,40,1"]:
            clock.feed(line)
        clock.flush()
        self.assertAlmostEqual(clock.constant_until,.08)
        import http.client
        with patch.object(host,"image",side_effect=http.client.IncompleteRead(b"")):
            data=host.summary(dict(title="ok",thumbnail="https://i.ytimg.com/test.jpg"))
            self.assertEqual(data["title"],"ok")
            self.assertNotIn("cover",data)

    def test_choose(self):
        import sys,types
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            tk=types.SimpleNamespace(Tk=Mock(),filedialog=Mock())
            tk.filedialog.askdirectory.return_value=temp
            with patch.dict(sys.modules,tkinter=tk),patch.object(Path,"home",return_value=path), \
                 patch.object(host,"read",return_value={"choose":True}),patch.object(host,"report") as report, \
                 patch.object(host.os,"fdopen",return_value=None),patch.object(host.os,"dup",return_value=0):
                host.main()
                report.assert_called_with("done",temp)
                self.assertEqual((path/".fi.tube.app/folder").read_text(),temp)
                tk.filedialog.askdirectory.side_effect=OSError("test")
                host.main()
                report.assert_called_with("error","test")

    def test_lookup(self):
        item = dict(title="Esimerkki",uploader="Tekijä",duration=75.53,
                    formats=[dict(height=2160,vcodec="none",url="audio"),dict(height=720,vcodec="avc1",url="video")],
                    thumbnail="https://i0.hdslb.com/bfs/archive/sample.jpg")
        with patch.object(host,"image",return_value="image") as cover:
            data = host.summary(dict(entries=[item]))
            cover.assert_called_once_with(item["thumbnail"])
        self.assertEqual((data["author"],data["height"],data["duration"],data["cover"]),("Tekijä",720,75530,"image"))
        self.assertTrue(data["available"])
        with patch.object(host,"image",side_effect=TimeoutError()):
            data = host.summary(dict(item,formats=[]))
        self.assertNotIn("cover",data)
        self.assertFalse(data["available"])
        self.assertFalse(host.safe_image("https://i0.hdslb.com.evil.example/a.jpg"))
        self.assertFalse(host.safe_image("https://i0.hdslb.com@localhost/test.jpg"))
        self.assertFalse(host.safe_image("http://i0.hdslb.com/test.jpg"))
        self.assertIn("Videoraitaa",host.diagnosis("ERROR: Postprocessing: Error opening input files: Invalid data found when processing input"))

    def test_locale(self):
        spec=dict(key="net_demo_1",format="mp4",quality=720,start=0,end=-1,
                  link="https://www.bilibili.com/zh-Hans/video/BV1vL411G7N7/?p=2&t=12")
        for fmt in ["preview","mp4","mkv","mp3"]:
            args=host.arguments(dict(spec,format=fmt),Path("."))
            self.assertEqual(args[-1],"https://www.bilibili.com/video/BV1vL411G7N7?p=2&t=12")
            self.assertIn("--check-formats",args)

    def test_public_page(self):
        link="https://media.example.org/?watch=1&token=a%2Bb%3D"
        job=dict(key="net_test_1",link=link)
        opts = host.arguments(dict(job,format="mp4",quality=720,start=0,end=-1,meta=True),Path("."))
        self.assertNotIn("--embed-metadata",opts)
        self.assertIn("!is_live",opts)
        self.assertNotIn("secret",host.diagnosis("failed TOKEN=secret"))
        def resolve(ip):
            return (0,0,0,"",(ip,443))
        with patch("socket.getaddrinfo",return_value=[resolve("8.8.8.8")]) as lookup:
            self.assertEqual(host.address(job,True),link)
            lookup.assert_called_once()
        for ip in ("127.0.0.1","169.254.169.254","::1","10.0.0.1","::ffff:127.0.0.1","224.0.0.1"):
            with patch("socket.getaddrinfo",return_value=[resolve("8.8.8.8"),resolve(ip)]):
                with self.assertRaises(ValueError):
                    host.address(job,True)
                with self.assertRaises(ValueError):
                    host.image(link)
        self.assertNotIn("token",host.diagnosis("failed "+link))

    def test_access(self):
        v=dict(url="video",height=720,vcodec="avc1.42",fps=24,acodec="mp4a.40")
        for reason in [dict(has_drm=True),dict(is_live=True),dict(availability="needs_auth"),
                       dict(formats=[dict(v,has_drm=True)])]:
            info=host.summary(dict({"formats":[v]},**reason))
            self.assertFalse(info["available"])
            self.assertTrue(info["blocked"])
        info=host.summary(dict(formats=[dict(v,has_drm=True,height=2160),v,v]))
        self.assertEqual(info["variants"][:2],[["720p","H.264 · 24 fps"],["Ääni","AAC"]])
        self.assertTrue(host.summary(dict(formats=[dict(v,vcodec="none")]))["audioOnly"])
        self.assertFalse(host.summary(dict(entries=[]))["available"])

    def test_ffmpeg_diagnostics(self):
        for delta in (403,429,1403):
            problem = f"Kuvan ja äänen aikarajat eroavat {delta} ms."
            self.assertEqual(host.diagnosis(problem),problem)
        self.assertIn("esti pyynnön",host.diagnosis("Server returned 403"))
        self.assertIn("rajoittaa",host.diagnosis("HTTP Error 429"))
        message="ERROR: ffmpeg exited with code 8"
        error=host.download_error(["Unknown encoder 'missing'",message])
        self.assertTrue(error.retry)
        self.assertIn("Koodekki",str(error))
        self.assertIn("8",str(error))
        self.assertTrue(host.download_error([message]).retry)
        for line in ["HTTP error 403 Forbidden","DRM protected","No space left on device","Permission denied"]:
            error=host.download_error([line,message])
            self.assertFalse(error.retry)
            self.assertNotIn("code 8",str(error))


    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg")
    @patch.object(host,"MOBILE",True)
    @patch.object(host,"report")
    def test_mobile_complete(self,report):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,TUBE_BIN=temp):
            root = Path(temp).resolve()
            tools = {"ffmpeg":shutil.which("ffmpeg"),"yt-dlp":"unused","quickjs":"unused"}
            job = dict(key="Ab_01234-56",format="mp4",quality=1080,start=0,end=-1,expectAudio=True)
            sample = root/"sample.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x120:r=24","-f","lavfi","-i",
                "anullsrc","-t","3","-c:v","libx264","-g","24","-c:a","aac","-movflags","+faststart",str(sample)],check=True)
            full = sample.read_bytes()
            subprocess.run(["ffmpeg","-v","error","-i",str(sample),"-an","-c:v","copy",str(root/"silent.mp4")],check=True)
            silent = (root/"silent.mp4").read_bytes()
            def resume(name,files,expect=True):
                work = root/name
                sub = work/"0"
                sub.mkdir(parents=True)
                for stem,data in files.items():
                    (sub/(stem+".mp4")).write_bytes(data)
                (sub/"ready").touch()
                return host.execute(dict(job,expectAudio=expect),tools,None,[],work)
            for name,files in [
                ("empty",{"main":b""}),("cut",{"main":full[:len(full)//3]}),
                ("partial",{"track.f137":silent}),("ambiguous",{"main":full,"other":silent}),
                ("missing",{"main":silent})]:
                with self.subTest(name=name),self.assertRaises(RuntimeError):
                    resume(name,files)
            self.assertEqual(resume("merged",{"main":full,"track.f137":silent*2}).name,"main.mp4")
            self.assertTrue(resume("silent",{"main":silent},False).is_file())
            job.update(start=1000,end=4000,exact=True)
            self.assertTrue(resume("cached",{"Ab_01234-56 [1000-4000]":full}).is_file())

    @unittest.skipUnless(os.name=="posix" and shutil.which("ffmpeg"),"FFmpeg")
    @patch.object(host,"MOBILE",True)
    @patch.object(host,"report")
    def test_mobile_sync(self,report):
        for g in (24,120,250):
            with self.subTest(gop=g):
                self.sync_case(g)

    def sync_case(self,g):
        import array
        import sys
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp).resolve()
            (path/"libpython.so").symlink_to(sys.executable)
            markers=(12,17.5,23)
            gate="+".join(f"between(t,{at},{at+.11})" for at in markers)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                f"color=black:s=320x240:r=24,drawbox=color=white:t=fill:enable='{gate}'",
                "-f","lavfi","-i",f"anoisesrc=seed=17:r=48000,volume=0:enable='not({gate})'",
                "-t","31","-c:v","libx264","-g",str(g),"-sc_threshold","0","-c:a","aac",str(path/"sample.mp4")],check=True)
            script=path/"transport.py"
            script.write_text("""
import subprocess,sys
from pathlib import Path
args=sys.argv
folder=Path(args[args.index('-o')+1]).parent
a,b=args[args.index('--download-sections')+1][1:].split('-')
window='--force-keyframes-at-cuts' not in args
flags=args[args.index('--downloader-args')+1].split(':',1)[1].split()
opts=['-c','copy'] if window else ['-af','asetpts=PTS+0.45/TB']
if window and (Path(__file__).parent/'noaudio').exists():
    opts.append('-an')
subprocess.run(['ffmpeg','-v','error','-ss',a,'-t',str(float(b)-float(a)),'-i',
    str(Path(__file__).parent/'sample.mp4'),*opts,*flags,str(folder/('range.mp4' if window else 'test.mp4'))],check=True)
""",encoding="utf-8")
            tools={"ffmpeg":shutil.which("ffmpeg"),"yt-dlp":str(script),"quickjs":str(path/"qjs")}
            job=dict(key="Ab_01234-56",format="mp4",quality=1080,start=10000,end=24000,exact=True,expectAudio=True)
            with patch.dict(os.environ,TUBE_BIN=str(path)):
                clip=host.execute(job,tools,None,[],path/"work")
                self.assertTrue(job.get("resynced"))
                (path/"noaudio").touch()
                with self.assertRaisesRegex(RuntimeError,"Ääniraita"):
                    host.execute(dict(job),tools,None,[],path/"missing")
            def decode(*params):
                return subprocess.check_output(["ffmpeg","-v","error","-xerror","-i",str(clip),*params,"-"])
            pixels=decode("-an","-vf","scale=1:1,format=gray","-f","rawvideo")
            samples=array.array("h",decode("-vn","-ac","1","-ar","8000","-f","s16le"))
            self.assertEqual(len(pixels),14*24)
            self.assertLess(abs(len(samples)-14*8000),400)
            def starts(bits,rate):
                return [i/rate for i,v in enumerate(bits) if v and not any(bits[max(0,i-3):i])]
            video=starts([v>180 for v in pixels],24)
            sound=starts([max(map(abs,samples[i:i+80]))>1000 for i in range(0,len(samples),80)],100)
            print("Sync markers",video,sound)
            self.assertEqual((len(video),len(sound)),(3,3))
            for expected,v,a in zip(markers,video,sound):
                self.assertAlmostEqual(v,expected-10,delta=.05)
                self.assertAlmostEqual(a,v,delta=.05)
