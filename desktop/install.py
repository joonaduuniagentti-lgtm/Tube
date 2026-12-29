import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import sys

ROOT = Path(__file__).resolve().parent
NAME = "fi.tube.app"
HOME = Path.home()


def install():
    tools = {name: shutil.which(name) for name in ("yt-dlp", "ffmpeg", "deno")}
    missing = [k for k, v in tools.items() if not v]
    if missing:
        sys.exit("Puuttuu PATHista: " + ", ".join(missing))
    key = json.loads((ROOT.parent / "ui/manifest.json").read_text(encoding="utf-8"))["key"]
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    identifier = "".join(chr(97 + int(d, 16)) for d in digest)
    windows = os.name == "nt"
    if windows:
        directory = Path(os.environ["LOCALAPPDATA"]) / "Tube"
    elif sys.platform == "darwin":
        directory = HOME / "Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts"
    else:
        directory = Path(os.getenv("XDG_CONFIG_HOME") or HOME / ".config") / "BraveSoftware/Brave-Browser/NativeMessagingHosts"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = HOME / ".fi.tube.app"
    config.mkdir(mode=0o700, exist_ok=True)
    (config / "paths.json").write_text(json.dumps(tools), encoding="utf-8")
    manifest = directory / (NAME + ".json")
    launcher = directory / (NAME + (".bat" if windows else ".sh"))
    host = ROOT / "host.py"
    if windows:
        command = f'@echo off\nsetlocal DisableDelayedExpansion\nchcp 65001 >nul\n"{sys.executable}" -I "{host}"\n'
        launcher.write_text(command.replace("%","%%"), encoding="utf-8")
    else:
        command = "#!/bin/sh\nexec " + shlex.join([sys.executable, "-I", str(host)]) + "\n"
        launcher.write_text(command, encoding="utf-8")
        launcher.chmod(0o700)
    data = {"name": NAME, "description": "Tube", "type": "stdio", "path": str(launcher),
            "allowed_origins": [f"chrome-extension://{identifier}/"]}
    manifest.write_text(json.dumps(data), encoding="utf-8")
    if windows:
        import winreg
        path = r"Software\Google\Chrome\NativeMessagingHosts" + "\\" + NAME
        for key in [path,path.replace("Google\\Chrome","BraveSoftware\\Brave-Browser")]:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
                winreg.SetValueEx(handle, "", 0, winreg.REG_SZ, str(manifest))
    print("Tube OK", identifier)


if __name__ == "__main__":
    install()
