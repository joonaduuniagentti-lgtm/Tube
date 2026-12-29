'use strict'
const $ = id => document.getElementById(id)
const mobile = !!window.Tube
const {range,parse,time} = Core
const fields = ["format","quality","policy","smart","codec","hardware","adapt","exact","meta","subs","merge","mute","width","fps"]
const cuts = () => [...$('rows').children]
let clipping = false, autoGif = false
let lastList = ''
let activeKey = ''
let activeRow, media, sheet, previewId
const format = ()=>$('format').value
const joined = ()=>clipping && cuts().length>1 && $('merge').checked && !['gif','jpg'].includes(format())
const saved = new Map(JSON.parse(localStorage.getItem('saved')||'[]'))
const valueKey = el=>el.type==='checkbox'?'checked':'value'
function profiles(name='') {
  $('profiles').length = 1
  for (const [label] of saved) $('profiles').add(new Option(label,label))
  $('profiles').value=name
  $('delete').hidden=!name
  localStorage.setItem('saved',JSON.stringify([...saved]))
}
function ranges() {
  if (format()==='jpg') return [{start:Core.ms($('frame').value || '0'),end:-1}]
  return clipping ? cuts().map(row=>{
    const [a,b]=row.querySelectorAll('input')
    return range(a.value,b.value)
  }) : [{start:0,end:-1}]
}
function duration(r) { return r.end<0 ? (media?.windowOnly?0:media?.duration||0)-r.start : r.end-r.start }
function estimate() {
  const height=media?.height||0
  const limit=Number($('quality').value)
  $('qualityNote').hidden=!height || $('limit').hidden || limit<=height
  $('qualityNote').textContent=$('qualityNote').hidden?'':'Lähteessä enintään '+height+'p. Valinta '+limit+'p ei suurenna kuvaa.'
  $('estimate').textContent=''
  try {
    if (format()==='jpg') return
    const list=ranges()
    if (list.some(r=>duration(r)<=0)) return
    const seconds=list.reduce((sum,r)=>sum+duration(r),0)/1000
    const target=Number($('quality').value)
    const rates=(media?.rates||[]).filter(([h])=>h<=target)
    const best=rates.sort(([a,x],[b,y])=>b-a||y-x)[0]
    const videoRate=best?.[1]||({360:700,480:1200,720:2500,1080:5000,1440:9500,2160:18000,4320:50000})[target]
    const kbps=({mp3:245,m4a:130,opus:135,gif:Number($('width').value)**2*Number($('fps').value)*0.0015})[format()] ||
      videoRate + (format()==='mp4' && $('mute').checked ? 0 : 135)
    const size=kbps*seconds/8000
    $('estimate').textContent=time(Math.round(seconds*1000))+'  ·  Arvio yhteensä '+(size<1000 ? Math.max(.1,size).toFixed(1)+' Mt' : (size/1000).toFixed(2)+' Gt').replace('.',',')
  } catch {}
}
function draw() {
  estimate()
  if (!media || !media.duration) return
  const now=Number($('seek').value)
  $('position').textContent=time(now)
  const {offset,span,columns,rows,fps}=media
  const ready=sheet?.naturalWidth>0
  const playing=inside(now)
  $('film').hidden=!playing
  $('prev').disabled=$('next').disabled=!playing
  $('watch').textContent=playing ? (film.paused?'▶  Toista':'Ⅱ  Tauko') : '▶  Hae 6 s esikatselu'
  const inSheet=t=>!playing && ready && t>=offset && t<offset+span
  function picture(context,t,x,y,w,h) {
    if (!ready || t<offset || t>=offset+span) return
    const frame=Math.min(columns*rows-1,Math.floor((t-offset)*fps/1000))
    const dx=sheet.naturalWidth/columns,dy=sheet.naturalHeight/rows
    context.drawImage(sheet,(frame%columns)*dx,Math.floor(frame/columns)*dy,dx,dy,x,y,w,h)
  }
  $('screen').hidden=!inSheet(now)
  const ctx=$('screen').getContext('2d')
  if (inSheet(now)) {
    const k=Math.min(640*columns/sheet.naturalWidth,360*rows/sheet.naturalHeight)
    const w=sheet.naturalWidth/columns*k,h=sheet.naturalHeight/rows*k
    ctx.clearRect(0,0,640,360)
    picture(ctx,now,(640-w)/2,(360-h)/2,w,h)
  }
  $('caption').textContent=!inSheet(now)?'Hae esikatselu valitusta kohdasta.':fps?'Esikatselukuva on suuntaa antava.':'Kansikuva • esikatseluruutuja ei saatavilla'
  if (playing) $('caption').textContent='Äänetön esikatselu · '+media.rate+' kuvaa/s'
  const rail=$('rail').getContext('2d')
  rail.fillStyle='#283541'
  rail.fillRect(0,0,880,92)
  for(let i=0;i<7;i++) picture(rail,media.duration*(i+.5)/7,i*126,0,126,92)
  rail.fillStyle='#07121a66'
  rail.fillRect(0,0,880,92)
  try {
    if (clipping) ranges().forEach((r,i)=>{
      rail.fillStyle=cuts()[i]===activeRow?'#aaffd675':'#bfbeff6b'
      const right=r.end<0?media.duration:r.end
      if (right>r.start) rail.fillRect(r.start/media.duration*880,0,(right-r.start)/media.duration*880,92)
    })
  } catch {}
}
const warning = message => { $('error').textContent = message || '' }
const guard = fn => async () => {
  try { warning(); await fn() } catch (e) { if ($('settings').open) $('settings').close(); warning(e.message) }
}
const film=$('film')
const inside=ms=>media?.clip && film.readyState>=1 && ms>=media.origin && ms<media.origin+film.duration*1000
function clearFilm() {
  film.pause()
  if (film.src) {
    URL.revokeObjectURL(film.src)
    film.removeAttribute('src')
    film.load()
  }
  film.hidden=true
}
function jump(ms) {
  film.pause()
  $('seek').value=Math.round(ms)
  if (inside(Number($('seek').value))) film.currentTime=($('seek').value-media.origin)/1000
  draw()
}
function step(n) {
  if (!media?.clip) return
  const times=media.times
  if (!times?.length) return
  const ms=Number($('seek').value)-media.origin
  let current=times.length-1
  while (current>0 && times[current]>ms+.51) current--
  const target=times[Math.max(0,current+n)]
  if (target===undefined) return
  jump(media.origin+target)
  film.currentTime=(target+0.5)/1000
}
function follow() {
  if (film.paused || !media?.clip) return
  $('seek').value=media.origin+Math.round(film.currentTime*1000)
  draw()
  requestAnimationFrame(follow)
}
film.onplay=follow
film.onpause=draw
film.onended=()=>jump(media.origin)
film.onerror=()=>{ if (film.hasAttribute('src')) warning('Esikatselun toisto ei onnistunut tällä laitteella.') }
film.onloadedmetadata=()=>{ if (media?.clip) jump(media.origin) }
$('prev').onclick=()=>step(-1)
$('next').onclick=()=>step(1)
$('watch').onclick=guard(async()=>{
  if (inside(Number($('seek').value))) {
    if (film.paused) await film.play()
    else film.pause()
    return
  }
  if (!submitted) stopLookup()
  await send('submit',[{...spec({start:Number($('seek').value),end:-1}),format:'preview',play:true}])
})
let lookup='', timer, submitted=false, lastCard
const cooldowns=new Map()
function sourceOf(job) {
  if (job.site && job.site!=='Video') return job.site
  return job.link ? new URL(job.link).hostname : 'YouTube'
}
function rateMessage(end) {
  if (end<=Date.now()) return 'Palvelu rajoitti pyyntöjä (429). Voit yrittää uudelleen.'
  const clock=new Date(end).toLocaleTimeString('fi-FI',{hour:'2-digit',minute:'2-digit',second:'2-digit'})
  return 'Palvelu rajoittaa pyyntöjä (429). Tube odottaa klo '+clock+' asti. Yritä sen jälkeen uudelleen.'
}
function rememberLimits(rows) {
  for (const job of rows) {
    const m=job.detail?.match(/\[429:(\d{10})\]/)
    if (!m || job.state!=='error') continue
    const site=sourceOf(job)
    cooldowns.set(site,Math.max(cooldowns.get(site)||0,Number(m[1])*1000))
  }
}
function limitFor(job) {
  return cooldowns.get(sourceOf(job))||0
}
function showLimit(el,btn,end) {
  el.textContent=rateMessage(end)
  btn.disabled=end>Date.now()
  if (!btn.disabled) return
  const label=el.textContent
  setTimeout(()=>{
    if (el.isConnected && el.textContent===label) {
      el.textContent=rateMessage(end)
      btn.disabled=false
    }
  },Math.max(1,end-Date.now()+50))
}
function linkState(kind,text) {
  $('info').hidden=false
  $('status').className=kind
  $('status').textContent=text
  $('retryInfo').disabled=false
  $('retryInfo').hidden=kind!=='error'
  $('inspect').hidden=kind==='pending' || kind==='error'
}
function stopLookup() {
  clearTimeout(timer)
  if (lookup && submitted) send('drop',lookup).catch(()=>{})
  lookup=''
  submitted=false
}
function scheduleLookup(delay=550) {
  stopLookup()
  const key=activeKey
  if (!key) return
  const end=limitFor(parse($('source').value))
  if (end>Date.now()) {
    linkState('error',rateMessage(end))
    showLimit($('status'),$('retryInfo'),end)
    return
  }
  const token=lookup=Date.now().toString(36)+Math.random().toString(36).slice(2)
  if (delay && lastCard?.key===key && lastCard.expires>Date.now()) {
    loadMedia({...lastCard,lookup:token})
    return
  }
  linkState('pending','Tarkistetaan linkkiä…')
  timer=setTimeout(async()=>{
    if (key!==activeKey || lookup!==token) return
    try {
      const {link,site}=parse($('source').value)
      submitted=true
      await send('submit',[{key,link,site,format:'preview',lookup:token,quality:360,start:0,end:-1}])
      if (lookup===token) timer=setTimeout(()=>{
        if (lookup!==token) return
        stopLookup()
        linkState('error','Tarkistus kesti liian kauan.')
      },45000)
    } catch (e) {
      if (lookup===token) { stopLookup(); linkState('error',e.message) }
    }
  },delay)
}
$('retryInfo').onclick=()=>scheduleLookup(0)
$('cover').onerror=()=>{ $('cover').hidden=true }
function imageURI(bytes) {
  return 'data:image/'+(bytes.startsWith('UklG')?'webp':bytes.startsWith('iVB')?'png':'jpeg')+';base64,'+bytes
}
function showSummary(data) {
  $('summary').hidden=false
  $('title').textContent=data.title||'Video'
  $('byline').textContent=[data.author,data.height?data.height+'p':''].filter(Boolean).join(' · ')
  $('length').hidden=!data.duration || !!data.windowOnly
  $('length').textContent=time(Math.floor((data.duration||0)/1000)*1000)
  if (data.cover) {
    $('cover').hidden=false
    $('cover').src=imageURI(data.cover)
  }
  $('variants').replaceChildren()
  $('tracks').hidden=!data.variants?.length
  for (const [label,value] of data.variants||[]) {
    const term=document.createElement('dt'), detail=document.createElement('dd')
    term.textContent=label
    detail.textContent=value
    $('variants').append(term,detail)
  }
  if (data.blocked) linkState('error',data.blocked)
  else if (data.audioOnly) linkState('','Vain ääni löytyi. Valitse MP3, M4A tai Opus.')
  else if (data.available) linkState('good','Videon tiedot löytyivät')
  else linkState('','Tiedot löytyivät. Videoraitaa ei voitu varmistaa.')
  if (data.audioOnly) $('inspect').hidden=true
}
film.onloadeddata=()=>{
  if (!media?.clip) return
  linkState('good','Esikatselu avautui')
  if ($('cover').hidden && film.videoWidth>0 && film.videoHeight>0) {
    const canvas=document.createElement('canvas')
    canvas.width=240
    canvas.height=Math.round(240*film.videoHeight/film.videoWidth)
    canvas.getContext('2d').drawImage(film,0,0,canvas.width,canvas.height)
    $('cover').src=canvas.toDataURL('image/jpeg')
    $('cover').hidden=false
  }
}
function loadMedia(data) {
  if (!data || data.key!==activeKey || previewId===data.id) return
  if (data.lookup && data.lookup!==lookup) return
  if (lookup && !data.lookup) return
  previewId=data.id
  if (data.lookup) {
    submitted=false
    stopLookup()
    if (data.failure) return linkState('error',data.failure)
    if (!data.expires && data.available) lastCard={...data,expires:Date.now()+180000}
    showSummary(data)
    media=data
    $('duration').textContent=data.windowOnly?'Kesto tuntematon':time(data.duration)
    if (data.duration) $('seek').max=Math.max(1,data.duration-1)
    $('studio').hidden=!(clipping && data.duration && !data.blocked && !data.audioOnly)
    draw()
    return
  }
  stopLookup()
  if ($('summary').hidden) showSummary(data)
  if (!data.clip && data.available) linkState('good','Esikatselutiedot löytyivät')
  clearFilm()
  const keep=data.clip && media?.key===data.key
  if (keep) for (const key of ['offset','span','columns','rows','fps']) data[key]=media[key]
  else sheet=null
  media=data
  if (data.clip) {
    const bytes=Uint8Array.from(atob(data.clip),ch=>ch.charCodeAt(0))
    film.src=URL.createObjectURL(new Blob([bytes],{type:'video/mp4'}))
  }
  $('title').textContent=data.title
  $('studio').hidden=!data.duration
  $('duration').textContent=data.windowOnly?'Kesto tuntematon':time(data.duration)
  $('seek').max=Math.max(1,data.duration-1)
  if (data.image) {
    sheet=new Image()
    sheet.onload=draw
    sheet.src=imageURI(data.image)
  }
  draw()
}
function resetMedia() {
  stopLookup()
  $('info').hidden=true
  $('meta').disabled=false
  $('metaNote').hidden=true
  $('summary').hidden=true
  $('tracks').open=false
  $('tracks').hidden=true
  $('variants').replaceChildren()
  $('cover').hidden=true
  $('cover').removeAttribute('src')
  $('qualityNote').hidden=true
  $('byline').textContent=''
  clearFilm()
  $('origin').textContent=''
  $('studio').hidden=true
  $('title').textContent=''
  $('seek').max=359999999
  $('seek').value=0
  media=sheet=activeRow=previewId=null
}
function selectRow(row) {
  activeRow=row
  cuts().forEach(r=>r.classList.toggle('selected',r===row))
  draw()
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
let caps={}
const names={h264:'H.264',hevc:'HEVC',vp9:'VP9',av1:'AV1'}
async function capabilities() {
  if (mobile) caps=JSON.parse(Tube.capabilities?.()||'{}')
  else if (navigator.mediaCapabilities?.decodingInfo) {
    const codecs={h264:'avc1.640028',hevc:'hvc1.1.6.L123.B0',vp9:'vp09.00.41.08',av1:'av01.0.08M.08'}
    await Promise.all(Object.entries(codecs).map(async ([name,codec])=>{
      for (const framerate of [30,60]) {
        for (const height of [4320,2160,1440,1080,720,480,360]) {
          const contentType=(name==='vp9'?'video/webm':'video/mp4')+'; codecs="'+codec+'"'
          const video={contentType,height,width:Math.ceil(height*8/9)*2,framerate,bitrate:height*height*5}
          const result=await navigator.mediaCapabilities.decodingInfo({type:'file',video}).catch(()=>null)
          if (result?.supported && result.smooth && result.powerEfficient) {
            caps[name+framerate]=height
            break
          }
        }
      }
    }))
  }
  const size=n=>n?n+'p':'–'
  $('device').textContent=Object.keys(caps).length ?
    (mobile?'Laitteistotuki · toisto / pakkaus, 30 kuvaa/s':'Arvio energiatehokkaasta toistosta, 30 kuvaa/s')+
    '\n'+Object.entries(names).map(([k,v])=>v+'  '+size(caps[k+'30'])+(mobile?' / '+size(caps[k+'Enc30']):'')).join('\n')
    : 'Tukitietoja ei saatu. Käytetään tavallista valintaa.'
  refresh()
}
function refresh() {
  const video = ['mp4','mkv'].includes(format())
  const gif=format()==='gif', still=format()==='jpg'
  $('full').parentElement.hidden=gif||still
  if (!gif && autoGif) {
    autoGif=false
    clipping=false
    $('rows').replaceChildren()
  }
  if (still) clipping=false
  if (gif && !clipping) {
    clipping=true
    if (!cuts().length) { add('0:00','0:03'); autoGif=true }
  }
  $('still').hidden=!still
  $('gif').hidden=!gif
  $('silent').hidden=format()!=='mp4'
  $('mergeLine').hidden=gif||still||cuts().length<2
  $('exact').parentElement.hidden=gif
  $('markIn').textContent=still?'Aseta kuva':'Aseta alku'
  $('markOut').hidden=still
  if (media?.lookup) $('studio').hidden=!(clipping && media.duration && !media.blocked && !media.audioOnly)
  $('cuts').hidden = !clipping
  $('more').hidden = clipping||still
  $('captions').hidden = !video
  $('policyLine').hidden = !video
  const exact=clipping && $('exact').checked
  const compatible=$('policy').value==='compatible'
  $('codecLine').hidden=compatible
  const codec=compatible ? 'source' : $('codec').value
  $('adaptLine').hidden=$('policy').value!=='auto' || codec!=='source'
  const supported=Object.entries(names).filter(([id])=>caps[id+'30']>=Number($('quality').value)).map(([,name])=>name)
  $('adaptHint').textContent=$('adaptLine').hidden || !$('adapt').checked ? '' :
    supported.length?'Toistotuki tällä tarkkuudella · '+supported.join(', '):'Tarkkuus säilyy, vaikka laitetuki puuttuisi.'
  $('smartLine').hidden=!video || !exact || codec!=='source'
  const smart=!$('smartLine').hidden && $('smart').checked
  $('codecHint').textContent=codec==='hdr' ? 'Vaatii HDR-lähteen. Käytä koko videota tai nopeaa rajausta.' :
    exact && codec!=='source' && $('hardware').checked ? 'Häviötön välitiedosto voi vaatia paljon tilaa. Ilman laitteistokiihdytystä Tube yrittää pakata suoraan valittuun muotoon.' :
    codec!=='source' ? 'Muunnetaan tarvittaessa. Koodaus voi kestää pitkään ja edellyttää laitetukea.' : ''
  $('policyHint').textContent=codec==='hdr' ? 'HDR säilyy ilman uudelleenpakkausta.' :
    codec!=='source' ? 'Valittu kuvan muoto ohittaa tallennustavan koodekkisuosituksen.' : smart ? 'Kopioi ehjät H.264-jaksot ja pakkaa reunat. Tarvittaessa pakkaa koko leikkeen.' : exact ? 'Tarkka rajaus pakkaa kuvan uudelleen H.264-muotoon kaikissa tiloissa.' : ({
    auto:'Suosii H.264:ää parhaalla sallitulla tarkkuudella. Laiteoptimointi voi muuntaa kuvan tarvittaessa.',
    quality:'Säilyttää valitun lähteen kuvan ja äänen ilman uutta pakkausta.',
    compatible:'H.264 ja AAC. Muuntaa tarvittaessa, mikä vie aikaa ja voi hieman heikentää laatua.'
  })[$('policy').value]
  $('limit').hidden = !video && !still && !gif
  $('full').setAttribute('aria-pressed',String(!clipping))
  $('clip').setAttribute('aria-pressed',String(clipping))
  $('hint').textContent = !$('exact').checked ? 'Nopea tila voi aloittaa hieman ennen valittua kohtaa.'
    : 'Tarkka rajaus voi viedä aikaa.'
  $('action').textContent = !clipping ? 'Lataa' : cuts().length > 1 ? 'Lataa ' + cuts().length + ' leikettä' : 'Lataa leike'
  if (smart) $('hint').textContent='Hakee myös rajojen ympäristöä. Alun tarkistus voi vaatia lisädataa.'
  if (gif) $('hint').textContent='Valitse 0,1–30 sekunnin väli. Yksi GIF jokaista väliä kohti.'
  if (joined()) $('action').textContent='Yhdistä ja lataa'
  if (still) $('action').textContent='Tallenna kuva'
  if (gif) $('action').textContent='Luo GIF'
  cuts().forEach((r,i)=>r.querySelector('.up').hidden=!i)
  draw()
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
    if (evt) { autoGif=false; remember(); draw() }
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
  row.onfocusin=()=>selectRow(row)
  row.onclick=()=>{ if (row.isConnected) selectRow(row) }
  row.querySelector('.up').onclick=()=>{ $('rows').insertBefore(row,row.previousElementSibling); refresh(); remember() }
  row.querySelector('.remove').onclick = () => { row.remove(); selectRow(cuts()[0]); refresh(); remember() }
  $('rows').append(row)
  selectRow(row)
  row.oninput()
  refresh()
}
window.receive = function(text,automatic=true) {
  autoGif=false
  resetMedia()
  $('source').value = text
  $('rows').replaceChildren()
  activeKey = ''
  warning()
  clipping=false
  try {
    const v = parse(text)
    activeKey = v.key
    $('seek').value=v.start
    $('frame').value=time(v.start)
    $('rows').replaceChildren()
    $('source').value = v.link || 'https://youtu.be/'+v.key
    $('origin').textContent=v.site||'YouTube'
    $('meta').disabled=!!v.link && /[?#]/.test(v.link)
    $('metaNote').hidden=!$('meta').disabled
    if (automatic) scheduleLookup()
    else linkState('', 'Linkki tunnistettu')
    if (v.invalidTime) {
      add('','')
      mode(true)
      warning('Linkin aika on virheellinen. Tarkista rajaus tai valitse Koko video.')
    } else if (v.start || v.end !== -1) {
      add(time(v.start),v.end < 0 ? '' : time(v.end))
      mode(true)
    } else refresh()
  } catch(e) { refresh(); warning(e.message) }
}
async function send(action, value) {
  if (action==='clear') lastCard=null
  if (action==='submit') for (const job of value) {
    if (job.key && limitFor(job)>Date.now()) throw Error(rateMessage(limitFor(job)))
  }
  if (!mobile) {
    const result = await chrome.runtime.sendMessage({action,value})
    if (result?.error) throw Error(result.error)
    return result
  }
  if (action === 'drop') Tube.dropLookup?.(value)
  if (action === 'pause') Tube.pause(value)
  if (action === 'resume') Tube.resume(value)
  if (action === 'submit') Tube.submit(JSON.stringify(value))
  if (action === 'cancel') Tube.cancel(value)
  if (action === 'clear') Tube.clear()
  if (action === 'open') Tube.open(value)
}
function spec(r) {
  const {key,link,site}=parse($('source').value)
  const expectAudio=media?.key===key && media.hasAudio===true
  return {key,link,site,expectAudio,caps:!$('adaptLine').hidden && $('adapt').checked?caps:{},format:$('format').value,quality:Number($('quality').value),
    smart:!$('smartLine').hidden && $('smart').checked,hardware:$('hardware').checked,
    codec:$('codecLine').hidden ? 'source' : $('codec').value,policy:$('policy').value,mute:format()==='mp4' && $('mute').checked,width:Number($('width').value),fps:Number($('fps').value),
    meta:!$('meta').disabled && $('meta').checked,subs:$('subs').checked,exact:$('exact').checked,...r}
}
function display(rows) {
  const serialized = JSON.stringify(rows)
  if (lastList === serialized) return
  lastList = serialized
  rememberLimits(rows)
  const pending=rows.find(j=>j.lookup && j.lookup===lookup)
  if (pending?.state==='queue') linkState('pending','Tarkistus jonossa…')
  if (pending?.state==='running') linkState('pending','Tarkistetaan linkkiä…')
  if (pending?.state==='error') {
    stopLookup()
    linkState('error',pending.detail)
    if (pending.detail.includes('[429:')) showLimit($('status'),$('retryInfo'),limitFor(pending))
  }
  rows=rows.filter(j=>!j.lookup && (j.format!=='preview'||j.state!=='done'))
  $('jobs').hidden = !rows.length
  $('inspect').disabled=rows.some(j=>j.format==='preview' && ['running','queue'].includes(j.state))
  $('watch').disabled=$('inspect').disabled
  $('inspect').textContent=$('inspect').disabled?'Haetaan…':'Hae esikatselu'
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
    label.textContent = update ? 'Moottori' : job.format.toUpperCase()+' · '+(job.site||job.key)+bounds
    if (job.verify) label.textContent='Yhteystesti'
    if (job.format==='jpg') label.textContent='JPG · '+(job.site||job.key)+' · '+time(job.start)
    if (job.pieces) label.textContent=job.format.toUpperCase()+' · '+job.pieces.length+' osaa'
    if (job.format==='preview') label.textContent='Esikatselu'
    if (job.format==='repair') label.textContent=job.policy==='compatible'?'Korjaus · H.264':'Korjaus · indeksi'
    detail.textContent = job.detail
    if (['running','queue','paused','pausing'].includes(job.state)) {
      if (!update && job.format!=='preview') {
        const pause=document.createElement('button')
        pause.textContent=job.state==='paused'?'Jatka':'Tauko'
        pause.disabled=job.state==='pausing'
        pause.onclick=guard(()=>send(job.state==='paused'?'resume':'pause',job.id))
        bar.insertBefore(pause,btn)
      }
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
      btn.hidden = update || job.verify
      if (mobile) btn.onclick = guard(()=>send('open',job.id))
      else btn.disabled = true
    } else {
      btn.textContent = 'Yritä uudelleen'
      if (job.detail?.includes('[429:')) showLimit(detail,btn,limitFor(job))
      const {id,uri,path,detail:reason,percent,state,...request}=job
      if (state==='error' && !job.localCut && job.exact && (job.start || job.end>=0) &&
          ['mp4','mkv'].includes(job.format) && !job.verify && job.codec!=='hdr' &&
          /403|FFmpeg|rajaus|alkua ei voitu|aikajan|kesto muuttui|tyhjä tulos|mp4-indeksi|videosta tai äänestä|aikaväli|[Ää]äniraita|[Ll]eikke|[Kk]uva|[Kk]oodekki|[Vv]ideoraita|[Kk]elaus|[Aa]ikaleima|[Tt]iedostoa ei muodostunut/i.test(reason)) {
        const retry=document.createElement('button')
        retry.className='localRetry'
        retry.textContent='Rajaa koko lähteestä…'
        retry.onclick=()=>openGuide('whole',()=>send('submit',[{...request,smart:false,localCut:true}]))
        article.append(retry)
      }
      btn.onclick = guard(()=>{
        if (job.format==='repair') return openFix(job.policy)
        return send('submit',[request])
      })
    }
    $('list').append(article)
  }
}
$('go').onclick = guard(async()=>{
  parse($('source').value)
  if (['mp4','mkv'].includes(format()) && clipping && $('exact').checked && !$('codecLine').hidden && $('codec').value==='hdr')
    throw Error('Poista tarkka leikkaus käytöstä, jotta HDR säilyy.')
  if (media?.blocked) throw Error(media.blocked)
  if (media?.audioOnly && !['mp3','m4a','opus'].includes(format())) throw Error('Valitse äänimuoto.')
  const selected=ranges()
  for (const r of selected) {
    if (clipping && !r.start && r.end<0) throw Error('Anna alku tai loppu.')
    if (format()==='gif' && (r.end-r.start<100 || r.end-r.start>30000)) throw Error('Anna 0,1–30 sekunnin GIF-väli.')
    if (media?.duration && !media.windowOnly && (r.start>=media.duration || r.end>media.duration)) throw Error('Aika ylittää videon keston.')
  }
  const jobs=joined()?[{...spec(selected[0]),pieces:selected}]:selected.map(spec)
  if (new Set(jobs.map(j=>j.start+'/'+j.end)).size !== jobs.length) throw Error('Sama väli on valittu kahdesti.')
  settings(true)
  $('go').disabled = true
  try {
    if (lookup && !submitted) {
      stopLookup()
      linkState('','Linkki tunnistettu')
    }
    await send('submit',jobs)
    setTimeout(()=>$('jobs').scrollIntoView({behavior:'smooth',block:'nearest'}),650)
  } finally { setTimeout(()=>{$('go').disabled=false},850) }
})
$('source').oninput = () => {
  warning()
  try {
    const text = $('source').value
    const v = parse(text)
    if (activeKey !== v.key || v.start || v.end !== -1 || v.invalidTime) receive(text)
  } catch (e) {
    if (activeKey) {
      activeKey=''
      resetMedia()
      $('rows').replaceChildren()
      mode(false)
    }
    if ($('source').value.trim()) warning(e.message)
  }
}
$('reset').onclick = () => {
  if (!mobile) chrome.storage.session.remove('draft')
  activeKey = ''
  resetMedia()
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
capabilities().catch(()=>{ $('device').textContent='Tukitietoja ei saatu.' })
profiles()
resetMedia()
refresh()
$('update').hidden = !mobile && !/Windows/i.test(navigator.userAgent)
if (mobile) {
  const poll = () => {
    if (document.hidden) return
    display(JSON.parse(Tube.list()))
    const latest=Tube.peek?.(previewId || '')
    if (latest) { const data=JSON.parse(latest); loadMedia(data); previewId=data.id }
    if (Tube.folder) folder(Tube.folder())
  }
  poll()
  setInterval(poll,500)
} else {
  document.body.classList.add('popup')
  $('tab').hidden = false
  $('tab').onclick = guard(async()=>{ const [tab]=await chrome.tabs.query({active:true,currentWindow:true}); receive(tab.url||''); remember() })
  Promise.all([chrome.tabs.query({active:true,currentWindow:true}),chrome.storage.session.get(['draft','preview'])]).then(([[tab],{draft,preview}])=>{
    try {
      const current = parse(tab.url)
      if (activeKey || $('source').value || current.generic && draft?.key!==current.key && preview?.key!==current.key) return
      receive(tab.url,false)
      if (preview?.key===current.key && preview.lookup) lookup=preview.lookup
      loadMedia(preview)
      if (draft && draft.key === current.key) {
        $('rows').replaceChildren()
        draft.rows.forEach(pair=>add(...pair))
        mode(draft.clipping)
      }
    } catch {}
  })
  chrome.storage.local.get(['jobs','destination']).then(({jobs,destination})=>{ display(jobs || []); folder(destination) })
  chrome.storage.onChanged.addListener(changes=>{
    if (changes.jobs) display(changes.jobs.newValue || [])
    if (changes.preview) loadMedia(changes.preview.newValue)
    if (changes.destination) folder(changes.destination.newValue)
  })
}

function folder(destination) {
  $('folder').textContent=$('destination').textContent=destination || 'Lataukset / Tube'
}
$('inspect').onclick=guard(async()=>{
  if (!$('summary').hidden && media?.lookup) $('studio').hidden=!media.duration
  const seconds=Number($('seek').value) || 0
  await send('submit',[{...spec({start:seconds,end:-1}),format:'preview',play:!!parse($('source').value).link}])
})
$('seek').oninput=()=>jump(Number($('seek').value))
$('backward').onclick=()=>jump(Number($('seek').value)-1000)
$('forward').onclick=()=>jump(Number($('seek').value)+1000)
function mark(index) {
  film.pause()
  if (format()==='jpg') {
    $('frame').value=time(Number($('seek').value))
    return
  }
  mode(true)
  const row=activeRow?.isConnected ? activeRow : cuts()[0]
  selectRow(row)
  row.querySelectorAll('input')[index].value=time(Number($('seek').value))
  row.oninput(true)
}
$('markIn').onclick=()=>mark(0)
$('markOut').onclick=()=>mark(1)
function openFix(mode='compatible') {
  $('fixMode').value=mode
  $('fixMode').onchange()
  $('fix').showModal()
}
$('repair').onclick=()=>openFix()
$('dismiss').onclick=()=>$('fix').close()
$('fixMode').onchange=()=>{
  $('fixHint').textContent=$('fixMode').value==='compatible'
    ? 'Suositus, jos kelaus hyppää alkuun. Kuva pakataan uudelleen tihein avainkuvin. Laatu voi hieman heikentyä.'
    : 'Rakentaa MP4-indeksin uudelleen. Kuva ja ääni säilyvät alkuperäisinä.'
}
$('pick').onclick=guard(async()=>{
  const policy=$('fixMode').value
  $('fix').close()
  if (mobile) Tube.repair(policy==='compatible')
  else await send('submit',[{format:'repair',policy}])
})
$('tools').onclick=()=>$('settings').showModal()
$('close').onclick=()=>$('settings').close()
$('choose').onclick=guard(()=>mobile?Tube.choose(false):send('choose'))
$('default').onclick=guard(()=>mobile?Tube.choose(true):send('default'))
$('update').onclick=guard(()=>{ $('settings').close(); return send('submit',[{format:'update'}]) })
$('save').onclick=()=>{ $('new').hidden=!$('new').hidden; $('name').focus() }
$('confirm').onclick=guard(()=>{
  const name=$('name').value.trim()
  if (!name) throw Error('Anna profiilille nimi.')
  saved.set(name,Object.fromEntries(fields.map(id=>[id,$(id)[valueKey($(id))]])))
  profiles(name)
  $('new').hidden=true
  $('name').value=''
})
$('delete').onclick=()=>{ saved.delete($('profiles').value); profiles() }
$('profiles').onchange=()=>{
  const data=saved.get($('profiles').value)
  $('delete').hidden=!data
  if (data) {
    for (const id of fields) if (id in data) $(id)[valueKey($(id))]=data[id]
    settings(true)
    refresh()
  }
}
window.versionResult = latest=>{
  const version=mobile?Tube.version():chrome.runtime.getManifest().version
  const newer=latest && latest.localeCompare(version,'en',{numeric:true})>0
  $('version').textContent='Asennettu '+version+' · '+(!latest?'Tarkistus ei onnistunut':newer?'Uusi versio '+latest:'Ajan tasalla')
  $('builds').hidden=false
}
$('releases').onclick=async()=>{
  $('version').textContent='Tarkistetaan…'
  if (mobile) Tube.checkVersion()
  else {
    try { versionResult((await send('version')).version) }
    catch { versionResult('') }
  }
}
$('builds').onclick=()=>mobile?Tube.releases():chrome.tabs.create({url:'https://github.com/joonaduuniagentti-lgtm/Tube/actions/workflows/build.yml'})

$('verify').onclick=guard(()=>{
  $('settings').close()
  return send('submit',[{key:'YE7VzlLtp-4',format:'mp4',mute:true,start:15000,end:18500,quality:360,verify:true}])
})

const topics = {
  source:['Videolinkki',mobile
    ? 'Liitä julkisen videon osoite tai valitse selaimesta Jaa ja sitten Tube. Rasti tyhjentää kentän ja rajaukset. Korjaa video avaa työkalun laitteessa jo olevalle tiedostolle.'
    : 'Liitä julkinen linkki tai valitse Nykyinen sivu, kun video on auki Bravessa. Rasti tyhjentää linkin ja rajaukset. Korjaa video käsittelee paikallista tiedostoa.'],
  inspect:['Lähteen tiedot ja esikatselu','Videon tiedot löytyivät tarkoittaa, että palvelu ilmoitti videoraidan. Lataus voi silti epäonnistua. Lähteen tiedot näyttää saatavilla olevat tarkkuudet ja koodekit. Hae esikatselu hakee kuvia tai lyhyen äänettömän näytteen.'],
  seek:['Aikajana ja kuva kerrallaan','Vedä liukusäädin haluamaasi kohtaan. Siirry sekunti kerrallaan painikkeilla −1 s ja +1 s. Hae kuuden sekunnin näyte, niin voit siirtyä siinä kuva kerrallaan. Aseta alku ja Aseta loppu kopioivat ajan valittuun väliin.'],
  rangeMode:['Koko video tai aikaväli','Koko video tallentaa kaiken. Rajaa aika tallentaa vain valitun osan. Esimerkiksi kaksi ensimmäistä minuuttia saat jättämällä alun tyhjäksi ja kirjoittamalla loppuun 2:00.'],
  add:['Alku, loppu ja useita välejä','Anna aika sekunteina tai muodossa 1:02,500. Tyhjä alku tarkoittaa videon alkua, tyhjä loppu videon loppua. Lisää väli tekee uuden leikkeen. Nuoli siirtää väliä ylöspäin ja Poista poistaa sen.'+(mobile?'':' Alku nyt ja Loppu nyt käyttävät avoimen välilehden videon toistokohtaa.')],
  merge:['Yhdistä tässä järjestyksessä','Valittuna saat yhden tiedoston, jossa välit seuraavat toisiaan listan järjestyksessä. Muuten jokainen väli tallentuu erikseen.'],
  exact:['Tarkka leikkaus','Valitse tämä, kun leikkeen pitää alkaa ja päättyä tarkasti. Tavallinen tarkka leikkaus pakkaa kuvan uudelleen. Se vie aikaa ja voi hieman heikentää laatua. Ilman valintaa nopea leikkaus voi alkaa aiemmasta avainkuvasta.'],
  smart:['Älyleikkaus','Tube yrittää kopioida H.264-videon keskiosan ilman laadun muutosta ja pakata vain leikkauskohtien ympäristön. Jos liitos ei onnistu, Tube pakkaa koko leikkeen. Toiminto edellyttää tarkkaa leikkausta ja automaattista kuvan muotoa.'],
  profiles:['Omat profiilit','Valitse asetukset, paina Tallenna, anna nimi ja lisää profiili. Valitse se myöhemmin luettelosta. Linkki ja aikarajat eivät tallennu profiiliin. Poista hävittää vain valitun profiilin.'],
  format:['Muoto','MP4 sopii useimpiin gallerioihin. MKV tukee monia raita- ja tekstitysmuotoja, mutta kaikki galleriat eivät avaa sitä.\n\nMP3, M4A ja Opus tallentavat pelkän äänen. MP3 on yleinen, M4A sopii monille puhelimille ja Opus säästää tilaa. GIF tekee äänettömän animaation ja JPG tallentaa yhden kuvan.'],
  quality:['Enimmäislaatu','Tube valitsee saatavilla olevan tarkkuuden enintään tähän rajaan asti, jos lähde ilmoittaa tarkkuuden. Jos korkein lähde on 480p, myös 1080p-valinnalla saat enintään 480p. Suurempi tarkkuus lisää yleensä tiedostokokoa.'],
  policy:['Tallennustapa','Automaattinen suosii hyvin toistuvaa videota. Paras kuvanlaatu suosii laadukasta lähderaitaa ja välttää uudelleenpakkausta. Paras yhteensopivuus käyttää H.264-kuvaa ja AAC-ääntä. Kokeile sitä, jos galleria ei avaa videota.\n\nTarkka leikkaus ja erikseen valittu kuvan muoto voivat vaatia uuden pakkauksen.'],
  adapt:['Optimoi tälle laitteelle','Tube vertaa videon tarkkuutta ja kuvataajuutta laitteen ilmoittamaan toistotukeen. Se voi muuntaa kuvan H.264-muotoon, jos laite ei tue alkuperäistä koodekkia. Tuki on arvio ja voi vaihdella soittimittain.'],
  codec:['Kuvan muoto','Automaattinen noudattaa tallennustapaa. HEVC ja AV1 voivat pienentää tiedostoa, mutta muuntaminen voi kestää pitkään ja kaikki soittimet eivät tue niitä. HDR säilyttää lähteen laajan kirkkausalueen. Se vaatii HDR-lähteen sekä koko videon tai nopean leikkauksen.'],
  hardware:['Laitteistokiihdytys','Kun valmis tiedosto vaatii kuvan muuntamista, Tube kokeilee laitteen videokoodainta. Jos se ei onnistu, Tube käyttää ohjelmistopakkausta. Tämä ei nopeuta verkkolatausta eikä kaikkia leikkausvaiheita.'],
  mute:['Ilman ääntä','Jättää ääniraidan pois MP4-tiedostosta. Lähteestä riippuen ääni voi silti siirtyä verkon yli.'],
  width:['GIF-leveys','Animaation enimmäisleveys pikseleinä. Korkeus mukautuu kuvasuhteeseen. Pienempi leveys tuottaa yleensä pienemmän tiedoston.'],
  fps:['Kuvaa sekunnissa','Suurempi arvo tekee liikkeestä tasaisempaa ja kasvattaa yleensä GIF-tiedostoa. Kokeile ensin 12 kuvaa sekunnissa.'],
  frame:['Kuvan ajankohta','Anna aika, esimerkiksi 0:12,500, tai valitse kohta aikajanalta ja paina Aseta kuva. Tube tallentaa yhden JPG-kuvan.'],
  meta:['Metatiedot ja luvut','Liittää esimerkiksi otsikon ja saatavilla olevat luvut koko tiedostoon. Jos osoitteessa on lisäparametreja, Tube jättää tämän vaiheen väliin yksityisyyden vuoksi.'],
  subs:['Tekstitykset','Yrittää upottaa suomen- ja englanninkieliset tekstitykset koko MP4- tai MKV-videoon. Saatavuus riippuu lähteestä. Valitse tekstitys soittimessa, joka tukee sitä.'],
  estimate:['Lataus ja kokoarvio','Lataa lisää työn jonoon. Arvio koskee lopputiedostojen yhteiskokoa. Lataus ja käsittely voivat tarvita enemmän dataa ja väliaikaista tilaa. Tallennuskansion voit vaihtaa asetuksista.'],
  queueHead:['Jono ja historia','Tauko keskeyttää työn. Jatka voi joutua hakemaan keskeneräisen osuuden uudelleen. Peru lopettaa työn. Yritä uudelleen käyttää alkuperäisiä asetuksia. Jos muutat valintoja, käynnistä uusi lataus ylhäältä.\n\nTyhjennä historia poistaa päättyneiden töiden tiedot. Tallennetut tiedostot säilyvät.'],
  fixMode:['Korjaa video','Uusi indeksi säilyttää kuvan ja äänen. Tekstityksen muoto voi muuttua. Kuvatekstityksillä tulos voi olla MKV. Jos kelaus yhä hyppää alkuun, kokeile H.264 + AAC -vaihtoehtoa. Korjaus tallentaa uuden kopion.'],
  deviceHead:['Laitteen videotuet','Koodekki on kuvan pakkaustapa. Arvot kertovat arvioidun enimmäistarkkuuden 30 kuvalla sekunnissa.'+(mobile?' Ensimmäinen arvo koskee toistoa ja toinen pakkausta.':'')+' Viiva tarkoittaa, ettei tukea voitu varmistaa.'],
  folderHead:['Tallennuskansio','Valitse kansio tuleville tiedostoille. Palauta oletus käyttää taas kansiota Lataukset / Tube. Jo tallennetut tiedostot pysyvät paikoillaan.'],
  testHead:['Testaa lataus','Hakee lyhyen esimerkkileikkeen YouTubesta, avaa sen ja poistaa testitiedoston. Testi koskee kyseistä lähdettä ja nykyistä yhteyttä.'],
  updatesHead:['Päivitykset',(mobile?'Ensimmäisen YouTube-latauksen yhteydessä Tube tarkistaa moottoripäivityksen. Päivitä moottori tekee tarkistuksen käsin. Kokeile sitä, jos aiemmin toiminut palvelu lakkaa toimimasta. ':'Windows-asentimen käyttäjä voi päivittää latausmoottorin erikseen. ')+'Tarkista sovelluspäivitys vertaa versionumeroita. Avaa koonnit näyttää GitHubissa ladattavat paketit. Asennus tehdään erikseen.'],
  whole:['Rajaa koko lähteestä','Tube lataa koko videon väliaikaisesti ja leikkaa siitä aiemmin valitsemasi välin tai välit. Tämä voi kuluttaa huomattavasti enemmän mobiilidataa ja tallennustilaa. Vain valmis tulos jää talteen.']
}
function openGuide(key,confirmAction) {
  const [title,body]=topics[key]
  $('guideTitle').textContent=title
  $('guideText').textContent=body
  $('wholeConfirm').hidden=!confirmAction
  $('wholeConfirm').onclick=confirmAction?guard(async()=>{
    $('guide').close()
    await confirmAction()
  }):null
  $('guide').showModal()
  $('guide').scrollTop=0
}
$('guideClose').onclick=()=>$('guide').close()
$('guide').onclick=e=>{
  if (e.target!==$('guide')) return
  const r=e.target.getBoundingClientRect()
  if (e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) $('guide').close()
}
for (const [key,[title]] of Object.entries(topics)) {
  if (key==='whole') continue
  const control=$(key)
  const button=document.createElement('button')
  button.type='button'
  button.className='explain'
  button.dataset.topic=key
  button.setAttribute('aria-label','Ohje – '+title)
  button.setAttribute('aria-haspopup','dialog')
  button.onclick=()=>openGuide(key)
  const label=control.closest('label')
  if (label) {
    const wrap=document.createElement('div')
    wrap.className=label.classList.contains('option')?'checkHelp':'fieldHelp'
    label.before(wrap)
    wrap.append(label,button)
  } else if (key==='source') document.querySelector('label[for=source]').after(button)
  else if (key==='seek') $('position').after(button)
  else if (key==='rangeMode') control.append(button)
  else if (key==='inspect') control.before(button)
  else if (key==='queueHead' || key.endsWith('Head')) control.append(button)
  else control.after(button)
}
