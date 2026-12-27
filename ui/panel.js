'use strict'
const $ = id => document.getElementById(id)
const mobile = !!window.Tube
const {range,parse,time} = Core
const fields = ['format','quality','exact','meta','subs']
const cuts = () => [...$('rows').children]
let clipping = false
let lastList = ''
let activeKey = ''

const warning = message => { $('error').textContent = message || '' }
const guard = fn => async () => {
  try { warning(); await fn() } catch (e) { warning(e.message) }
}
function settings(save) {
  try {
    for (const id of fields) {
      const field = $(id)
      const key = field.type === 'checkbox' ? 'checked' : 'value'
      if (save) localStorage.setItem(id,JSON.stringify(field[key]))
      else if (localStorage.getItem(id) !== null) field[key] = JSON.parse(localStorage.getItem(id))
    }
  } catch {}
}
function refresh() {
  const video = ['mp4','mkv'].includes($('format').value)
  $('cuts').hidden = !clipping
  $('more').hidden = clipping
  $('captions').hidden = !video
  $('limit').hidden = !video
  $('full').setAttribute('aria-pressed',String(!clipping))
  $('clip').setAttribute('aria-pressed',String(clipping))
  $('hint').textContent = !$('exact').checked ? 'Nopea tila voi aloittaa hieman ennen valittua kohtaa.'
    : $('format').value==='mp4' ? 'Käsittely vie aikaa. Tarkka MP4 käyttää H.264-kuvaa, yleensä enintään 1080p.' : 'Tarkka rajaus voi viedä aikaa.'
  $('action').textContent = !clipping ? 'Lataa' : cuts().length > 1 ? 'Lataa ' + cuts().length + ' leikettä' : 'Lataa leike'
  $('add').disabled = cuts().length >= 16
  for (const row of cuts()) row.querySelector('.remove').hidden = cuts().length === 1
}
function remember() {
  if (mobile || !activeKey) return
  const rows = cuts().map(row=>[...row.querySelectorAll('input')].map(e=>e.value))
  chrome.storage.session.set({draft:{key:activeKey,clipping,rows}})
}
function mode(enable) {
  clipping = enable
  if (enable && !cuts().length) add()
  refresh()
}
async function tabInfo() {
  const [tab] = await chrome.tabs.query({active:true,currentWindow:true})
  const data = parse(tab.url || '')
  const [{result}] = await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>{
    const v = document.querySelector('video')
    return v && Number.isFinite(v.currentTime) ? Math.round(v.currentTime*1000) : null
  }})
  return {...data, url:tab.url, now:result}
}
function add(a='',b='') {
  const row = $('row').content.firstElementChild.cloneNode(true)
  const inputs = row.querySelectorAll('input')
  inputs[0].value = a
  inputs[1].value = b
  row.oninput = (evt) => {
    if (evt) remember()
    const info = row.querySelector('small')
    try {
      const r = range(inputs[0].value,inputs[1].value)
      info.textContent = r.end === -1 ? 'Loppuun' : 'Kesto ' + time(r.end-r.start)
    } catch { info.textContent = 'Tarkista ajat' }
  }
  row.querySelectorAll('.point').forEach((button,i)=>{
    button.hidden = mobile
    button.onclick = guard(async()=>{
      const tab = await tabInfo()
      if (tab.key !== parse($('source').value).key || tab.now === null) throw Error('Avaa sama video välilehdelle.')
      inputs[i].value = time(tab.now)
      row.oninput(true)
    })
  })
  row.querySelector('.remove').onclick = () => { row.remove(); refresh(); remember() }
  $('rows').append(row)
  row.oninput()
  refresh()
}
window.receive = function(text) {
  $('source').value = text
  $('rows').replaceChildren()
  activeKey = ''
  warning()
  mode(false)
  try {
    const v = parse(text)
    activeKey = v.key
    $('source').value = 'https://youtu.be/'+v.key
    if (v.start || v.end !== -1) {
      add(time(v.start),v.end < 0 ? '' : time(v.end))
      mode(true)
    }
  } catch(e) { warning(e.message) }
}
async function send(action, value) {
  if (!mobile) {
    const result = await chrome.runtime.sendMessage({action,value})
    if (result?.error) throw Error(result.error)
    return result
  }
  if (action === 'submit') Tube.submit(JSON.stringify(value))
  if (action === 'cancel') Tube.cancel(value)
  if (action === 'clear') Tube.clear()
  if (action === 'open') Tube.open(value)
}
function spec(r) {
  return {key:parse($('source').value).key,format:$('format').value,quality:Number($('quality').value),
    meta:$('meta').checked,subs:$('subs').checked,exact:$('exact').checked,...r}
}
function display(rows) {
  const serialized = JSON.stringify(rows)
  if (lastList === serialized) return
  lastList = serialized
  $('jobs').hidden = !rows.length
  $('list').replaceChildren()
  for (const job of rows) {
    const article = document.createElement('article')
    const bar = document.createElement('div')
    const label = document.createElement('b')
    const detail = document.createElement('p')
    const btn = document.createElement('button')
    article.className = job.state
    bar.className = 'bar'
    bar.append(label,btn)
    article.append(bar,detail)
    const update = job.format === 'update'
    const bounds = job.start || job.end >= 0 ? ' · '+time(job.start)+' – '+(job.end < 0 ? 'loppu' : time(job.end)) : ''
    label.textContent = update ? 'Moottori' : job.format.toUpperCase()+' · '+job.key+bounds
    detail.textContent = job.detail
    if (job.state === 'running' || job.state === 'queue') {
      btn.textContent = 'Peru'
      btn.hidden = update
      btn.onclick = guard(()=>send('cancel',job.id))
      if (job.state === 'running') {
        const progress = document.createElement('progress')
        progress.max = 100
        if (job.percent >= 0) progress.value = job.percent
        article.append(progress)
      }
    } else if (job.state === 'done') {
      btn.textContent = mobile ? 'Avaa' : 'Valmis'
      btn.hidden = update
      if (mobile) btn.onclick = guard(()=>send('open',job.id))
      else btn.disabled = true
    } else {
      btn.textContent = 'Yritä uudelleen'
      btn.onclick = guard(()=>{
        const {key,format,quality,start,end,meta,subs,exact} = job
        return send('submit',[{key,format,quality,start,end,meta,subs,exact}])
      })
    }
    $('list').append(article)
  }
}
$('go').onclick = guard(async()=>{
  parse($('source').value)
  const jobs = clipping ? cuts().map(row=>{
    const [a,b] = row.querySelectorAll('input')
    if (!a.value.trim() && !b.value.trim()) throw Error('Anna alku tai loppu.')
    const r = range(a.value,b.value)
    if (!r.start && r.end < 0) throw Error('Anna myös loppu tai valitse koko video.')
    return spec(r)
  }) : [spec({start:0,end:-1})]
  if (new Set(jobs.map(j=>j.start+'/'+j.end)).size !== jobs.length) throw Error('Sama väli on valittu kahdesti.')
  settings(true)
  $('go').disabled = true
  try {
    await send('submit',jobs)
    setTimeout(()=>$('jobs').scrollIntoView({behavior:'smooth',block:'nearest'}),650)
  } finally { setTimeout(()=>{$('go').disabled=false},850) }
})
$('source').oninput = () => {
  warning()
  try {
    const text = $('source').value
    const v = parse(text)
    if (activeKey !== v.key || v.start || v.end !== -1) receive(text)
  } catch {}
}
$('reset').onclick = () => {
  if (!mobile) chrome.storage.session.remove('draft')
  activeKey = ''
  $('source').value = ''
  $('rows').replaceChildren()
  mode(false)
  warning()
  $('source').focus()
}
$('add').onclick = () => { add(); remember() }
$('full').onclick = () => { warning(); mode(false); remember() }
$('clip').onclick = () => { warning(); mode(true); remember() }
$('clear').onclick = guard(()=>send('clear'))
for (const id of fields) $(id).onchange = () => { settings(true); refresh() }
settings(false)
refresh()
if (mobile) {
  $('update').hidden = false
  $('update').onclick = guard(()=>send('submit',[{format:'update'}]))
  const poll = () => { if (!document.hidden) display(JSON.parse(Tube.list())) }
  poll()
  setInterval(poll,500)
} else {
  document.body.classList.add('popup')
  $('tab').hidden = false
  $('tab').onclick = guard(async()=>{ receive((await tabInfo()).url); remember() })
  Promise.all([chrome.tabs.query({active:true,currentWindow:true}),chrome.storage.session.get('draft')]).then(([[tab],{draft}])=>{
    try {
      const current = parse(tab.url)
      receive(tab.url)
      if (draft && draft.key === current.key) {
        $('rows').replaceChildren()
        draft.rows.forEach(pair=>add(...pair))
        mode(draft.clipping)
      }
    } catch {}
  })
  chrome.storage.local.get('jobs').then(({jobs})=>display(jobs || []))
  chrome.storage.onChanged.addListener(changes=>{ if (changes.jobs) display(changes.jobs.newValue || []) })
}
