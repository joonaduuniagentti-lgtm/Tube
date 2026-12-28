import test from 'node:test'
import assert from 'node:assert/strict'
import '../ui/core.js'
const {ms,time,range,parse} = globalThis.Core
test('clock', () => {
  for (const n of [0,1,86,59999,60000,3600100,359999999]) assert.equal(ms(time(n)),n)
  assert.deepEqual(range('1:02:03,50','3725.3'),{start:3723500,end:3725300})
  assert.deepEqual(range('',''),{start:0,end:-1})
  for (const bad of ['-2','0:60','1:70:10','x','1.2000','100:00:00']) assert.throws(()=>ms(bad))
  assert.throws(()=>range('10','10'))
  assert.throws(()=>range('11','10'))
})
test('input', () => {
  const key='Ab_01234-56'
  assert.deepEqual(parse('x https://youtu.be/'+key+'?t=1m5s'),{key,start:65000,end:-1})
  assert.equal(parse('https://m.youtube.com/shorts/'+key+'?si=z').key,key)
  assert.equal(parse('https://www.youtube.com/watch?v='+key+'&list=a#t=20').start,20000)
  for(const s of ['youtu.be.evil/','youtu.be@evil.com/','youtube.com/playlist?list=','localhost/'])
    assert.throws(()=>parse('https://'+s+key))
})

test('queue',async()=>{
  let handler, rows = [], badge = '', channels = []
  const event=()=>({addListener(cb){this.emit=cb}})
  const url="chrome-extension://id/index.html"
  globalThis.chrome={
    action:{async setBadgeText({text}){badge=text}},
    storage:{local:{async get(){return {}},async set({jobs}){rows=structuredClone(jobs)}}},
    runtime:{
      id:'id',getURL(){return url},
      onMessage:{addListener(cb){handler=cb}},
      connectNative(){
        const port={onMessage:event(),onDisconnect:event(),postMessage(j){this.sent=j},disconnect(){this.onDisconnect.emit()}}
        channels.push(port)
        return port
      }
    }
  }
  await import('../ui/worker.js')
  const send=(action,value)=>new Promise(resolve=>handler({action,value},{url,id:'id'},resolve))
  const wait=()=>new Promise(resolve=>setTimeout(resolve,10))
  await send("submit",[{key:'A'},{key:'B'},{key:'C'}])
  assert.equal(badge,'3')
  assert.equal(channels[0].sent.key,'A')
  await send("cancel",rows[1].id)
  assert.equal(badge,'2')
  channels[0].onMessage.emit({state:"done",detail:"ok"})
  await wait()
  assert.equal(channels[1].sent.key,'C')
  assert.equal(badge,'1')
  await send("cancel",rows[0].id)
  assert(channels[1].sent.cancel)
  channels[1].onMessage.emit({state:"cancel",detail:"ok"})
  await wait()
  assert.equal(badge,'')
  assert.deepEqual(rows.map(j=>j.state),['cancel','cancel','done'])
  await send("clear")
  assert.equal(rows.length,0)
  await send("submit",[{key:"D"}])
  channels[2].onDisconnect.emit()
  await wait()
  assert.equal(rows[0].state,'error')
  await send("submit",[{key:'E'}])
  await send('pause',rows[0].id)
  assert(channels[3].sent.pause)
  channels[3].onMessage.emit({state:'paused',detail:'wait'})
  await wait()
  await send('resume',rows[0].id)
  assert.equal(channels[4].sent.key,'E')
})

test('services',()=>{
  const examples={
    Bilibili:['b23.tv/xyz','www.bilibili.com/video/BV1bK411W797?p=2','www.bilibili.tv/en/video/4242'],
    Vimeo:['vimeo.com/1234/567a','player.vimeo.com/video/1234?h=ab'],
    Dailymotion:['dai.ly/abcd','www.dailymotion.com/video/abcd'],
    Twitch:['www.twitch.tv/videos/123','clips.twitch.tv/ShortTitle'],
    Instagram:['instagram.com/reel/xyz/','www.instagram.com/p/abc/'],
    TikTok:['vm.tiktok.com/xyz/','www.tiktok.com/@example/video/123'],
    Facebook:['fb.watch/abc/','www.facebook.com/watch/?v=123'],
    X:['twitter.com/name/status/123?t=abc','x.com/name/status/123'],
    Reddit:['v.redd.it/xyz','www.reddit.com/r/example/comments/123'],
    Video:['cdn.example.org/path/test.MP4?token=abc%2Fdef','example.org/test.m3u8','example.org/test.webm']
  }
  const seen=new Set()
  for (const [site,items] of Object.entries(examples)) for (const item of items) {
    const link='https://'+item
    const data=parse('Jaa '+link+' nyt')
    assert.equal(data.site,site)
    assert.equal(data.link,link)
    assert.match(data.key,/^net_[a-z0-9]{1,7}_[a-z0-9]{1,7}$/)
    assert.ok(!seen.has(data.key))
    seen.add(data.key)
  }
  assert.equal(parse('https://www.twitch.tv/videos/123?t=1h2m3s').start,3723000)
  assert.equal(parse('https://vimeo.com/123#t=34s').start,34000)
  for(const bad of ['vimeo.com.evil.test/1','x.com@evil.example/a.mp4','localhost/a.mp4','127.0.0.1/a.mp4','[::1]/a.mp4','host.internal/path'])
    assert.throws(()=>parse('https://'+bad))
})

test('localized links',()=>{
  const base='https://www.bilibili.com/video/BV1vL411G7N7?p=2&t=31'
  const first=parse(base)
  assert.equal(first.start,31000)
  for(const locale of ['zh-Hans','zh-Hant','en','ja-JP']) {
    assert.deepEqual(parse(base.replace('/video/','/'+locale+'/video/').replace('?','/?')),first)
  }
  assert.equal(parse('https://m.bilibili.com/zh-Hans/video/av12345/').link,'https://www.bilibili.com/video/av12345')
  assert.equal(parse('https://vimeo.com/zh-Hans/video/av12345/').link,'https://vimeo.com/zh-Hans/video/av12345/')
})

test('public pages and media time fragments',()=>{
  const link='https://media.example.org/?video=abc&token=x%2By%3D!#t=65.25,69'
  const value=parse(link)
  assert.equal(value.site,'media.example.org')
  assert.equal(value.link,link)
  assert.equal(value.start,65250)
  assert.equal(value.end,69000)
  assert.equal(parse('https://areena.yle.fi/1-0000000').site,'Yle Areena')
  assert.equal(parse('https://other.example.org/watch#t=1m5s').start,65000)
  for(const s of ['https://127.1/test','https://foo.local/watch','https://example.org:8080/a',
                  'https://.bad.example.org/path','http://foo.com/test','https://host.example.org/','https://site.org/'+'x'.repeat(4096)])
    assert.throws(()=>parse(s))
})

test('shared times',()=>{
  const base='https://youtu.be/Ab_01234-56'
  for (const [t,n] of [['1M30S',90000],['1m30',90000],['12.5s',12500],['1:02.5',62500]])
    assert.equal(parse(base+'?t='+t).start,n)
  assert.equal(parse(base+']').key,'Ab_01234-56')
  for (const suffix of ['?t=abc','?t=10&end=5','#t=10,10'])
    assert.ok(parse(base+suffix).invalidTime)
})
