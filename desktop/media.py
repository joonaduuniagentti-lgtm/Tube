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
    meta = log.split("Stream mapping:")[0]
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


def finish(source, output, mode, ff, command, report, repair=False):
    if mode not in POLICIES or output.suffix not in (".mp4",".mkv"):
        raise ValueError("Tarkista tiedostomuoto.")
    report("running","Tarkistetaan videoraitaa…")
    duration,video,audio,_ = probe(ff,source,command)
    h264 = "Video: h264 " in video and re.search(r"\byuv420p\b",video) is not None
    compatible = mode=="compatible"
    convert = compatible and (not h264 or repair)
    output.parent.mkdir(exist_ok=True,parents=True)
    if output.resolve()==source.resolve():
        raise ValueError("Valitse uusi tiedosto.")
    for attempt in range(2):
        label = "Muunnetaan H.264-muotoon…" if convert else "Päivitetään indeksi…"
        report("running",label)
        cmd = ff+["-fflags","+genpts"]+inputs(source)+["-map","0:V:0","-map","0:a?","-map","0:s?",
            "-map_metadata","0","-map_chapters","0"]
        cmd += ENCODE if convert else ["-c:v","copy"]
        if compatible and any(codec!="aac" for codec in audio):
            cmd += ["-c:a","aac","-b:a","192k","-ac","2"]
        else:
            cmd += ["-c:a","copy"]
        if output.suffix==".mp4":
            cmd += ["-movflags","+faststart","-c:s","mov_text" if repair and compatible else "copy"]
        else:
            cmd += ["-c:s","copy"]
        try:
            command(cmd+[str(output)])
            report("running","Testataan kelausta kolmesta kohdasta…")
            seconds,v,a,bad = probe(ff,output,command,True)
            if seconds<=0 or bad or len(a)!=len(audio):
                raise RuntimeError("Videon aikaleimat tai ääniraidat eivät täsmää.")
            if duration and abs(seconds-duration)>max(1,duration*.002):
                raise RuntimeError("Videon kesto muuttui odottamatta.")
            if compatible and ("Video: h264 " not in v or any(c!="aac" for c in a)):
                raise RuntimeError("Videon muoto ei vastaa valintaa.")
            if output.suffix==".mp4" and not layout(output):
                raise RuntimeError("MP4-indeksi ei ole tiedoston alussa.")
            check_seek(ff,output,seconds,command)
            return output
        except RuntimeError as err:
            if attempt==0 and compatible and not convert:
                convert=True
                continue
            if not compatible:
                raise RuntimeError(str(err)[:110]+" Kokeile yhteensopivuustilaa.") from err
            raise
