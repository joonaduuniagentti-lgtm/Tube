'use strict'
let port, running
let jobs = []
let pending = chrome.storage.local.get('jobs').then(({jobs: saved}) => {
  jobs = saved || []
  for (const j of jobs) {
    if (j.state === 'running' || j.state === 'queue') Object.assign(j,{state:'error', detail:'Keskeytyi. Yritä uudelleen.'})
  }
  return save()
})
function serial(fn) {
  const task = pending.then(fn)
  pending = task.catch(()=>{})
  return task
}
const live = j => ['running','queue'].includes(j.state)
async function save() {
  let n = 0
  jobs = jobs.filter(j=>live(j) || ++n<=30)
  const count = jobs.filter(live).length
  await chrome.action.setBadgeText({text:count ? String(count) : ''})
  await chrome.storage.local.set({jobs})
}
function pump() {
  if (running) return
  const job = jobs.slice().reverse().find(j=>j.state==='queue')
  if (!job) return
  running = job
  Object.assign(job,{state:'running',detail:'Valmistellaan…'})
  const channel = port = chrome.runtime.connectNative('fi.tube.app')
  const finish = (state,detail) => {
    Object.assign(job,{state,detail})
    running = port = null
    channel.disconnect()
    pump()
  }
  channel.onMessage.addListener(msg=>serial(async()=>{
    if (running !== job) return
    if (msg.state === 'running') Object.assign(job,{detail:msg.detail,percent:msg.percent})
    else finish(msg.state,msg.detail)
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
  serial(async()=>{
    if (action === 'submit') {
      if (!Array.isArray(value) || !value.length || value.length>16) throw Error('Tarkista välit.')
      for (const spec of value) jobs.unshift({...spec,id:crypto.randomUUID(),state:'queue',detail:'Jonossa'})
    } else if (action === 'cancel') {
      const job = jobs.find(j=>j.id===value)
      if (job && live(job)) {
        if (job === running) {
          port.postMessage({cancel:true})
          job.detail = 'Perutaan…'
        } else Object.assign(job,{state:'cancel',detail:'Peruttu'})
      }
    } else if (action === 'clear') jobs = jobs.filter(live)
    pump()
    await save()
  }).then(()=>respond({}),e=>respond({error:e.message}))
  return true
})
