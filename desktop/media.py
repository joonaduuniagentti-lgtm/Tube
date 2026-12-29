import heapq
import re
import struct

POLICIES = ("auto","quality","compatible")
ENCODE = ["-c:v","libx264","-preset","veryfast","-crf","17","-pix_fmt","yuv420p",
          "-bf","0","-force_key_frames","expr:gte(t,n_forced*1.9)",
          "-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2"]


def order(mode):
    if mode not in POLICIES:
        raise ValueError("Tarkista tallennustapa.")
    return "height,width,quality,fps,hdr,vcodec,br" if mode=="quality" else "height,width,+codec:avc:m4a,quality,fps,br"


def layout(path):
    size = path.stat().st_size
    positions = {}
    with path.open("rb") as stream:
        while stream.tell() < size:
            offset = stream.tell()
            hdr = stream.read(8)
            if len(hdr)!=8:
                return False
            length, box = struct.unpack(">I4s",hdr)
            if length==1:
                raw = stream.read(8)
                if len(raw)!=8:
                    return False
                length, = struct.unpack(">Q",raw)
            elif length==0:
                length = size-offset
            if length < stream.tell()-offset or length > size-offset:
                return False
            positions.setdefault(box,offset)
            stream.seek(offset+length)
    return b"moov" in positions and b"mdat" in positions and positions[b"moov"] < positions[b"mdat"]


def inputs(path):
    return ["-protocol_whitelist","file","-format_whitelist","mov,matroska,webm,avi,mpegts,mpeg,flv,asf,ogg",
            "-i",str(path)]


def probe(ff, path, command, full=False):
    args = ff+["-loglevel","info","-nostats"]+inputs(path)+["-map","0:V:0","-map","0:a?","-c","copy"]
    if not full:
        args += ["-t","0"]
    log = command(args+["-f","null","-"],trace=True)
    meta = re.split(r"(?m)^\s*(?:Output #\d+|Stream mapping:)",log,1)[0]
    duration = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)",meta)
    seconds = (int(duration[1])*3600+int(duration[2])*60+float(duration[3])) if duration else 0
    video = next((line for line in meta.splitlines() if "Stream #0:" in line and "Video:" in line
                  and "attached pic" not in line), "")
    if not video:
        raise RuntimeError("Videoraitaa ei löytynyt.")
    audio = re.findall(r"Stream #0:.*?Audio:\s*(\w+)",meta)
    bad = re.search(r"non[- ]?monoton|invalid dts|corrupt input|invalid, non|timestamps are unset",log,re.I)
    return seconds,video,audio,bool(bad)


def check_seek(ff, path, seconds, command):
    for fraction in (.12,.51,.86):
        target = max(0,min(seconds*fraction,seconds-.18))
        log = command(ff+["-copyts","-ss",f"{target:.5f}"]+inputs(path)+
                      ["-map","0:V:0","-frames:v","1","-threads","1","-f","framecrc","-"],trace=True)
        timebase = re.search(r"#tb 0:\s*(\d+)/(\d+)",log)
        frame = re.search(r"^0,\s*-?\d+,\s*(-?\d+),",log,re.M)
        if not timebase or not frame:
            raise RuntimeError("Kelaustestissä ei löytynyt kuvaa.")
        tick = int(timebase[1])/int(timebase[2])
        if abs(int(frame[1])*tick-target)>max(.35,tick*2):
            raise RuntimeError("Kelaustesti palautti väärän aikaleiman.")


def encoders(codec,hardware,desktop):
    if hardware and desktop:
        for api in ("nvenc","qsv","videotoolbox","amf"):
            options = {"nvenc":["-cq","18"],"qsv":["-global_quality","18"],
                       "videotoolbox":["-q:v","75","-allow_sw","0"],
                       "amf":["-qp_i","18","-qp_p","19"]}[api]
            yield api, ["-c:v",codec+"_"+api,*options,"-force_key_frames","expr:gte(t,n_forced*1.9)"]
    if codec=="h264":
        yield "CPU", ENCODE
    else:
        flags = ["-c:v","libx265","-preset","fast","-crf","20"] if codec=="hevc" else [
                 "-c:v","libaom-av1","-cpu-used","7","-crf","23","-b:v","0","-row-mt","1"]
        yield "CPU",flags+["-force_key_frames","expr:gte(t,n_forced*1.9)","-pix_fmt","yuv420p"]


