import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"), "CI")
class Interface(unittest.TestCase):
    def test_mobile(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "ui"
            shutil.copytree("ui", folder)
            index = folder / "index.html"
            s = index.read_text().replace('<script src="core.js"', '<script src="test.js"></script><script src="core.js"')
            index.write_text(s)
            (folder / "test.js").write_text("""
window.Tube = {
  list: () => '[]',
  submit(raw) {
    const [a,b] = JSON.parse(raw)
    if (a.start===62500 && a.end===70000 && b.start===88000 && b.end===-1 && a.exact)
      document.title = 'PASS'
  }
}
window.addEventListener('load',()=>{
  window.receive('https://youtu.be/Ab_01234-56?t=1m2s')
  const rows = document.getElementById('rows')
  if (rows.querySelector('input').value !== '1:02') return
  document.getElementById('add').click()
  const fields = rows.querySelectorAll('input')
  fields[0].value = '1:02,5'
  fields[1].value = '70'
  fields[2].value = '88'
  document.getElementById('go').click()
})
""")
            result = subprocess.run(["google-chrome","--headless","--disable-gpu",
                "--user-data-dir="+work+"/profile","--virtual-time-budget=1500",
                "--dump-dom",index.as_uri()],capture_output=True,timeout=35)
            self.assertTrue(b"<title>PASS</title>" in result.stdout, result.stderr[-900:])
