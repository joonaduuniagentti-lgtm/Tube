import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from desktop.host import arguments, publish, read


class Host(unittest.TestCase):
    def setUp(self):
        self.data = dict(key="Ab_01234-56", format="mp4", quality=720, start=1550, end=3500, exact=True)

    def test_bounds(self):
        args = arguments(self.data, Path("."))
        self.assertIn("*1.55-3.5", args)
        self.assertIn("--force-keyframes-at-cuts", args)
        self.assertIn("height<=720", args[args.index("-f")+1])
        self.assertIn("*1.55-inf", arguments(dict(self.data, end=-1), Path(".")))
        for change in (dict(start=-1), dict(end=2), dict(quality=0), dict(key="../file"), dict(format="--help")):
            with self.assertRaises(ValueError):
                arguments(dict(self.data, **change), Path("."))

    def test_clip_codec(self):
        for codec,encoder in [("av1","libaom-av1"),("hevc","libx265")]:
            for hardware in (False,True):
                args=arguments(dict(self.data,codec=codec,hardware=hardware),Path("."))
                flags=args[args.index("--downloader-args")+1]
                self.assertIn("-crf 0 " if hardware else encoder,flags)

    def test_profiles(self):
        for fmt in ("mp4", "mkv", "mp3", "m4a", "opus"):
            options = arguments(dict(self.data, start=0, end=-1, format=fmt, subs=True),Path("."))
            self.assertNotIn("--download-sections", options)
            self.assertEqual("--embed-subs" in options, fmt in ("mp4","mkv"))

    def test_collision(self):
        with tempfile.TemporaryDirectory() as path:
            out = Path(path)
            file = out / "a.mp4"
            file.write_bytes(b"ok")
            self.assertEqual(publish(file,out).name,"a (1).mp4")
            self.assertEqual(file.read_bytes(),b"ok")

    def test_channel(self):
        data = json.dumps(self.data).encode()
        self.assertEqual(read(io.BytesIO(struct.pack("=I",len(data))+data)),self.data)
        with self.assertRaises(ValueError):
            read(io.BytesIO(struct.pack("=I",20000)))

    def test_device(self):
        from desktop.media import adapt
        video="Video: av1 (Main), yuv420p, 1920x1080, 60 fps"
        self.assertTrue(adapt(video,dict(h26460=1080,av160=720)))
        self.assertFalse(adapt(video,dict(h26460=720)))
        self.assertFalse(adapt(video,dict(h26460=1080,av160=1080)))
        self.assertFalse(adapt(video.replace("420p","420p10le"),dict(h26460=1080)))

    def test_sites(self):
        from online import samples,spec
        for site,url in samples.items():
            args=arguments(spec(site),Path("."))
            if url:
                self.assertEqual(args[-1],"https://"+(url.rstrip("/") if site=="Bilibili" else url))
                self.assertIn("--playlist-items",args)
        for link in ("file:///a.mp4","https://127.0.0.1/a.mp4","https://example.internal/page","https://user@vimeo.com/1"):
            with self.assertRaises(ValueError):
                arguments(dict(spec("File"),link=link),Path("."))

    @unittest.skipUnless(__import__("os").environ.get("GITHUB_ACTIONS"),"CI")
    def test_extractors(self):
        from online import samples,spec
        from yt_dlp.extractor import gen_extractor_classes
        from yt_dlp import parse_options
        classes=list(gen_extractor_classes())
        self.assertTrue(any(c.IE_NAME!="generic" and c.suitable("https://areena.yle.fi/1-1234567") for c in classes))
        for name in samples:
            job=spec(name)
            if name=="Bilibili":
                job["link"]=job["link"].replace("/video/","/zh-Hans/video/")
            args=arguments(job,Path("."))
            parse_options(args)
            if name=="Bilibili":
                from yt_dlp.extractor.bilibili import BiliBiliIE
                self.assertTrue(BiliBiliIE.suitable(args[-1]))
            if name!="File":
                self.assertTrue(any(c.IE_NAME!="generic" and c.suitable(args[-1]) for c in classes),name)
