import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import winreg
import zipfile

dist = Path("dist").resolve()
host = dist / "TubeHost"
setup = dist / "TubeSetup.exe"
ui = json.loads(Path("ui/manifest.json").read_text(encoding="utf-8"))
digest = hashlib.sha256(base64.b64decode(ui["key"])).hexdigest()[:32]
origin = "chrome-extension://" + "".join(chr(97+int(v,16)) for v in digest) + "/"
registration = r"Software\Google\Chrome\NativeMessagingHosts\fi.tube.app"


def release(repo, pattern, files):
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    request = urllib.request.Request(url)
    if os.getenv("GH_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urllib.request.urlopen(request,timeout=40) as response:
        assets = json.load(response)["assets"]
    item = next(a for a in assets if re.fullmatch(pattern,a["name"]))
    url = item["browser_download_url"]
    assert re.fullmatch("https://github.com/"+re.escape(repo)+r"/releases/download/[\w.+-]+/[\w.+-]+",url,re.I)
    path = dist / item["name"]
    print("Package",path.name,flush=True)
    with urllib.request.urlopen(url,timeout=120) as response, path.open("wb") as target:
        shutil.copyfileobj(response,target)
    with path.open("rb") as stream:
        sha = hashlib.file_digest(stream,"sha256").hexdigest()
    assert item["digest"]=="sha256:"+sha, "Release checksum mismatch"
    size = path.stat().st_size
    flags = "ignoreversion external download"
    if path.suffix==".zip":
        flags += " extractarchive recursesubdirs"
        with zipfile.ZipFile(path) as archive:
            size = sum(f.file_size for f in archive.infolist())
            for key in files:
                names = [name for name in archive.namelist() if Path(name).name==key+".exe"]
                assert len(names)==1 and ".." not in Path(names[0]).parts and not Path(names[0]).is_absolute()
                paths[key] = names[0]
    else:
        paths[files[0]] = path.name
    return (f'Source: "{url}"; DestDir: "{{app}}\\tools"; DestName: "{path.name}"; '
            f'ExternalSize: {size}; Hash: "{sha}"; Flags: {flags}\n')


def run(*cmd):
    subprocess.run(cmd,check=True,timeout=360)


def check():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,registration) as k:
        manifest = Path(winreg.QueryValueEx(k,"")[0])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,registration.replace("Google\\Chrome","BraveSoftware\\Brave-Browser")) as k:
        assert Path(winreg.QueryValueEx(k,"")[0])==manifest
    data = json.loads(manifest.read_text())
    assert data["allowed_origins"]==[origin]
    exe = manifest.parent / data["path"]
    root = exe.parent.parent
    assert (root/"ui/manifest.json").is_file()
    bins = {name:root/"tools"/file for name,file in paths.items()}
    for name,file in bins.items():
        out = subprocess.check_output([file,"-version" if name.startswith("ff") else "--version"],timeout=40)
        print(name,out.splitlines()[0][:80],flush=True)
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        work = home/".fi.tube.app/work/12345678-4321-4321-8765-123456789abc"
        for request,state in [({"version":True},"done"),({"id":"invalid"},"error")]:
            raw=json.dumps(request).encode()
            reply=subprocess.check_output([exe,origin],cwd=home,env=dict(os.environ,USERPROFILE=str(home)),
                                          input=struct.pack("<I",len(raw))+raw,timeout=30)
            assert json.loads(reply[4:])["state"]==state,reply[:200]
        work.mkdir(parents=True,exist_ok=True)
        sample = home/"test clip.mp4"
        run(bins["ffmpeg"],"-v","error","-f","lavfi","-i","testsrc2=s=160x120:r=24","-t","2","-c:v","libx264",sample)
        (work/"selection").write_text(str(sample),encoding="utf-8")
        job = json.dumps(dict(id=work.name,format="repair",policy="quality")).encode()
        proc = subprocess.Popen([exe,origin],cwd=home,env=dict(os.environ,USERPROFILE=str(home)),
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            proc.stdin.write(struct.pack("<I",len(job))+job)
            proc.stdin.flush()
            while True:
                size, = struct.unpack("<I",proc.stdout.read(4))
                reply = json.loads(proc.stdout.read(size))
                if reply["state"]!="running":
                    break
            assert reply["state"]=="done" and reply["checked"] and Path(reply["path"]).is_file(),reply
            assert proc.wait(15)==0
            print("Host OK",origin,flush=True)
        finally:
            if proc.poll() is None:
                proc.kill()
    return root


if __name__=="__main__":
    run(sys.executable,"-m","PyInstaller","--noconfirm","--onedir","--noupx","--name","TubeHost",
        "--hidden-import","media","--paths","desktop","desktop/host.py")
    # Credentials are only needed for release metadata.
    paths = {}
    packages = release("yt-dlp/yt-dlp",r"yt-dlp\.exe",["yt-dlp"])
    packages += release("denoland/deno",r"deno-x86_64-pc-windows-msvc\.zip",["deno"])
    packages += release("GyanD/codexffmpeg",r"ffmpeg-[\d.]+-essentials_build\.zip",["ffmpeg","ffprobe"])
    os.environ.pop("GH_TOKEN",None)
    (dist/"packages.iss").write_text(packages,encoding="utf-8-sig")
    (host/"tools.json").write_text(json.dumps(paths))
    (host/"fi.tube.app.json").write_text(json.dumps(dict(name="fi.tube.app",description="Tube",
        type="stdio",path="TubeHost.exe",allowed_origins=[origin])))
    shutil.copyfile(Path(sys.base_prefix)/"LICENSE.txt",host/"Python-LICENSE.txt")
    options = [Path(os.environ[k])/"Inno Setup 6/ISCC.exe" for k in ("ProgramFiles(x86)","ProgramFiles")]
    compiler = shutil.which("ISCC") or next(p for p in options if p.exists())
    run(compiler,"/Qp","/DVersion="+ui["version"],"desktop/windows.iss")
    with tempfile.TemporaryDirectory() as temp:
        log = Path(temp)/"install.log"
        try:
            run(setup,"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/LOG="+str(log))
        except subprocess.CalledProcessError:
            print(log.read_text(encoding="utf-8",errors="replace")[-2000:])
            raise
        root = check()
        run(root/"unins000.exe","/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART")
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER,registration)
        except FileNotFoundError:
            print("Uninstall OK")
        else:
            raise RuntimeError("Host still registered")
    with setup.open("rb") as stream:
        print("SHA256",hashlib.file_digest(stream,"sha256").hexdigest())
