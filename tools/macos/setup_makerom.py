#!/usr/bin/env python3
"""Fetch the official, checksum-pinned macOS makerom v0.19.0 release."""
import hashlib
import io
import platform
from pathlib import Path
import sys
import urllib.request
import zipfile

VERSION = "v0.19.0"
RELEASE_TAG = "makerom-v0.19.0"
ASSETS = {
    "arm64": ("makerom-v0.19.0-macos_arm64.zip", "ea222647bf362d1aa0d8b7570dc65e7968ce6b3d7b103e9cc815a99698d930e0"),
    "x86_64": ("makerom-v0.19.0-macos_x86_64.zip", "a52563e5549cd2dd84e9b8d1cb0d1fdf15ea9bd0f6241e2e178fe4e4bf3a9277"),
}
TARGET = Path(__file__).resolve().parents[2] / "builder" / "bin" / "makerom"


def main():
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64" if machine in ("x86_64", "amd64") else None
    if arch not in ASSETS:
        raise SystemExit("makerom has no pinned macOS build for " + machine)
    filename, expected = ASSETS[arch]
    url = f"https://github.com/3DSGuy/Project_CTR/releases/download/{RELEASE_TAG}/{filename}"
    print("Downloading official makerom:", filename, flush=True)
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = response.read(32 << 20)
    if hashlib.sha256(archive).hexdigest() != expected:
        raise SystemExit("makerom archive checksum mismatch; refusing to install it")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        matches = [n for n in bundle.namelist() if Path(n).name == "makerom" and not n.endswith("/")]
        if len(matches) != 1:
            raise SystemExit("makerom archive does not contain exactly one makerom executable")
        data = bundle.read(matches[0])
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    temporary = TARGET.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.chmod(0o755)
    temporary.replace(TARGET)
    print("Installed:", TARGET, flush=True)


if __name__ == "__main__":
    main()
