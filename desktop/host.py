import base64
import http.client
import hashlib
from contextlib import contextmanager
import uuid
import urllib.request
import urllib.parse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time

BUNDLED = bool(getattr(sys,"frozen",False))
ROOT = Path(sys.executable if BUNDLED else __file__).resolve().parent
if __package__:
    from . import media
else:
    sys.path.insert(0,str(ROOT))
    import media
MOBILE = bool(os.environ.get("TUBE_BIN"))
PROFILES = json.loads(((ROOT if MOBILE else ROOT.parent / "ui") / "profiles.json").read_text(encoding="utf-8"))
WINDOWS = os.name == "nt"


def read(stream):
    head = stream.read(4)
    if not head:
        return None
    size, = struct.unpack("=I", head)
    if not 0 < size <= 16384:
        raise ValueError("Invalid size")
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size-len(data))
        if not chunk:
            raise EOFError("Lyhyt viesti.")
        data.extend(chunk)
    return json.loads(data)


def report(state, detail, percent=-1, **extra):
    data = json.dumps(dict(state=state, detail=detail, percent=percent, **extra)).encode()
    if MOBILE:
        print(data.decode(),flush=True)
        return
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


def public_host(host):
    import socket,ipaddress
    try:
        records = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError as err:
        raise ValueError("Sivustoa ei löytynyt. Tarkista osoite ja verkkoyhteys.") from err
    if not records:
        raise ValueError("Sivustoa ei löytynyt.")
    for record in records:
        ip = ipaddress.ip_address(record[4][0])
        ip = getattr(ip,"ipv4_mapped",None) or ip
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Valitse julkinen verkko-osoite.")


def web_host(link):
    url = urllib.parse.urlsplit(link)
    host = url.hostname or ""
    if (len(link)>4096 or re.search(r"[\s\\\x00-\x1f]",link) or url.scheme!="https" or url.username is not None
            or url.port not in (None,443) or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]+",host)
            or host.endswith((".local",".internal",".lan",".localhost",".home",".arpa",".invalid",".test",".onion"))
            or (url.path in ("","/") and not url.query)):
        raise ValueError("Tarkista verkko-osoite.")
    return host


def address(job,resolve=False):
    key = job["key"]
    link = job.get("link")
    if not link and re.fullmatch(r"[a-zA-Z0-9_-]{11}",key):
        return "https://www.youtube.com/watch?v="+key
    if not link or not re.fullmatch(r"net_[a-z0-9]{1,7}_[a-z0-9]{1,7}",key):
        raise ValueError("Tarkista linkki.")
    url = urllib.parse.urlsplit(link)
    host = web_host(link)
    if resolve:
        public_host(host)
    if host in ("bilibili.com","www.bilibili.com","m.bilibili.com"):
        match = re.fullmatch(r"/(?:[a-z]{2}(?:-[a-z]{2,4})?/)?video/(bv[a-z0-9]{10}|av\d+)/?",url.path,re.I)
        if match:
            return url._replace(netloc="www.bilibili.com",path="/video/"+match[1]).geturl()
    return link


def cut_flags(job):
    codec = job.get("codec","source")
    if job.get("format") in ("mp4","mkv") and codec in ("av1","hevc"):
        if not job.get("hardware",True):
            _,flags = next(media.encoders(codec,False,False))
            return flags+media.ENCODE[-2:]
        # MediaCodec receives decoded frames. Keep the staging video lossless.
        flags = media.ENCODE.copy()
        flags[flags.index("-crf")+1] = "0"
        return flags
    return media.ENCODE


def arguments(job, folder):
    key, fmt, quality = job["key"], job["format"], job["quality"]
    start, end = job["start"], job["end"]
    link = address(job)
    if fmt not in ("mp4", "mkv", "mp3", "m4a", "opus", "gif", "jpg", "preview") or quality not in (360, 480, 720, 1080, 1440, 2160, 4320):
        raise ValueError("Tarkista asetukset.")
    if not (type(start) is int and type(end) is int and 0 <= start < 360000000 and
            (end == -1 or start < end < 360000000)):
        raise ValueError("Tarkista ajat.")
    section = start > 0 or end != -1
    exact = section and job.get("exact")
    profile = fmt
    if job.get("mute") and fmt == "mp4":
        profile = "silent"
    if fmt in ("gif", "jpg", "preview"):
        profile = "silent"
        if fmt == "preview":
            quality = 360
    args = PROFILES["base"] + ["--match-filters","!is_live"] + [s.replace("@", str(quality)) for s in PROFILES[profile]]
    if job.get("link"):
        args += ["--playlist-items","1"]
        if any(host == d or host.endswith("."+d) for host in [web_host(link)] for d in ("bilibili.com","bilibili.tv","b23.tv","bili2233.cn")):
            args.append("--check-formats")
        if profile in ("mp4","mkv","silent"):
            i = args.index("-f")+1
            q = f"[height<=?{quality}]"
            args[i] = f"bv*{q}+ba/b{q}/bv{q}" if profile!="silent" else f"bv*{q}"
    if job.get("videoOnlyTest") and not job.get("link"):
        args[args.index("-f")+1]=f"bv[height<={quality}]"
    if profile in ("mp4","mkv","silent"):
        args += ["--format-sort-force","-S",media.order(job.get("policy","auto"))]
    if fmt in ("mp4","mkv"):
        codec = job.get("codec","source")
        if codec not in ("source","av1","hevc","hdr"):
            raise ValueError("Tarkista koodekki.")
        if codec=="hdr":
            if exact or job.get("policy")=="compatible" or job.get("smart"):
                raise ValueError("HDR vaatii alkuperäisen kuvan ja nopean rajauksen.")
            i = args.index("-f")+1
            args[i] = args[i].replace("[height","[dynamic_range~='^(HDR|HLG|DV)'][height")
        elif codec!="source":
            name = "av01" if codec=="av1" else "hevc"
            args[args.index("-S")+1] = "height,width,vcodec:"+name+",quality,fps,br"
    caps = job.get("caps") or {}
    if fmt in ("mp4","mkv") and codec=="source" and job.get("policy","auto")=="auto" and caps:
        for name,tag in (("h264","avc"),("av1","av01"),("vp9","vp9"),("hevc","hevc")):
            if caps.get(name+"30",0)>=quality:
                args[args.index("-S")+1] = "height,width,+codec:"+tag+":m4a,quality,fps,br"
                break
    if job.get("checkTracks") and "--check-formats" not in args:
        args.append("--check-formats")
    if fmt in ("mp4","mkv") and not job.get("mute"):
        # Observe the actual extraction even when a UI lookup hasn't completed.
        args += ["--no-quiet","--progress","--print","before_dl:TUBE_AUDIO=%(acodec)j|%(formats.:.acodec)j"]
    stamp = ""
    if section:
        until = "inf" if end == -1 else str(end/1000)
        stamp = f" [{start}-{end if end != -1 else ''}]"
        args += ["--download-sections", f"*{start/1000}-{until}"]
        # --print makes yt-dlp quiet. Keep FFmpeg's HTTP errors visible so
        # a rate limit is not mistaken for an encoder failure and retried.
        flags = ["-loglevel","warning"]
        if job.get("window"):
            flags += ["-copyts","-start_at_zero","-avoid_negative_ts","disabled","-use_editlist","1","-f","mp4"]
        elif exact:
            args.append("--force-keyframes-at-cuts")
            if profile in ("mp4","mkv","silent"):
                mux = "matroska" if fmt=="mkv" else "mp4"
                flags += cut_flags(job) + ["-c:a","aac","-b:a","192k","-f",mux]
        args += ["--downloader-args","ffmpeg_o:"+" ".join(flags)]
    else:
        if job.get("meta") and fmt not in ("gif","jpg","preview") and not (
                job.get("link") and (urllib.parse.urlsplit(link).query or urllib.parse.urlsplit(link).fragment)):
            args.append("--embed-metadata")
        if job.get("subs") and fmt in ("mp4", "mkv"):
            args += PROFILES["subs"]
    template = str(folder).replace("%", "%%") + os.sep + "%(title).65B [%(id).40B]" + stamp + ".%(ext)s"
    return args + ["--encoding", "utf-8", "-o", template, link]


