import json
from pathlib import Path
import unittest
from xml.etree import ElementTree

class Bundle(unittest.TestCase):
    def test_profiles(self):
        data = json.loads(Path("ui/profiles.json").read_text())
        for key in ["mp4","avc","mkv","mp3","m4a","opus"]:
            self.assertEqual(data[key][0], "-f")
            self.assertEqual("@" in data[key][1], key in ["mp4","avc","mkv"])
        self.assertIn("--no-playlist", data["base"])

    def test_assets(self):
        for path in Path("app/src").rglob("*.xml"):
            ElementTree.parse(path)
        for file in ("index.html","core.js","panel.js","style.css"):
            self.assertTrue((Path("ui") / file).stat().st_size)