def adapt(video,caps):
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b",video)
    rate = re.search(r"([\d.]+) fps",video)
    stream = re.search(r"Video: (av1|hevc|vp9) ",video)
    if not (caps and size and rate and stream):
        return False
    fps = float(rate[1])
    if fps>60.1 or "10le" in video or "12le" in video:
        return False
    h = max(min(int(size[1]),int(size[2])),round(max(int(size[1]),int(size[2]))*9/16))
    tag = "60" if fps>30.1 else "30"
    return caps.get(stream[1]+tag,0)<h<=caps.get("h264"+tag,0)


class NeedOrigin(RuntimeError):
    pass


class TimingError(RuntimeError):
    pass


def finish(source, output, mode, ff, command, report, repair=False, codec="source", hardware=True,
           accelerate=None, stats=None, mute=False, caps=None):
    if mode not in POLICIES or output.suffix not in (".mp4",".mkv") or codec not in ("source","hdr","av1","hevc"):
        raise ValueError("Tarkista tiedostomuoto.")
    report("running","Tarkistetaan videoraitaa…")
    duration,video,audio,_ = probe(ff,source,command)
    if not mute and not repair and stats and stats.get("expectAudio") and not audio:
        raise TimingError("Lähteessä ilmoitettua ääniraitaa ei saatu.")
    if mute:
        if audio:
            video_clock = timeline(ff,source,command)
            _,first,last = video_clock.tracks[0]
            if first is None:
                raise TimingError("Videosta puuttuu kuvia.")
            duration = last-first
        audio = []
    compatible = mode=="compatible"
    if compatible and codec!="source":
        raise ValueError("Valinta ”Paras yhteensopivuus” käyttää H.264-kuvaa.")
    hdr = re.search("smpte2084|arib-std-b67",video)
    if mode=="auto" and codec=="source" and not hdr and adapt(video,caps):
        compatible = True
        report("running","Sovitetaan kuva laitteen H.264-tukeen…")
    if codec=="hdr" and not hdr:
        raise RuntimeError("HDR-raitaa ei löytynyt tällä tarkkuudella.")
    wanted = "h264" if compatible else codec if codec in ("av1","hevc") else None
    convert = wanted and ("Video: "+wanted+" " not in video or
                          (compatible and (repair or not re.search(r"\byuv420p\b",video))))
    output.parent.mkdir(exist_ok=True,parents=True)
    if output.resolve()==source.resolve():
        raise ValueError("Valitse uusi tiedosto.")
    def choices():
        if not convert:
            yield "copy",["-c:v","copy"],None
        if not wanted or (not convert and not compatible):
            return
        if hdr:
            raise RuntimeError("Säilytä HDR valitsemalla alkuperäinen koodekki.")
        if hardware and accelerate:
            accelerated = accelerate(source,video,wanted)
            if accelerated:
                yield ("MediaCodec" if accelerated[1]=="GPU" else "MediaCodec · CPU"),["-c:v","copy"],accelerated[0]
        for name,flags in encoders(wanted,hardware,accelerate is None):
            yield name,flags,None
    error = None
    for name,flags,other in choices():
        report("running","Päivitetään indeksi…" if name=="copy" else "Muunnetaan · "+name)
        cmd = ff+["-fflags","+genpts"]+inputs(source)
        if other:
            cmd += inputs(other)
        cmd += ["-map","1:V:0" if other else "0:V:0",*([] if mute else ["-map","0:a?"]),"-map","0:s?",
                "-map_metadata","0","-map_chapters","0"]+flags
        if compatible and any(c!="aac" for c in audio):
            cmd += ["-c:a","aac","-b:a","192k","-ac","2"]
        else:
            cmd += ["-c:a","copy"]
        if repair and output.suffix==".mp4":
            subs = command(ff+["-loglevel","info"]+inputs(source)+["-map","0:V:0","-t","0","-c","copy","-f","null","-"],trace=True)
            if re.search(r"Subtitle: (?:hdmv_pgs_subtitle|dvd_subtitle|dvb_subtitle|xsub)",subs):
                output = output.with_suffix(".mkv")
        if output.suffix==".mp4":
            cmd += ["-movflags","+faststart","-c:s","mov_text" if repair else "copy"]
            if wanted=="hevc":
                cmd += ["-tag:v","hvc1"]
        else:
            cmd += ["-c:s","copy"]
        try:
            command(cmd+[str(output)])
            report("running","Tarkistetaan tiedostoa…")
            seconds,v,a,bad = probe(ff,output,command,True)
            if seconds<=0 or bad or len(a)!=len(audio):
                raise RuntimeError("Videon aikaleimat tai ääniraidat eivät täsmää.")
            if duration and abs(seconds-duration)>max(1,duration*.002):
                raise RuntimeError("Videon kesto muuttui odottamatta.")
            if (wanted and "Video: "+wanted+" " not in v) or (compatible and any(c!="aac" for c in a)):
                raise RuntimeError("Videon muoto ei vastaa valintaa.")
            if codec=="hdr" and hdr[0] not in v:
                raise RuntimeError("HDR-tiedot eivät säilyneet.")
            if output.suffix==".mp4" and not layout(output):
                raise RuntimeError("MP4-indeksi ei ole tiedoston alussa.")
            audit(ff,output,command,seconds,len(a))
            if stats is not None:
                stats["engine"] = v.split("Video: ")[1].split()[0].upper() + ("" if name=="copy" else " · "+name)
            return output
        except RuntimeError as err:
            error = err
    if error is not None:
        raise error
    raise RuntimeError("Videota ei voitu viimeistellä.")


