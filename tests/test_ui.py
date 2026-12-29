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
  repair(value) { this.fixed=value },
  submit(raw) {
    const [a,b] = JSON.parse(raw)
    if (a.start===62500 && a.end===70000 && b.start===88000 && b.end===-1 && a.exact && a.policy==='quality' && this.fixed)
      document.title = 'PASS'
  }
}
window.addEventListener('load',()=>{
  window.receive('https://vimeo.com/33951933')
  if (spec({}).site!=='Vimeo' || spec({}).link!=='https://vimeo.com/33951933') return
  window.receive('https://youtu.be/Ab_01234-56?t=1m2s',false)
  const rows = document.getElementById('rows')
  if (rows.querySelector('input').value !== '1:02') return
  document.getElementById('add').click()
  const fields = rows.querySelectorAll('input')
  fields[0].value = '1:02,5'
  fields[1].value = '70'
  fields[2].value = '88'
  const el=id=>document.getElementById(id)
  loadMedia({id:'abc',title:'Test',duration:120000,key:'Ab_01234-56',rates:[[720,3000,'mp4']]})
  if (el('studio').hidden || !el('estimate').textContent) return
  el('merge').click()
  if (!joined()) return
  el('merge').click()
  if (el('policy').value!=='auto') return
  if (el('smartLine').hidden || el('hardware').checked!==true) return
  el('smart').click()
  if (!spec({}).smart) return
  el('codec').value='hdr'
  el('codec').onchange()
  if (spec({}).smart) return
  el('codec').value='source'
  el('codec').onchange()
  el('repair').click()
  if (!el('fix').open) return
  el('pick').click()
  el('policy').value='quality'
  el('save').click()
  el('name').value='Test'
  el('confirm').click()
  if (el('profiles').value!=='Test') return
  el('format').value='jpg'
  el('format').onchange()
  el('seek').value=90000
  el('markIn').click()
  if (el('frame').value!=='1:30') return
  if (!el('policyLine').hidden) return
  el('policy').value='auto'
  el('profiles').onchange()
  if (el('format').value!=='mp4') return
  el('clip').click()
  el('go').click()
})
""")
            result = subprocess.run(["google-chrome","--headless","--disable-gpu",
                "--user-data-dir="+work+"/profile","--virtual-time-budget=1500",
                "--dump-dom",index.as_uri()],capture_output=True,timeout=35)
            self.assertTrue(b"<title>PASS</title>" in result.stdout, result.stderr[-900:])

    def test_card(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"ui"
            shutil.copytree("ui",folder)
            index=folder/"index.html"
            index.write_text(index.read_text().replace('<script src="core.js"', '<script src="test.js"></script><script src="core.js"'))
            (folder/"test.js").write_text("""
