import base64
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

REPO = "joonaduuniagentti-lgtm/Tube"


def setup(directory):
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    backup = directory / "signing.txt"
    if not backup.exists():
        password = secrets.token_hex(24)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            store = Path(tmp)/"tube.p12"
            subprocess.run(["keytool","-genkeypair","-keystore",str(store),"-storetype","PKCS12",
                "-storepass:env","TUBE_PASS","-keyalg","RSA","-keysize","3072","-alias","tube",
                "-validity","10000","-dname","CN=Tube"],check=True,env={**os.environ,"TUBE_PASS":password})
            data = password + ":" + base64.b64encode(store.read_bytes()).decode()
            with os.fdopen(os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as file:
                file.write(data)
    return backup


if __name__ == "__main__":
    if sys.argv[1:] != ["--configure"]:
        sys.exit("sign.py --configure")
    names = subprocess.check_output(["gh","secret","list","-R",REPO,"--json","name","--jq",".[].name"],text=True)
    if "TUBE_SIGNING" in names.splitlines():
        sys.exit("TUBE_SIGNING on jo käytössä. Avainta ei muutettu.")
    backup = setup(Path.home()/".fi.tube.app")
    subprocess.run(["gh","secret","set","TUBE_SIGNING","-R",REPO],input=backup.read_bytes(),check=True)
    print("Säilytä varmuuskopio yksityisesti:",backup)
    subprocess.run(["gh","workflow","run","build.yml","--ref","main","-R",REPO],check=True)