class Timeline:
    def __init__(self,collect=False):
        self.times = [] if collect else None
        self.tracks = {}
        self.keys = []
        self.frames = 0
        self.step = self.delay = self.gap = 0
        self.constant_until = float('inf')
        self.pending = {}
        self.ends = {}
        self.last_pts = {}

    def _emit(self,i):
        t,duration = heapq.heappop(self.pending[i])
        if i in self.ends:
            # Packet order is decode order. A held video frame may span a
            # variable interval, whereas missing audio packets indicate a gap.
            if i:
                self.gap = max(self.gap,t-self.ends[i])
            else:
                diff = t-self.last_pts[i]
                if not self.step and 0 < diff < 1:
                    self.step = diff
                if abs(diff-self.step)>=1e-6:
                    self.constant_until = min(self.constant_until,self.last_pts[i]+self.step)
        self.last_pts[i] = t
        self.ends[i] = max(t+duration,self.ends.get(i,t))

    def feed(self,line):
        match = re.match(r"#tb (\d+): (\d+)/(\d+)",line)
        if match:
            self.tracks[int(match[1])] = [int(match[2])/int(match[3]),None,None]
        if not line[:1].isdigit() or "," not in line:
            return
        try:
            i,dts,pts,length = map(int,line.split(",",4)[:4])
        except ValueError as exc:
            raise TimingError("Mediasta puuttuu luettava aikaleima.") from exc
        track = self.tracks[i]
        t = pts*track[0]
        if track[1] is None:
            track[1] = t
            track[2] = t
        track[1] = min(track[1],t)
        pending = self.pending.setdefault(i,[])
        heapq.heappush(pending,(t,max(0,length)*track[0]))
        if len(pending)>32:
            self._emit(i)
        track[2] = max(track[2],t+length*track[0])
        if i==0:
            if self.times is not None:
                self.times.append(round(t*1000,4))
            if not self.frames:
                self.step = length*track[0]
                self.delay = pts-dts
            if length<=0 or abs(length*track[0]-self.step)>=1e-6:
                self.constant_until = min(self.constant_until,t)
            if "F=" not in line:
                self.keys.append((t,self.frames))
            self.frames += 1

    def flush(self):
        for i,packets in self.pending.items():
            while packets:
                self._emit(i)

    def verify(self,seconds,audio):
        self.flush()
        if not self.frames or len(self.tracks)!=audio+1 or any(v[1] is None for v in self.tracks.values()):
            raise RuntimeError("Videosta tai äänestä puuttuu dataa.")
        _,start,end = self.tracks[0]
        for i in range(1,len(self.tracks)):
            _,a,b = self.tracks[i]
            if max(abs(a-start),abs(b-end))>max(.25,self.step*2):
                delta = round(1000*max(abs(a-start),abs(b-end)))
                raise TimingError(f"Kuvan ja äänen aikarajat eroavat {delta} ms.")
        if (seconds is not None and abs(end-start-seconds)>max(.6,2*self.step)) or self.gap>max(1,6*self.step):
            raise TimingError("Videon aikajanassa on katkos.")


def check_clip(clock,start,end,require_audio):
    if require_audio and len(clock.tracks)<2:
        raise TimingError("Ääniraita puuttuu leikkeestä.")
    if not clock.frames:
        raise TimingError("Leikkeessä ei ole kuvia.")
    _,first,last = clock.tracks[0]
    if end>=0 and abs(last-first-(end-start)/1000)>max(.25,2*clock.step):
        raise TimingError("Leikkeen kesto ei vastaa valittua aikaväliä.")
    clock.verify(None,len(clock.tracks)-1)


