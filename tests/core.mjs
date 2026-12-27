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
