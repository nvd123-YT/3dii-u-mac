#!/usr/bin/env python3
"""Install the project's pinned Wii U-only CafeGLSL and AAC dependencies."""
import hashlib
import io
from pathlib import Path, PurePosixPath
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
URL = "https://github.com/J-Glitch2502/3dii-u/releases/download/deps-1/3dii-u-deps-1.zip"
SHA256 = "9cad1a44cfd2322cbc1c269e6774adb136cf57c5b1eb2d0273a4fa1c0a9caa0e"
PREFIXES = (
    "third_party/cafeglsl_ppc/cafeglsl-1.0.0-rc1-wiiu-ppc/",
    "toolchain/aac_ppc/",
)
REQUIRED = (
    "third_party/cafeglsl_ppc/cafeglsl-1.0.0-rc1-wiiu-ppc/lib/libcafeglsl.a",
    "third_party/cafeglsl_ppc/cafeglsl-1.0.0-rc1-wiiu-ppc/include/cafeglsl/CafeGLSLCompiler.h",
    "toolchain/aac_ppc/lib/libavcodec.a",
    "toolchain/aac_ppc/lib/libavutil.a",
)

def main():
    if all((ROOT / p).is_file() and (ROOT / p).stat().st_size for p in REQUIRED):
        print("Pinned Wii U dependencies already installed.", flush=True)
        return
    print("Downloading checksum-pinned Wii U build dependencies...", flush=True)
    with urllib.request.urlopen(URL, timeout=90) as response:
        archive = response.read(32 << 20)
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise SystemExit("Wii U dependency archive checksum mismatch; refusing to install.")
    selected = []
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for info in bundle.infolist():
            name = info.filename
            if not any(name.startswith(prefix) for prefix in PREFIXES):
                continue
            path = PurePosixPath(name)
            if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
                raise SystemExit("Unsafe dependency archive path: " + name)
            if info.is_dir():
                continue
            selected.append((name, bundle.read(info)))
    present = {name for name, _ in selected}
    missing = [p for p in REQUIRED if p not in present and not (ROOT / p).is_file()]
    if missing:
        raise SystemExit("Pinned dependency archive is incomplete: " + ", ".join(missing))
    for name, data in selected:
        destination = ROOT / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.read_bytes() != data:
                raise SystemExit("Refusing to overwrite existing dependency: " + name)
            continue
        destination.write_bytes(data)
    print("Installed pinned Wii U CafeGLSL and AAC dependencies.", flush=True)

if __name__ == "__main__":
    main()