def timeline(ff,path,command,collect=False):
    clock = Timeline(collect)
    command(ff+inputs(path)+["-map","0:V:0","-map","0:a?","-c","copy","-f","framecrc","-"],feed=clock.feed)
    clock.flush()
    return clock


def audit(ff,path,command,seconds,audio):
    clock = timeline(ff,path,command)
    clock.verify(seconds,audio)
    command(ff+["-xerror","-threads","3"]+inputs(path)+["-map","0:V:0","-map","0:a?","-f","null","-"])
    check_seek(ff,path,seconds,command)
    return clock


def cut(ff,source,out,start,end,command,report):
    import math
    seconds,video,audio,_ = probe(ff,source,command)
    end = seconds if end<0 else min(seconds,end/1000)
    start /= 1000
    if end<=start:
        raise ValueError("Aika ylittää videon keston.")
    try:
        if "Video: h264 " not in video or not re.search(r"\byuv420p\b",video):
            raise RuntimeError()
        clock = timeline(ff,source,command)
        step = clock.step
        if step<=0 or end>clock.constant_until+1e-6 or abs(clock.tracks[0][1])>.001:
            raise RuntimeError()
        first,last = math.ceil(start/step-1e-5),min(clock.frames,math.ceil(end/step-1e-5))
        keys = [n for t,n in clock.keys if first<=n<=last and abs(t-step*n)<.001]
        if last==clock.frames:
            keys.append(last)
        if len(keys)<2:
            raise RuntimeError()
        left,right = keys[0],keys[-1]
        report("running","Kopioidaan keskiosa ja leikataan reunat…")
        lines = []
        for i,(a,b) in enumerate(((first,left),(left,right),(right,last))):
            if a==b:
                continue
            segment = out.parent/f"s{i}.ts"
            args = ff+["-ss",f"{a*step:.7f}"]+inputs(source)+["-map","0:V:0","-frames:v",str(b-a)]
            if i==1:
                args += ["-c:v","copy","-bsf:v","h264_mp4toannexb"]
            else:
                args += ENCODE+["-bf","3" if clock.delay else "0","-x264-params","repeat-headers=1"]
            command(args+["-muxdelay","0",str(segment)])
            lines.append(f"file {segment.name}\nduration {(b-a)*step:.8f}\n")
        listing = out.parent/"join.txt"
        listing.write_text("".join(lines),encoding="ascii")
        command(ff+["-f","concat","-safe","1","-i",str(listing),"-ss",str(start),"-t",str(end-start)]
                +inputs(source)+["-map","0:v","-map","1:a?","-c:v","copy","-c:a","aac","-b:a","192k",
                                "-map_chapters","-1",str(out)])
        result = audit(ff,out,command,(last-first)*step,len(audio))
        if result.frames!=last-first or abs(result.tracks[0][2]-(last-first)*step)>step*.6:
            raise RuntimeError()
        return right-left
    except RuntimeError:
        report("running","Käytetään tarkkaa leikkausta…")
        command(ff+["-ss",str(start)]+inputs(source)+["-t",str(end-start),"-map","0:V:0","-map","0:a?"]
                +ENCODE+["-c:a","aac","-b:a","192k","-map_chapters","-1",str(out)])
        return 0

def normalize(ff,path,out,command,left,start,end,mute):
    clock = Timeline()
    command(ff+["-copyts"]+inputs(path)+["-map","0:V:0","-c","copy","-f","framecrc","-"],feed=clock.feed)
    if not clock.frames:
        raise RuntimeError("Kuvia ei löytynyt.")
    _,first,last = clock.tracks[0]
    offset = round(first*1000)
    if left>0 and offset==0:
        # Either the first keyframe or a server that rebased this window.
        # A second request anchored at zero removes that ambiguity.
        raise NeedOrigin("Alkua ei voitu varmistaa.")
    if offset>start or offset<left-30000:
        raise RuntimeError("Alkua ei voitu varmistaa.")
    if end>0 and last*1000+max(80,clock.step*1000)<end:
        raise RuntimeError("Aikaväli jäi vajaaksi.")
    command(ff+["-copyts"]+inputs(path)+["-map","0:V:0"]+([] if mute else ["-map","0:a?"])+
            ["-c","copy","-map_chapters","-1","-avoid_negative_ts","disabled","-output_ts_offset",str(-first),str(out)])
    return out,offset