def publish(file, out):
    for i in range(1000):
        target = out / (file.name if i == 0 else f"{file.stem} ({i}){file.suffix}")
        try:
            os.link(file, target)
            return target
        except FileExistsError:
            continue
        except OSError:
            try:
                handle = target.open("xb")
            except FileExistsError:
                continue
            try:
                with file.open("rb") as src, handle:
                    shutil.copyfileobj(src, handle)
                return target
            except Exception:
                target.unlink(missing_ok=True)
                raise
    raise FileExistsError("Liian monta samannimistä tiedostoa.")


def stop(proc):
    if proc.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass



class Interrupted(Exception):
    pass


LIMIT = re.compile(r"(?i)\b(?:(?:HTTP(?:/\d(?:\.\d)?| error)?|server returned|status(?: code)?|response code)\s*[:=]?\s*429\b|too many requests\b)")
PACE = ["--sleep-requests","0.8"]


class RateLimit(Exception):
    # Separate from DownloadError and RuntimeError: never try another transfer.
    def __init__(self, until):
        super().__init__(f"Palvelu rajoittaa pyyntöjä. [429:{until}]")


def service(job):
    if not job.get("link"):
        return "youtube.com"
    host = web_host(job["link"])
    for group in (("youtube.com","youtu.be","youtube-nocookie.com","googlevideo.com"),
                  ("bilibili.com","bilibili.tv","b23.tv","bili2233.cn"),
                  ("x.com","twitter.com"),("vimeo.com",),("tiktok.com",),
                  ("facebook.com","fb.watch"),("instagram.com","instagr.am"),
                  ("reddit.com","redd.it"),("dailymotion.com","dai.ly"),("twitch.tv",)):
        if any(host==d or host.endswith("."+d) for d in group):
            return group[0]
    return host.removeprefix("www.")


