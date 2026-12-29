"""Download the pinned NudeNet model from PyPI without installing a second OpenCV."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

SHA = "c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f"
DEST = Path(__file__).resolve().parent/"data/models/nudenet-3.4.2"


def main():
    if os.environ.get("BIGO_AUX")=="0":
        return
    dest = DEST/"320n.onnx"
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest()==SHA:
        return
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable,"-m","pip","download","--only-binary=:all:","--no-deps",
                        "--retries","1","--timeout","20","-d",tmp,"nudenet==3.4.2"],check=True)
        wheel = next(Path(tmp).glob('nudenet-3.4.2-*.whl'))
        with ZipFile(wheel) as z:
            data = z.read("nudenet/320n.onnx")
            if hashlib.sha256(data).hexdigest()!=SHA:
                raise ValueError("Unexpected NudeNet weights, installation cancelled")
            DEST.mkdir(parents=True,exist_ok=True)
            for name in ["LICENSE","LICENSE.md","METADATA"]:
                (DEST/name).write_bytes(z.read("nudenet-3.4.2.dist-info/"+name))
            dest.with_suffix(".tmp").write_bytes(data)
            dest.with_suffix(".tmp").replace(dest)
            print("NudeNet 320n ready")


if __name__ == "__main__":
    main()
