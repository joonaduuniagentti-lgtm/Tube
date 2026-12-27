(function (root) {
  function ms(input) {
    const s = String(input).trim().replace(',', '.')
    if (!/^(?:\d{1,2}:)?(?:\d{1,3}:)?\d{1,6}(?:\.\d{1,3})?$/.test(s))
      throw Error('Anna aika sekunteina tai muodossa 1:23 tai 1:02:03,500.')
    const parts = s.split(':').map(Number)
    if (parts.slice(1).some(n => n >= 60)) throw Error('Tarkista minuutit ja sekunnit.')
    const n = Math.round(parts.reduce((a,b) => a*60+b, 0)*1000)
    if (n >= 360000000) throw Error('Aikaraja on 100 tuntia.')
    return n
  }
  function time(n) {
    const seconds = Math.floor(n/1000)
    const pad = x => String(x).padStart(2,'0')
    const h = Math.floor(seconds/3600)
    return (h ? h+':'+pad(Math.floor(seconds/60)%60) : Math.floor(seconds/60))
      + ':' + pad(seconds%60) + (n%1000 ? ','+String(n%1000).padStart(3,'0').replace(/0+$/,'') : '')
  }
  function range(a,b) {
    const start = a.trim() ? ms(a) : 0
    const end = b.trim() ? ms(b) : -1
    if (end !== -1 && end <= start) throw Error('Lopun pitää olla alkua myöhemmin.')
    return {start,end}
  }
  function parse(text) {
    const match = text.match(/https?:\/\/[^\s<>"']+/i)
    if (!match) throw Error('Lisää linkki.')
    const url = new URL(match[0].replace(/[.,;!)]+$/,''))
    const host = url.hostname.replace(/^(www|m|music)\./, '')
    const parts = url.pathname.split('/')
    let key
    if (host === 'youtu.be') key = parts[1]
    if (host === 'youtube.com') {
      if (parts[1] === 'watch') key = url.searchParams.get('v')
      if (['shorts','live','embed'].includes(parts[1])) key = parts[2]
    }
    if (!/^[\w-]{11}$/.test(key || '')) throw Error('Tarkista videolinkki.')
    const p = url.searchParams
    let t = p.get('t') || p.get('start') || new URLSearchParams(url.hash.slice(1)).get('t') || '0'
    const fields = t.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/)
    if (fields) t = String((+fields[1]||0)*3600+(+fields[2]||0)*60+(+fields[3]||0))
    return {key,...range(t,p.get('end') || '')}
  }
  root.Core = {ms,time,range,parse}
})(globalThis)