class Requests:
    def __init__(self,root,job):
        site = service(job)
        self.path = root/(".rate-"+hashlib.sha256(site.encode()).hexdigest()[:24])
        self.youtube = site=="youtube.com"
        self.key = None if job.get("link") or job.get("verify") else job["key"]
        self.cache = root/".recent"

    @contextmanager
    def hold(self,check):
        # The Android preview worker and the download queue run separate hosts.
        # An OS lock is released even if either process is killed.
        with self.path.open("a+b") as state:
            waiting = False
            while True:
                check()
                try:
                    if WINDOWS:
                        import msvcrt
                        state.seek(0)
                        msvcrt.locking(state.fileno(),msvcrt.LK_NBLCK,1)
                    else:
                        import fcntl
                        fcntl.flock(state,fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except (BlockingIOError,PermissionError):
                    if not waiting:
                        report("running","Odotetaan saman palvelun edellistä hakua…")
                        waiting = True
                    time.sleep(.15)
            state.seek(0)
            try:
                last,until,count = json.loads(state.read())
            except ValueError:
                last,until,count = 0,0,0
            now = time.time()
            if now<until:
                raise RateLimit(until)
            def save(start,deadline,strikes):
                state.seek(0)
                state.truncate()
                state.write(json.dumps([start,deadline,strikes]).encode())
                state.flush()
            def limited(line):
                now = time.time()
                strikes = min(3,count+1) if until and now-until<3600 else 1
                seconds = 900 * 2**(strikes-1)
                hint = re.search(r"(?i)\bretry-after\s*[:=]\s*(\d{1,7})\b",line)
                if hint:
                    seconds = max(seconds,int(hint[1]))
                end = int(now+seconds)+1
                save(now,end,strikes)
                if self.youtube:
                    self.cache.unlink(missing_ok=True)
                raise RateLimit(end)
            def start():
                if self.youtube and 0<=now-last<1.5:
                    while time.time()<last+1.5 and time.time()>=last:
                        check()
                        time.sleep(.1)
                check()
                save(time.time(),until,count)
            yield start,limited

    def recent(self):
        if not self.youtube:
            return
        try:
            if 0<=time.time()-self.cache.stat().st_mtime<180:
                info = json.loads(self.cache.read_bytes())
                if self.key and info.get("id")==self.key:
                    return info
                return
            self.cache.unlink(missing_ok=True)
        except (OSError,ValueError,AttributeError):
            return

    def remember(self,info):
        # Only one public, non-live YouTube extraction, in app-private storage.
        if not (self.key and info.get("id")==self.key and info.get("extractor_key")=="Youtube"
                and info.get("availability")=="public" and info.get("formats")
                and not info.get("is_live") and not info.get("has_drm")):
            return
        data = json.dumps(info,ensure_ascii=False).encode()
        if len(data)>6000000 or re.search(rb'"(?:cookies?|authorization)"\s*:',data,re.I):
            return
        try:
            private_write(self.cache,data)
        except OSError:
            pass


def private_write(path,data):
    with open(path,"wb",opener=lambda name,flags:os.open(name,flags,0o600)) as stream:
        stream.write(data)


class DownloadError(RuntimeError):
    def __init__(self, message, retry=False):
        super().__init__(message)
        self.retry = retry


def download_error(lines):
    # Keep useful diagnostics even when yt-dlp appends a generic exit status.
    log = "\n".join(lines)
    if LIMIT.search(log):
        return DownloadError(diagnosis("HTTP 429"))
    status = re.search(r"ffmpeg exited with code (-?\d+)",log,re.I)
    blocked = re.search(r"(?:HTTP (?:error )?|server returned )(?:4\d\d|5\d\d)|forbidden|DRM|sign in|login required|private video|no space|disk full|permission denied|read-only|too many requests|timed out|not available in your country",log,re.I)
    if blocked:
        return DownloadError(diagnosis(next(line for line in reversed(lines) if blocked[0].lower() in line.lower())))
    failure = re.search(r"unknown (?:encoder|decoder)|(?:encoder|decoder) .{0,80}not found|error opening (?:input|output|encoder)|invalid data found|postprocessing:|error while opening encoder",log,re.I)
    if status or failure:
        if failure:
            message = diagnosis(failure[0])
            if message==failure[0]:
                message = "Kuvan tai äänen käsittely epäonnistui."
        else:
            message = "Kuvan tai äänen käsittely keskeytyi."
        if status:
            message += " FFmpeg-koodi " + status[1] + "."
        return DownloadError(message,True)
    reason = next((line for line in reversed(lines) if "error" in line.lower()),lines[-1] if lines else "")
    return DownloadError(diagnosis(reason))


def diagnosis(raw):
    if LIMIT.search(raw):
        return "Palvelu rajoittaa pyyntöjä. Odota ennen uutta yritystä."
    if re.search(r"(?i)\b(?:bot|log in|sign in)\b",raw):
        return "Palvelu vaatii vahvistusta tai kirjautumisen. Tarkista käyttöoikeus selaimessa."
    status = re.search(r"(?i)\b(?:HTTP(?: error)?|server returned|status(?: code)?)\s*[:=]?\s*(403|429)\b",raw)
    if status:
        return ("Palvelu esti pyynnön (403). Tarkista videon saatavuus selaimessa." if status[1]=="403" else
                "Palvelu rajoittaa pyyntöjä. Odota ennen uutta yritystä.")
    for tests, explanation in [
        (("invalid data found when processing input","error opening input files","moov atom not found"),
         "Videoraitaa ei voitu avata. Tarkista linkki uudelleen tai kokeile toista tarkkuutta."),
        (("failed to extract any player response","unable to extract initial player"), "Palvelu ei antanut soittimen tietoja. Päivitä moottori ja tarkista verkkoyhteys."),
        (("geo-restricted","not available in your country","not available from your location"),"Video ei ole saatavilla tällä alueella."),
        (("http error 404","http error 410"),"Videota ei löytynyt. Tarkista linkki."),
        (("http error 401","members-only","only available to registered"),"Video edellyttää kirjautumista tai tilausta."),
        (("drm protected","drm-protected","protected by drm","drm protection"),"Suojattua videota ei voi tallentaa."),
        (("login required","logged-in","login is required","cookies are needed"),"Palvelu edellyttää kirjautumista."),
        (("unsupported url",),"Tarkista videolinkki. Palvelua tai tätä linkkityyppiä ei tueta."),
        (("http error 412","precondition failed"),"Palvelu hylkäsi pyynnön (412). Kokeile myöhemmin uudelleen."),
        (("forbidden",), "Palvelu esti pyynnön (403). Tarkista videon saatavuus selaimessa."),
        (("too many requests",), "Palvelu rajoittaa pyyntöjä. Odota ennen uutta yritystä."),
        (("private video","video is private","login required"), "Palvelu vaatii vahvistusta tai kirjautumisen. Tarkista käyttöoikeus selaimessa."),
        (("requested format","no video formats"), "Valittu laatu ei ole saatavilla. Vaihda muotoa tai enimmäislaatua."),
        (("disk full", "disk quota exceeded", "no space", "errno 28"), "Tila loppui. Vapauta tilaa myös väliaikaisille tiedostoille."),
        (("permission denied", "read-only"), "Tarkista tallennuskansion käyttöoikeudet."),
        (("timeout", "timed out", "network", "resolve", "unreachable"), "Verkkoyhteys katkesi. Tarkista yhteys ja yritä uudelleen."),
        (("encoder", "decoder", "codec"), "Koodekki ei ole käytettävissä. Kokeile MP4-muotoa tai nopeaa rajausta."),
        (("javascript runtime","challenge solving"), "Tarkista moottorin ja JavaScript-tuen päivitykset."),
        (("video unavailable", "removed"), "Videota ei ole saatavilla."),
        (("subtitle",), "Tekstityksen haku epäonnistui. Kokeile ilman tekstityksiä."),
    ]:
        if any(s in raw.lower() for s in tests):
            return explanation
    line = raw.strip().splitlines()[-1] if raw.strip() else "Käsittely epäonnistui."
    line = re.sub(r"(?i)https?://\S+", "…", line)
    return re.sub(r"(?i)(?:token|signature|authorization|key|password|cookie)\s*[:=]\s*\S+", "…", line)[:200]


def details(info):
    if info.get("entries") is not None:
        info = next((entry for entry in info["entries"] if entry),{}) or {}
    return info


def codec_name(value):
    name = str(value or "").lower().split(".")[0][:18]
    return {"avc1":"H.264","h264":"H.264","av01":"AV1","vp09":"VP9","hev1":"HEVC",
            "hvc1":"HEVC","mp4a":"AAC"}.get(name,name.upper() if name not in ("none","unknown") else "")


def source_info(info):
    tracks = [f for f in info.get("formats") or [info] if f.get("protocol")!="mhtml"]
    usable = [f for f in tracks if f.get("url") and not f.get("has_drm")]
    video = [f for f in usable if f.get("vcodec")!="none"]
    audio = [f for f in usable if f.get("acodec")!="none"]
    block = ""
    if info.get("has_drm") or (not usable and any(f.get("has_drm") for f in tracks)):
        block = "Suojattua sisältöä ei voi tallentaa."
    elif info.get("availability") in ("private","premium_only","subscriber_only","needs_auth"):
        block = "Sisältö edellyttää kirjautumista tai tilausta."
    elif info.get("is_live") or info.get("live_status") in ("is_live","is_upcoming"):
        block = "Suora lähetys ei ole vielä saatavilla tallenteena."
    groups = {}
    for f in video:
        h = int(f.get("height") or 0)
        tags = [codec_name(f.get("vcodec"))]
        if f.get("fps"):
            tags.append(f'{float(f["fps"]):g} fps')
        if f.get("dynamic_range") not in (None,"SDR"):
            tags.append(str(f["dynamic_range"])[:12])
        groups.setdefault(h,set()).add(" · ".join(filter(None,tags)))
    variants = [[str(h)+"p" if h else "Kuva",", ".join(sorted(filter(None,groups[h])))[:150] or "Koodekki ei tiedossa"]
                for h in sorted(groups,reverse=True)[:12]]
    names = {codec_name(f.get("acodec")) for f in audio}
    if names-{""}:
        variants.append(["Ääni",", ".join(sorted(names-{""}))[:100]])
    if video and not block:
        variants.append(["Rajaus","Aikaleimoilla. Palvelin voi siirtää koko tiedoston." if info.get("duration") else
                         "Kesto tuntematon. Aikavälin haku riippuu palvelimesta."])
    return dict(available=bool(video and not block),hasAudio=bool(names-{""}),audioOnly=bool(audio and not video and not block),
                height=max(groups,default=0),variants=variants,blocked=block)


def summary(info):
    info = details(info)
    data = inspect_video(info,0,False)
    data.update(author=str(info.get("uploader") or info.get("channel") or "")[:100],
                **source_info(info))
    thumbs = [info.get("thumbnail")]+[t.get("url") for t in reversed(info.get("thumbnails") or [])]
    tried = 0
    for url in dict.fromkeys(thumbs):
        if not url:
            continue
        if url.startswith("//"):
            url = "https:"+url
        if url.startswith("http://"):
            url = "https://"+url[7:]
        if not safe_image(url,external=True):
            continue
        try:
            data["cover"]=image(url)
            break
        except (ValueError,OSError,http.client.HTTPException) as exc:
            if getattr(exc,"code",None)==429:
                break
            tried += 1
            if tried>=2:
                break
    return data


def inspect_video(info, start, pictures=True):
    seconds = float(info.get("duration") or 0)
    formats = info.get("formats") or []
    rates = []
    for f in formats:
        if f.get("vcodec") == "none" or not f.get("height") or f.get("ext") not in ("mp4","webm"):
            continue
        size = f.get("filesize") or f.get("filesize_approx")
        rate = size * 8 / seconds / 1000 if size and seconds else f.get("tbr")
        if rate:
            rates.append([int(f["height"]),round(rate),f["ext"]])
    data = dict(title=str(info.get("title",""))[:160],duration=round(seconds*1000),rates=rates[:100])
    if not data["title"] or data["title"].lower().startswith(("https://","http://")):
        data["title"]="Video"
    if not seconds or not pictures:
        return data
    sheets = [f for f in formats if f.get("protocol") == "mhtml" and f.get("fragments") and f.get("columns") and f.get("rows")]
    for f in sorted(sheets,key=lambda x: abs((x.get("width") or 0)-160)):
        offset = 0
        for fragment in f["fragments"]:
            span = float(fragment.get("duration") or 0)
            if start / 1000 < offset+span and span:
                url = fragment.get("url","")
                if not safe_image(url):
                    break
                try:
                    data.update(image=image(url), columns=f["columns"],rows=f["rows"],
                                offset=round(offset*1000),span=round(span*1000),fps=f.get("fps") or f["columns"]*f["rows"]/span)
                    return data
                except Exception as exc:
                    if getattr(exc,"code",None)==429:
                        return data
                    break
            offset += span
    for f in reversed(info.get("thumbnails") or []):
        url = f.get("url","")
        if not safe_image(url):
            continue
        try:
            data.update(image=image(url),columns=1,rows=1,offset=0,span=round(seconds*1000),fps=0)
            break
        except Exception:
            break
    return data


def safe_image(url,external=False):
    try:
        host = web_host(url)
        if external:
            return True
        domains = ("ytimg.com","hdslb.com","biliimg.com","bilivideo.com","bilibili.tv","vimeocdn.com",
                   "dmcdn.net","ttvnw.net","jtvnw.net","twitchcdn.net","cdninstagram.com","fbcdn.net",
                   "tiktokcdn.com","tiktokcdn-us.com","tiktokcdn-eu.com","twimg.com","redd.it","redditmedia.com")
        return any(host==d or host.endswith("."+d) for d in domains)
    except ValueError:
        return False


class ThumbnailRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        public_host(web_host(newurl))
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def image(url):
    public_host(web_host(url))
    with urllib.request.build_opener(ThumbnailRedirect).open(urllib.request.Request(url,headers={"User-Agent":"Tube/4.3.1"}),timeout=5) as result:
        content = result.read(420001)
        if len(content)>420000 or not (content.startswith((b"\xff\xd8",b"\x89PNG\r\n\x1a\n")) or
                content.startswith(b"RIFF") and content[8:12]==b"WEBP"):
            raise ValueError()
        return base64.b64encode(content).decode()


def filters(fmt, width=540, fps=12):
    if fmt == "jpg":
        return ["-frames:v","1","-q:v","2"]
    if width not in (320,540,720) or fps not in (8,12,16):
        raise ValueError("Tarkista GIF-asetukset.")
    chain = f"fps={fps},scale='min({width},iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a"
    return ["-filter_complex_threads","1","-filter_complex",chain,"-loop","0"]


def join_args(files, target):
    listing = target.parent / "parts.txt"
    listing.write_text("".join(f"file '{i}/{file.name}'\n" for i,file in enumerate(files)),encoding="utf-8")
    return ["-f","concat","-safe","1","-i",str(listing),"-c","copy",str(target)]


def join_video(ff,files,target,command,job):
    # A concat demuxer cannot safely mix e.g. 90 kHz and 12 kHz tracks.
    info = [media.probe(ff,f,command) for f in files]
    expected = sum(item[0] for item in info)
    counts = {len(item[2]) for item in info}
    if not job.get("mute") and len(counts)>1:
        raise media.TimingError("Koosteen osissa on eri määrä ääniraitoja.")
    signatures = {(v.split("Video: ")[-1],tuple(a)) for _,v,a,_ in info}
    if len(signatures)==1 and len(counts)==1:
        try:
            command(ff+join_args(files,target))
            media.audit(ff,target,command,expected,len(info[0][2]))
            return
        except RuntimeError:
            pass
    if job.get("codec")=="hdr" or (not job.get("mute") and max(counts)>1):
        raise RuntimeError("Koosteen raidat eivät sovi yhteen. Tallenna välit erikseen.")
    size = re.search(r"(\d{2,5})x(\d{2,5})",info[0][1])
    if not size:
        raise RuntimeError("Koosteen kuvakokoa ei tunnistettu.")
    w,h = (int(x)+(int(x)%2) for x in size.groups())
    audio = int(not job.get("mute") and 1 in counts)
    args = ff+["-filter_complex_threads","1"]
    filters,labels = [],[]
    for i,f in enumerate(files):
        args += media.inputs(f)
        filters.append(f"[{i}:V:0]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                       f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
        if audio:
            filters.append(f"[{i}:a:0]aresample=48000,asetpts=PTS-STARTPTS[a{i}]")
            labels.append(f"[a{i}]")
    filters.append("".join(labels)+f"concat=n={len(files)}:v=1:a={audio}[v]"+("[a]" if audio else ""))
    args += ["-filter_complex",";".join(filters),"-map","[v]"]
    if audio:
        args += ["-map","[a]","-c:a","aac","-b:a","192k"]
    command(args+cut_flags(job)[:-2]+["-fps_mode","vfr",str(target)])
    media.timeline(ff,target,command).verify(expected,audio)


def execute(job, tools, out, control, work):
    work.mkdir(parents=True,exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(Path(p).parent) for p in tools.values()] + [env.get("PATH","")])
    ffmpeg = tools["ffmpeg"]
    if MOBILE:
        base = [os.environ["TUBE_BIN"]+"/libpython.so", str(tools["yt-dlp"]), "--ffmpeg-location",ffmpeg,
                "--js-runtimes","quickjs:"+str(tools["quickjs"])]
    else:
        base = [tools["yt-dlp"], "--ffmpeg-location", str(Path(ffmpeg).parent),
                "--js-runtimes","deno:"+tools["deno"]]
    if job.get("format")=="update" and not MOBILE:
        if not (WINDOWS and BUNDLED):
            raise RuntimeError("Päivitä yt-dlp samalla tavalla kuin asensit sen.")
        try:
            subprocess.run([tools["yt-dlp"],"--ignore-config","-U"],check=True,
                           timeout=120,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            version = subprocess.check_output([tools["yt-dlp"],"--ignore-config","--version"],timeout=20,text=True)
        except subprocess.SubprocessError as exc:
            raise RuntimeError("Moottorin päivitys ei onnistunut. Tarkista verkkoyhteys.") from exc
        return version.strip()
    def check():
        if control:
            raise Interrupted(control[0])
    def command(cmd, capture=False, trace=False, feed=None):
        if cmd[:len(base)]!=base:
            return run(cmd,capture,trace,feed)
        with requests.hold(check) as (start,limited):
            previous = requests.recent()
            if capture and previous:
                return previous
            start()
            fresh = "--check-formats" in cmd
            cached = previous and not fresh and "--load-info-json" not in cmd
            snapshot = work/".source.json"
            if cached:
                # Select again for the actual quality/codec and avoid yt-dlp's
                # implicit webpage retry when processing an expired snapshot.
                for field in ("webpage_url","original_url","requested_downloads","requested_formats","url"):
                    previous.pop(field,None)
                private_write(snapshot,json.dumps(previous).encode())
                cmd = cmd[:-1]+["--load-info-json",str(snapshot)]
            if requests.youtube:
                cmd = base+PACE+cmd[len(base):]
            try:
                result = run(cmd,capture,trace,feed,limited)
                if capture:
                    requests.remember(result)
                return result
            except DownloadError:
                if cached:
                    requests.cache.unlink(missing_ok=True)
                raise
            finally:
                if cached:
                    snapshot.unlink(missing_ok=True)

    def run(cmd, capture=False, trace=False, feed=None, limited=None):
        check()
        proc = subprocess.Popen(cmd, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env,
            start_new_session=not WINDOWS, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
        finished = threading.Event()
        def watch():
            while not finished.wait(.15):
                if control:
                    stop(proc)
                    return
        threading.Thread(target=watch,daemon=True).start()
        diagnostics = []
        last = 0
        output = None
        lines = []
        try:
            for line in proc.stdout:
                if feed: feed(line)
                if trace and len(lines)<128 and (
                        re.match(r"^\s*(Duration:|Output #0|Stream #0:|Stream mapping:|#tb|0,)",line)
                        or re.search(r"timestamps are unset|monoton|invalid dts|corrupt input",line,re.I)):
                    lines.append(line[:1200])
                if line.startswith("TUBE_AUDIO="):
                    for value in line[11:].split("|"):
                        try:
                            parsed = json.loads(value)
                        except ValueError:
                            continue
                        codecs = parsed if isinstance(parsed,list) else [parsed]
                        if any(codec_name(c) for c in codecs if c not in ("NA","unknown")):
                            job["expectAudio"] = True
                    continue
                if capture and line.startswith("{"):
                    output = json.loads(line)
                    continue
                if limited and not line.startswith(("{","[download] Destination:","[info]")) and LIMIT.search(line):
                    limited(line)
                if line.strip() and (not diagnostics or re.search(
                        r"error|failed|invalid|unknown |not found|no space|server returned|forbidden|denied|timed out|sign in|drm|too many requests|HTTP [45]|video is private|unavailable|quota exceeded|login required|log in|not available|corrupt|unauthorized",line,re.I)):
                    diagnostics.append(line.strip()[:1000])
                    diagnostics = diagnostics[-16:]
                progress = re.search(r"\[download\]\s+([\d.]+)%",line)
                if progress and time.monotonic()-last >= .4:
                    last = time.monotonic()
                    report("running",line[10:].strip()[:100],int(float(progress[1])))
                elif line.startswith(("[Merger]","[ExtractAudio]","[VideoRemuxer]")):
                    report("running","Viimeistellään…")
            code = proc.wait()
        finally:
            finished.set()
            stop(proc)
            proc.wait()
            proc.stdout.close()
        check()
        if code or (capture and not output):
            raise download_error(diagnostics)
        return "".join(lines) if trace else output

    ff = [ffmpeg,"-nostdin","-loglevel","error","-y"]
    mode = job.get("policy","auto")
    fmt = job["format"]
    def accelerate(source,video,codec):
        if not MOBILE:
            return
        target = work/"accelerated.mp4"
        ready = work/"hw.done"
        ready.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        try:
            clock = media.timeline(ff,source,command)
        except RuntimeError:
            return
        if not clock.frames or clock.constant_until<float('inf') or clock.step<=0 or abs(clock.tracks[0][1])>.001:
            return
        report("running","Kokeillaan laitteistokiihdytystä…",hardware=codec,file=str(source),rate=1/clock.step)
        while not ready.exists():
            check()
            time.sleep(.15)
        if ready.read_text() in ("GPU","CPU") and target.is_file():
            return target,ready.read_text()

    def finish(source,target,repair=False):
        result = media.finish(source,target,mode,ff,command,report,repair,
            mute=not repair and job.get("mute",False),caps=job.get("caps"),
            codec=job.get("codec","source"),hardware=job.get("hardware",True),
            accelerate=accelerate if MOBILE else None,stats=job)
        return result

    if fmt=="repair":
        if MOBILE:
            source = work / "input.media"
        else:
            marker = work/"selection"
            if not marker.exists():
                try:
                    import tkinter
                    from tkinter import filedialog
                except ImportError as exc:
                    raise RuntimeError("Videon valinta vaatii Pythonin Tk-tuen.") from exc
                root = tkinter.Tk()
                root.withdraw()
                root.attributes("-topmost", True)
                try:
                    chosen = filedialog.askopenfilename(parent=root,title="Valitse video",
                        filetypes=[("Video","*.mp4 *.mkv *.mov *.webm *.m4v *.avi *.3gp"),("Kaikki","*")])
                finally:
                    root.destroy()
                if not chosen:
                    raise Interrupted("cancel")
                marker.write_text(chosen,encoding="utf-8")
            source = Path(marker.read_text(encoding="utf-8"))
        if not source.is_file():
            raise ValueError("Valitse tiedosto uudelleen.")
        name = "Tube-" + job["id"][:8] if MOBILE else source.stem[:48]
        target = work/"final"/(name+"-korjattu.mp4")
        result = finish(source,target,True)
        check()
        if MOBILE:
            return result
        out.mkdir(exist_ok=True,parents=True)
        return publish(result,out)
    pieces = job.get("pieces") or [dict(start=job["start"], end=job["end"])]
    if not 1 <= len(pieces) <= 16 or len(pieces)>1 and fmt not in ("mp4","mkv","mp3","m4a","opus"):
        raise ValueError("Tarkista rajaukset.")
    address(job,True)
    requests = Requests(work.parent,job)
    arguments(job,work)
    if fmt == "preview":
        lookup = job.get("lookup")
        report("running","Tarkistetaan linkkiä…" if lookup else "Haetaan aikajanaa…")
        info = command(base+["--ignore-config","--no-playlist","--playlist-items","1","--skip-download","--dump-single-json",
            "--socket-timeout","8" if lookup else "15","--retries","0","--extractor-retries","0","--fragment-retries","0",
            arguments(job,work)[-1]],True)
        info = details(info)
        if lookup:
            check()
            return dict(summary(info),lookup=lookup)
        metadata = source_info(info)
        if metadata["blocked"]:
            raise ValueError(metadata["blocked"])
        data = inspect_video(info,job["start"],not job.get("play"))
        data.update(metadata)
        if job.get("play") or job.get("link") and not data["duration"]:
            start = job["start"]
            if 0 < data["duration"]-start < 250:
                start = min(start,max(0,data["duration"]-6000))
            end = min(start+6000,data["duration"] or start+6000)
            if end<=start:
                raise ValueError("Valitse aikaisempi aloituskohta.")
            report("running","Valmistellaan esikatselua…")
            quality = min((int(f["height"]) for f in info.get("formats") or []
                if f.get("height") and f.get("vcodec")!="none" and f.get("protocol")!="mhtml"),default=360)
            limit = next((h for h in (360,480,720,1080,1440,2160,4320) if h>=quality),4320)
            spec = dict(job,format="mp4",quality=limit,mute=True,exact=True,start=start,end=end,policy="auto",codec="source",smart=False)
            command(base+arguments(spec,work))
            clip = next(work.glob("*.mp4"),None)
            if not clip:
                raise RuntimeError("Esikatselua ei saatu.")
            length,video,_,_ = media.probe(ff,clip,command)
            fps = re.search(r"([\d.]+) fps",video)
            sample = work/"preview.mp4"
            command(ff+media.inputs(clip)+["-map","0:V:0","-t","6","-vf","scale=480:-2","-c:v","libx264",
                "-pix_fmt","yuv420p","-preset","veryfast","-b:v","520k","-maxrate","620k","-bufsize","620k",
                "-g","12","-movflags","+faststart",str(sample)])
            if sample.stat().st_size>690000:
                raise RuntimeError("Esikatselu on liian suuri.")
            data.pop("image",None)
            if not data["duration"]:
                data["windowOnly"] = True
                data["duration"] = start + round(length*1000)
            frames = sorted(media.timeline(ff,sample,command,True).times)
            if not frames:
                raise RuntimeError("Esikatselussa ei ole kuvia.")
            data.update(times=frames,clip=base64.b64encode(sample.read_bytes()).decode(),origin=start,
                        rate=float(fps[1]) if fps else 30)

        check()
        return data
    local = bool(job.get("localCut") and fmt in ("mp4","mkv") and job.get("exact") and
                 (job["start"] or job["end"]!=-1))
    smart = not local and job.get("smart") and fmt in ("mp4","mkv") and job.get("exact") and (job["start"] or job["end"]!=-1)
    if smart:
        if job.get("codec","source")!="source":
            raise ValueError("Valitse alkuperäinen koodekki älyleikkaukseen.")
        job["copied"] = 0
    def window_source(folder,a,b,anchor=False):
        folder.mkdir(exist_ok=True)
        left,right = max(0,a-4000), -1 if b<0 else min(359999999,b+4000)
        if anchor:
            left = 0
        if not left and right < 0:
            raise RuntimeError("Rajaus vaatii koko lähteen. Vahvista lataus erikseen.")
        spec = dict(job,format="mp4",start=left,end=right,exact=False,meta=False,subs=False,window=True)
        window = arguments(spec,folder)
        window[window.index("-o")+1] = str(folder).replace("%","%%")+os.sep+"range.%(ext)s"
        for old in folder.iterdir():
            if old.is_file():
                old.unlink()
        command(base+window)
        path = folder/"range.mp4"
        if not path.is_file():
            raise RuntimeError("Ajallista hakua ei tueta.")
        try:
            return media.normalize(ff,path,folder/"local.mp4",command,left,a,b,job.get("mute"))
        except media.NeedOrigin:
            if anchor or left>30000 or b<0:
                raise
            report("running","Tarkistetaan leikkeen alku videon alusta…")
            return window_source(folder,a,b,True)

    def full_source():
        folder = work/"source"
        folder.mkdir(exist_ok=True)
        report("running","Haetaan koko lähde väliaikaisesti…")
        spec = dict(job,format="mkv",start=0,end=-1,exact=False,subs=False,meta=False,smart=False,checkTracks=not job.get("link"))
        opts = arguments(spec,folder)
        opts[opts.index("-o")+1] = str(folder).replace("%","%%")+os.sep+"source.%(ext)s"
        # Let the native downloader fetch the tracks without a remote FFmpeg seek.
        pos = opts.index("--remux-video")
        opts[pos:pos+2] = ["--downloader","native","--fixup","detect_or_warn"]
        command(base+opts)
        source = next((p for p in folder.iterdir() if p.stem=="source" and p.suffix.lower() in
                       (".mp4",".webm",".mkv",".mov",".m4v",".ts") and p.stat().st_size),None)
        if not source:
            raise RuntimeError("Lähdetiedostoa ei saatu. Tarkista linkki ja laatu.")
        return source

    def render(source,target,start,end):
        report("running","Rajataan ladattua videota laitteella…")
        cmd = ff+["-ss",str(start/1000)]+media.inputs(source)
        if end!=-1:
            cmd += ["-t",str((end-start)/1000)]
        cmd += ["-map","0:V:0"] + ([] if job.get("mute") else ["-map","0:a:0?"])
        command(cmd+cut_flags(job)+["-c:a","aac","-b:a","192k","-map_chapters","-1",str(target)])
        length,_,_,_ = media.probe(ff,target,command)
        if not length or (end!=-1 and abs(length-(end-start)/1000)>.35):
            raise RuntimeError("Leike jäi vajaaksi. Tarkista alku ja loppu.")
        job["rendered"] = True

    source = None
    rendered = set()
    files = []
    for i, piece in enumerate(pieces):
        check()
        a,b = piece["start"],piece["end"]
        if fmt == "jpg":
            if a>=359999999:
                raise ValueError("Valitse kuvalle aikaisempi ajankohta.")
            b = min(a+1500,359999999)
        if fmt == "gif" and not 100 <= b-a <= 30000:
            raise ValueError("GIF-leikkeen sallittu kesto on 0,1–30 s.")
        sub = work / str(i)
        sub.mkdir(exist_ok=True)
        piece_job = dict(job,start=a,end=b,exact=job.get("exact") or fmt in ("gif","jpg"))
        args = arguments(piece_job,sub)
        report("running",f"Osa {i+1} / {len(pieces)}" if len(pieces)>1 else ("Rajataan…" if a or b>=0 else "Haetaan…"))
        ext = "mp4" if fmt in ("gif","jpg") else fmt
        if len(pieces)>1:
            args[args.index("-o")+1] = str(sub).replace("%","%%") + os.sep + "part.%(ext)s"
        stem = "part" if len(pieces)>1 else job["key"]+f" [{a}-{b if b>=0 else ''}]"
        cutfile = sub/(stem+"."+fmt)
        ready = sub/"ready"
        if ready.is_file():
            marker = ready.read_text(encoding="utf-8")
            if marker == "audio":
                job["expectAudio"] = True
            if cutfile.is_file() and cutfile.stat().st_size:
                files.append(cutfile)
                continue
        def completed(file):
            files.append(file)
            ready.write_text("audio" if job.get("expectAudio") else "done",encoding="utf-8")
        if local:
            if source is None:
                source = full_source()
            render(source,cutfile,a,b)
            completed(cutfile)
            continue
        if smart:
            report("running","Haetaan leikkeen ympäriltä enintään 4 s lisäaikaa…")
            try:
                file,offset = window_source(sub/"window",a,b)
                job["copied"] += media.cut(ff,file,cutfile,a-offset,-1 if b<0 else b-offset,command,report)
                completed(cutfile)
                continue
            except RuntimeError as err:
                if any(k in str(err) for k in ("kirjautum","esti pyynnön","Tila loppui","rajoittaa","Suojattua")):
                    raise
                report("running","Yritetään tarkkaa rajausta suoraan valitulta väliltä…")
        if not ready.exists():
            for previous in sub.iterdir():
                if previous.is_file() and (a or b>=0 or not previous.stat().st_size):
                    previous.unlink()
            try:
                try:
                    command(base+args)
                except DownloadError as first:
                    if job.get("link") or "(403)" not in str(first) or "--check-formats" in args:
                        raise
                    check()
                    report("running","Tarkistetaan saatavilla olevat raidat uudelleen…")
                    for old in sub.iterdir():
                        if old.is_file():
                            old.unlink()
                    retry = arguments(dict(piece_job,checkTracks=True),sub)
                    retry[retry.index("-o")+1] = args[args.index("-o")+1]
                    command(base+retry)
            except DownloadError as err:
                if not (err.retry and fmt in ("mp4","mkv") and job.get("exact") and (a or b>=0)):
                    raise
                check()
                report("running","Suora rajaus epäonnistui. Haetaan aikaväli uudelleen…")
                try:
                    file,offset = window_source(sub/"window",a,b)
                    render(file,cutfile,a-offset,-1 if b<0 else b-offset)
                    rendered.add(i)
                except RuntimeError as second:
                    raise RuntimeError(f"Rajaus epäonnistui. {err} Uusintayritys: {second}") from second
                completed(cutfile)
                continue
        candidates = [p for p in sub.glob("*."+ext) if p.is_file() and p.stat().st_size>0]
        if not candidates:
            raise RuntimeError("Tiedostoa ei muodostunut. Tarkista ajat ja valittu laatu.")
        # Do not publish one of the separate streams left by an interrupted merge.
        final = [p for p in candidates if not re.search(r"\.f[\w-]+$",p.stem)]
        if len(final)!=1:
            raise RuntimeError("Valmista tiedostoa ei voitu tunnistaa. Yritä latausta uudelleen.")
        completed(final[0])
    if fmt in ("mp4","mkv") and job.get("exact"):
        # Check each requested interval before concatenation. Two bad edges can
        # otherwise cancel out in the total duration of a compilation.
        for i,piece in enumerate(pieces):
            check()
            a,b = piece["start"],piece["end"]
            if not a and b<0:
                continue
            need_audio = not job.get("mute") and job.get("expectAudio")
            try:
                clock = media.timeline(ff,files[i],command)
                if job.get("mute"):
                    clock.tracks = {0:clock.tracks[0]} if 0 in clock.tracks else {}
                elif len(clock.tracks)>1:
                    need_audio = True
                media.check_clip(clock,a,b,need_audio)
            except media.TimingError as mismatch:
                if local or i in rendered:
                    raise
                report("running","Tarkistetaan rajaus uudelleen…")
                try:
                    # Use one input clock for both streams, retaining their original
                    # relative timing. Never stretch sound or invent missing audio.
                    file,offset = window_source(work/str(i)/"sync",a,b)
                    retry = work/str(i)/"sync"/("aligned."+fmt)
                    render(file,retry,a-offset,-1 if b<0 else b-offset)
                    second = media.timeline(ff,retry,command)
                    media.check_clip(second,a,b,need_audio)
                    retry.replace(files[i])
                    job["resynced"] = True
                except RuntimeError as err:
                    raise RuntimeError(f"{mismatch} Uusi rajaus epäonnistui. {err}") from err
    result = files[0]
    if len(files)>1:
        report("running","Yhdistetään…")
        result = work / (job["key"]+"-kooste."+fmt)
        if fmt in ("mp4","mkv"):
            join_video(ff,files,result,command,job)
        else:
            command(ff+join_args(files,result))
    elif fmt in ("gif","jpg"):
        report("running","Muunnetaan…")
        result = work / (files[0].stem+"."+fmt)
        command(ff+media.inputs(files[0])+["-an"]+filters(fmt,job.get("width",540),job.get("fps",12))+[str(result)])
    check()
    if not result.stat().st_size:
        raise RuntimeError("Tyhjä tulos. Tarkista ajoitus.")
    if fmt in ("mp4","mkv"):
        result = finish(result,work/"final"/result.name)
        check()
    else:
        stream = "0:a:0" if fmt in ("mp3","m4a","opus") else "0:V:0"
        command(ff+["-xerror","-protocol_whitelist","file","-i",str(result),"-map",stream,"-f","null","-"])
    if job.get("verify"):
        command(ff+["-xerror"]+media.inputs(result)+["-map","0:v:0","-frames:v","5","-f","null","-"])
        frame=work/"verify.jpg"
        command(ff+media.inputs(result)+["-frames:v","1",str(frame)])
        if not frame.is_file() or frame.stat().st_size<100:
            raise RuntimeError("Videota ei voitu avata.")
        return "verified"
    if MOBILE:
        return result
    out.mkdir(parents=True,exist_ok=True)
    return publish(result,out)


def main():
    try:
        run_job()
    except Exception as exc:
        report("error",diagnosis(str(exc)))


def run_job():
    if WINDOWS:
        import msvcrt
        for stream in (sys.stdin,sys.stdout):
            msvcrt.setmode(stream.fileno(),os.O_BINARY)
    stream = os.fdopen(os.dup(0),"rb",buffering=0)
    job = json.loads(stream.readline()) if MOBILE else read(stream)
    if not job:
        return
    config = Path.home()/".fi.tube.app"
    base = Path.cwd() if MOBILE else config / "work"
    if not MOBILE and job.get("version"):
        with urllib.request.urlopen("https://raw.githubusercontent.com/joonaduuniagentti-lgtm/Tube/main/ui/manifest.json",timeout=10) as response:
            version = json.load(response)["version"]
        return report("done","",version=version)
    if not MOBILE and job.get("default"):
        (config/"folder").unlink(missing_ok=True)
        return report("done","")
    identifier = str(uuid.UUID(job["id"])) if "id" in job else str(uuid.uuid4())
    work = base / identifier
    if job.get("discard"):
        shutil.rmtree(work,ignore_errors=True)
        return report("cancel","Peruttu")
    if not MOBILE and job.get("choose"):
        try:
            import tkinter
            from tkinter import filedialog
        except ImportError:
            return report("error","Asenna Pythonin Tk-tuki ensin.")
        root = tkinter.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost",True)
            path = filedialog.askdirectory(mustexist=True,parent=root)
        finally:
            root.destroy()
        if path:
            config.mkdir(mode=0o700,parents=True,exist_ok=True)
            (config/"folder").write_text(path,encoding="utf-8")
        return report("done",path)
    control = []
    def listen():
        try:
            msg = json.loads(stream.readline()) if MOBILE else read(stream)
            control.append("paused" if msg and msg.get("pause") else "cancel")
        except Exception:
            control.append("cancel")
    threading.Thread(target=listen,daemon=True).start()
    try:
        if MOBILE:
            bin_dir = Path(os.environ["TUBE_BIN"])
            tools = {"ffmpeg":bin_dir/"libffmpeg.so","quickjs":bin_dir/"libqjs.so","yt-dlp":os.environ["TUBE_YT"]}
            out = None
        else:
            if BUNDLED:
                paths = json.loads((ROOT/"tools.json").read_text(encoding="utf-8"))
                tools = {name:str(ROOT.parent / "tools" / path) for name,path in paths.items()}
            else:
                tools = json.loads((config/"paths.json").read_text(encoding="utf-8"))
            out = Path.home()/"Downloads"/"Tube"
            if (config/"folder").exists():
                out = Path((config/"folder").read_text(encoding="utf-8"))
        result = execute(job,tools,out,control,work)
        if job.get("format")=="update":
            report("done","Moottori · "+result,100)
        elif result == "verified":
            report("done","Testi onnistui. Kuvavirta ladattiin ja avattiin.",100)
        elif isinstance(result,dict):
            report("done","Valmis",100,preview=result)
        else:
            checked = job["format"] in ("mp4","mkv","repair")
            notes = []
            if "copied" in job and not job.get("resynced"):
                notes.append(str(job["copied"])+" kuvaa kopioitu" if job["copied"] else "Tarkka leikkaus")
            if job.get("rendered"):
                notes.append("Rajattu laitteella")
            if job.get("engine"):
                notes.append(job["engine"])
            report("done",result.name,100,path=str(result),checked=checked,notes=" · ".join(notes))
    except Interrupted as e:
        report(str(e),"Tauolla" if str(e)=="paused" else "Peruttu")
    except Exception as e:
        report("error",diagnosis(str(e)))
    finally:
        if not MOBILE and "paused" not in control:
            shutil.rmtree(work,ignore_errors=True)


if __name__ == "__main__":
    main()
