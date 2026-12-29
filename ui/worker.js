'use strict'
if (typeof OffscreenCanvas!=='undefined' && chrome.action.setIcon) {
  const ctx=new OffscreenCanvas(48,48).getContext('2d')
  if (ctx?.roundRect) {
    ctx.fillStyle='#78f2c7'
    ctx.beginPath()
    ctx.roundRect(0,0,48,48,13)
    ctx.fill()
    ctx.fillStyle='#10231e'
    ctx.fillRect(10,11,28,7)
    ctx.fillRect(20,18,8,20)
    chrome.action.setIcon({imageData:ctx.getImageData(0,0,48,48)}).catch(()=>{})
  }
}
let port, running
let jobs = []
let pending = chrome.storage.local.get('jobs').then(({jobs: saved}) => {
  jobs = (saved || []).filter(j=>!j.lookup)
  for (const j of jobs) {
    if (['running','queue','pausing'].includes(j.state)) Object.assign(j,{state:'paused', detail:'Keskeytyi. Voit jatkaa.'})
  }
  return save()
})
function serial(fn) {
  const task = pending.then(fn)
  pending = task.catch(()=>{})
  return task
}
const live = j => ['running','queue','paused','pausing'].includes(j.state)
async function save() {
  let n = 0
  jobs = jobs.filter(j=>j.lookup || live(j) || ++n<=30)
  const count = jobs.filter(j=>!j.lookup && live(j)&&j.state!=='paused').length
  await chrome.action.setBadgeText({text:count ? String(count) : ''})
  await chrome.storage.local.set({jobs:jobs.map(j=>{
    if (!j.lookup) return j
    const {link,...status}=j
    if (link && status.site==='Video') status.site=new URL(link).hostname
    return status
  })})
}
function pump() {
  if (running) return
  const job = jobs.slice().reverse().find(j=>j.state==='queue')
  if (!job) return
  running = job
  Object.assign(job,{state:'running',detail:'Valmistellaan…'})
  const channel = port = chrome.runtime.connectNative('fi.tube.app')
  const finish = (state,detail) => {
    if (state==='done') delete job.link
    if (job.lookup && state!=='error') jobs=jobs.filter(j=>j!==job)
    Object.assign(job,{state,detail})
    running = port = null
    channel.disconnect()
    pump()
  }
  channel.onMessage.addListener(msg=>serial(async()=>{
    if (running !== job) return
    if (msg.preview) await chrome.storage.session.set({preview:{...msg.preview,key:job.key,id:job.id}})
    if (msg.state === 'running') Object.assign(job,{detail:msg.detail,percent:msg.percent})
    else finish(msg.state,msg.checked ? 'Valmis · '+msg.detail : msg.detail)
    await save()
  }))
  channel.onDisconnect.addListener(()=>{
    const error = chrome.runtime.lastError?.message
    serial(async()=>{
      if (running !== job) return
      finish('error','Tarkista apuohjelman asennus. '+(error || 'Yhteys katkesi.'))
      await save()
    })
  })
  channel.postMessage(job)
}
chrome.runtime.onMessage.addListener(({action,value},sender,respond)=>{
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL('index.html')) return
  if (['choose','default','version'].includes(action)) {
    chrome.runtime.sendNativeMessage('fi.tube.app',{[action]:true}).then(async msg=>{
      if (msg.state==='error') throw Error(msg.detail)
      if (action==='default'||action==='choose' && msg.detail) await chrome.storage.local.set({destination:msg.detail})
      respond(msg)
    }).catch(e=>respond({error:e.message}))
    return true
  }
  serial(async()=>{
    if (action==='drop' || (action==='submit' && value?.[0]?.lookup)) {
      const match=j=>j?.lookup && (action==='submit' || j.lookup===value)
      if (match(running)) port.postMessage({cancel:true})
      jobs=jobs.filter(j=>!match(j))
    }
    if (action === 'submit') {
      if (!Array.isArray(value) || !value.length || value.length>16) throw Error('Tarkista välit.')
      for (const spec of value) jobs.unshift({...spec,id:crypto.randomUUID(),state:'queue',detail:'Jonossa'})
    } else if (action==='pause'||action==='resume') {
      const job=jobs.find(j=>j.id===value)
      if (action==='pause' && job?.state==='running') {
        port.postMessage({pause:true})
        Object.assign(job,{state:'pausing',detail:'Pysäytetään…'})
      } else if (action==='pause' && job?.state==='queue') Object.assign(job,{state:'paused',detail:'Tauolla'})
      else if (action==='resume' && job?.state==='paused') Object.assign(job,{state:'queue',detail:'Jonossa'})
    } else if (action === 'cancel') {
      const job = jobs.find(j=>j.id===value)
      if (job && live(job)) {
        if (job === running) {
          port.postMessage({cancel:true})
          job.detail = 'Perutaan…'
        } else {
          if (job.state==='paused') await chrome.runtime.sendNativeMessage('fi.tube.app',{discard:true,id:job.id})
          Object.assign(job,{state:'cancel',detail:'Peruttu'})
        }
      }
    } else if (action === 'clear') jobs = jobs.filter(live)
    pump()
    await save()
  }).then(()=>respond({}),e=>respond({error:e.message}))
  return true
})