let count=0
window.Tube={
  list:()=> '[]',
  submit(raw) {
    const [j]=JSON.parse(raw)
    if (!j.lookup || j.play || j.format!=='preview' || j.link!=='https://www.bilibili.com/video/BV1vL411G7N7') return
    loadMedia({key:j.key,id:'late',title:'Vanhentunut'})
    if (!document.getElementById('summary').hidden) return
    count++
    if (count===1) {
      display([{...j,state:'error',detail:'Yhteys katkesi'}])
      if (document.getElementById('retryInfo').hidden) return
      document.getElementById('retryInfo').click()
      return
    }
    loadMedia({...j,id:'new',variants:[['1080p','H.264 · 60 fps'],['Ääni','AAC']],title:'Testi',author:'Tekijä',available:true,duration:75000,height:1080,
      cover:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='})
    loadMedia({...j,lookup:'stale',id:'old',title:'Old'})
    const el=id=>document.getElementById(id)
    if (el('summary').hidden || el('cover').hidden || el('title').textContent!=='Testi') return
    if (el('length').textContent!=='1:15' || !el('byline').textContent.includes('1080p')) return
    if (!el('jobs').hidden || el('status').className!=='good') return
    if (el('tracks').hidden || !el('variants').textContent.includes('H.264 · 60 fps')) return
    el('reset').click()
    if (!el('tracks').hidden || el('variants').children.length) return
    if (!el('info').hidden || count!==2) return
    window.receive(j.link)
    if (el('summary').hidden || el('title').textContent!=='Testi' || count!==2) return
    window.receive('https://media.example.org/watch?token=sample',false)
    if (!el('meta').disabled || spec({}).meta) return
    const key=spec({}).key
    loadMedia({key,windowOnly:true,id:'short',title:'Clip',duration:6000,available:true})
    if (!el('length').hidden || el('estimate').textContent) return
    window.receive('https://media.example.org/watch',false)
    if (el('meta').disabled) return
    const token='latest'
    lookup=token
    loadMedia({key:spec({}).key,lookup:token,id:'blocked',blocked:'Suojattu',duration:6000})
    if (!el('inspect').hidden || el('status').textContent!=='Suojattu') return
    el('go').click()
    setTimeout(()=>{ if (el('error').textContent==='Suojattu') document.title='PASS' },10)
  }
}
window.addEventListener('load',()=>{
  window.receive('https://vimeo.com/33951933')
  const source=document.getElementById('source')
  source.value='https://www.bilibili.com/zh-Hans/video/BV1vL411G7N7/'
  source.oninput()
})
""")
            result=subprocess.run(["google-chrome","--headless","--disable-gpu",
                "--user-data-dir="+work+"/profile","--window-size=390,850","--virtual-time-budget=2000",
                "--dump-dom",index.as_uri()],capture_output=True,timeout=35)
            self.assertIn(b"<title>PASS</title>",result.stdout,result.stderr[-700:])

    def test_guides(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"ui"
            shutil.copytree("ui",folder)
            index=folder/"index.html"
            index.write_text(index.read_text().replace('<script src="core.js"', '<script src="test.js"></script><script src="core.js"'))
            (folder/"test.js").write_text("""
window.Tube={list:()=> '[]',submit(raw){this.last=JSON.parse(raw)[0]}}
window.addEventListener('load',()=>{
  const el=id=>document.getElementById(id)
  window.receive('https://youtu.be/Ab_01234-56?t=0&end=120',false)
  loadMedia({id:'m',key:'Ab_01234-56',height:480,duration:1706000,title:'Testi',available:true})
  const before=JSON.stringify(spec(ranges()[0]))
  const buttons=[...document.querySelectorAll('button.explain')]
  document.title='guides '+buttons.length
  if (buttons.length!==28 || el('qualityNote').hidden || !el('qualityNote').textContent.includes('480p')) return
  for (const b of buttons) {
    document.title=b.dataset.topic
    const parent=b.closest('dialog')
    if (parent) parent.showModal()
    b.click()
    if (!el('guide').open || el('guideText').textContent.length<48 || !el('wholeConfirm').hidden) return
    el('guideClose').click()
    if (parent) parent.close()
    if (el('guide').open || JSON.stringify(spec(ranges()[0]))!==before) return
  }
  document.title='retry'
  display([{...JSON.parse(before),state:'error',detail:'Palvelu esti pyynnön (403).',id:'example'}])
  const retry=document.querySelector('.localRetry')
  retry.click()
  if (!el('guide').open || el('wholeConfirm').hidden || Tube.last) return
  el('guideClose').click()
  if (Tube.last) return
  retry.click()
  el('wholeConfirm').click()
  if (!Tube.last?.localCut || Tube.last.id || Tube.last.end!==120000 || Tube.last.start!==0) return
  document.title='cooldown'
  display([{...JSON.parse(before),state:'error',detail:'Palvelu rajoittaa pyyntöjä. [429:'+(Math.floor(Date.now()/1000)+900)+']',id:'limit'}])
  if (!document.querySelector('#list button').disabled || !el('list').textContent.includes('klo') || el('list').textContent.includes('[429:')) return
  window.receive('https://youtu.be/Ab_01234-56')
  if (!el('retryInfo').disabled || !el('status').textContent.includes('429')) return
  document.title='width'
  if (document.documentElement.scrollWidth>window.innerWidth) return
  document.title='PASS'
})
""")
            result=subprocess.run(["google-chrome","--headless","--disable-gpu",
                "--user-data-dir="+work+"/profile","--window-size=360,840","--virtual-time-budget=1200",
                "--dump-dom",index.as_uri()],capture_output=True,timeout=35)
            self.assertIn(b"<title>PASS</title>",result.stdout,result.stdout[:460])
