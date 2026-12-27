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
  for(const s of ['youtu.be.evil/','youtu.be@evil.com/','youtube.com/playlist?list=','evil.com/'])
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
