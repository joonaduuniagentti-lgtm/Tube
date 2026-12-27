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
  const sites = [
    ['Bilibili','bilibili.com','bilibili.tv','b23.tv','bili2233.cn'],
    ['Vimeo','vimeo.com'],['Dailymotion','dailymotion.com','dai.ly'],
    ['Twitch','twitch.tv'],['Instagram','instagram.com','instagr.am'],
    ['TikTok','tiktok.com'],['Facebook','facebook.com','fb.watch','fb.com'],
    ['X','x.com','twitter.com'],['Reddit','reddit.com','redd.it']
  ]
  function parse(text) {
    const match = text.match(/https?:\/\/[^\s<>"'\\]+/i)
    if (!match) throw Error('Lisää linkki.')
    const url = new URL(match[0].replace(/[.,;!)。，】]+$/,''))
    const host = url.hostname.replace(/^(www|m|music)\./, '')
    if (url.username || url.password || url.port || url.href.length>4096 || !host.includes('.') ||
        /(?:^|\.)(?:localhost|local|internal|lan|\d+)$/.test(host)) throw Error('Tarkista verkko-osoite.')
    if (host==='bilibili.com') {
      const match=url.pathname.match(/^\/(?:[a-z]{2}(?:-[a-z]{2,4})?\/)?video\/((?:bv[a-z0-9]{10}|av\d+))\/?$/i)
      if (match) {
        url.hostname='www.bilibili.com'
        url.pathname='/video/'+match[1]
      }
    }
    const parts = url.pathname.split('/')
    const p = url.searchParams
    const hash = new URLSearchParams(url.hash.slice(1))
    let key
    if (host === 'youtu.be') key = parts[1]
    if (host === 'youtube.com' || host==='youtube-nocookie.com') {
      if (parts[1] === 'watch') key = p.get('v')
      if (['shorts','live','embed'].includes(parts[1])) key = parts[2]
    }
    const yt=/^[\w-]{11}$/.test(key||'')
    const site=sites.find(([, ...domains])=>domains.some(d=>host===d || host.endsWith('.'+d)))
    const file=/\.(mp4|mov|m4v|webm|mkv|avi|ts|m3u8|mpd|ogv|flv|3gp)$/i.test(url.pathname)
    if (!yt && ((!site && !file) || url.pathname==='/' || url.protocol!=='https:'))
      throw Error('Liitä tuettu videolinkki tai suora HTTPS-videotiedosto.')
    let t = (yt || ['Twitch','Bilibili','Vimeo','Facebook'].includes(site?.[0]) ? p.get('t') || p.get('start') : null)
      || hash.get('t') || '0'
    const fields = t.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/)
    if (fields) t = String((+fields[1]||0)*3600+(+fields[2]||0)*60+(+fields[3]||0))
    if (yt) return {key,...range(t,p.get('end') || '')}
    if (!/^[\d:.]+$/.test(t)) t='0'
    const link=url.href
    let x=2166136261, y=5381
    for (const c of link) {
      x=Math.imul(x^c.charCodeAt(0),16777619)
      y=Math.imul(y,33)^c.charCodeAt(0)
    }
    key='net_'+(x>>>0).toString(36)+'_'+(y>>>0).toString(36)
    return {key,link,site:site?.[0]||'Video',...range(t,'')}
  }
  root.Core = {ms,time,range,parse}
})(globalThis)
