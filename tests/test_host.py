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
