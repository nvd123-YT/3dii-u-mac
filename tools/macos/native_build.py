#!/usr/bin/env python3
"""Build 3Dii U titles with native macOS host tools and the macOS devkitPro toolchain.

Install devkitPro for macOS and its Wii U packages first. No Homebrew is required
by this script. See tools/macos/README.md for the exact SDK layout and checks.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "win"))
import build3ds


def observation_slug(game_dir, name):
    info = json.loads((Path(game_dir) / "info.json").read_text())
    program = f"{int(info['program_id'], 16):016X}"
    profiles = json.loads((ROOT / "builder" / "compat.json").read_text())
    return profiles.get(program, {}).get("slug") or re.sub(r"_v[0-9]+$", "", name)


def prepare_entries(game_dir, cro_base):
    game_dir = Path(game_dir)
    path = game_dir / "functions.txt"
    before = path.read_bytes() if path.exists() else None
    previous_stat = path.stat() if path.exists() else None
    if before:
        for line in before.decode().splitlines():
            if line.strip() and int(line, 16) >= 0x20000000:
                raise ValueError(
                    "functions.txt contains entries outside Wii U guest memory. "
                    "Regenerate its CRO entries with RECOMP_CRO_BASE=" + str(cro_base)
                )
    env = dict(os.environ, RECOMP_CRO_BASE=str(cro_base))
    for script in ("find_entries.py", "cro_entries.py"):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / script), str(game_dir), "--write"],
            env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        if result.stdout.strip():
            print(result.stdout.strip()[-500:], flush=True)
    if before is not None and path.read_bytes() == before:
        os.utime(path, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns))


def configure_sdk(args, parser):
    sdk = args.devkitpro.expanduser().resolve()
    wut = (args.wut or sdk / "wut").expanduser().resolve()
    ppc_bin = sdk / "devkitPPC" / "bin"
    elf2rpl = sdk / "tools" / "bin" / "elf2rpl"
    required = [
        ppc_bin / "powerpc-eabi-gcc",
        ppc_bin / "powerpc-eabi-g++",
        ppc_bin / "powerpc-eabi-nm",
        ppc_bin / "powerpc-eabi-size",
        ppc_bin / "powerpc-eabi-objdump",
        elf2rpl,
        wut / "include",
        wut / "lib",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        parser.error("macOS Wii U toolchain is incomplete; missing:\n  " + "\n  ".join(missing))
    build3ds.DKP = str(sdk)
    build3ds.WUT = str(wut)
    build3ds.BIN = str(ppc_bin / "powerpc-eabi-")
    build3ds.ELF2RPL = str(elf2rpl)
    build3ds.CAFEGLSL_PPC = str((args.cafeglsl_ppc or ROOT / "third_party/cafeglsl_ppc/cafeglsl-1.0.0-rc1-wiiu-ppc").resolve())
    os.environ.update(
        DEVKITPRO=str(sdk),
        DEVKITPPC=str(sdk / "devkitPPC"),
        PATH=str(ppc_bin) + os.pathsep + str(sdk / "tools" / "bin") + os.pathsep + os.environ.get("PATH", ""),
    )
    return sdk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("code", "shaders", "selftest"))
    parser.add_argument("--game-dir", type=Path)
    parser.add_argument("--name")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--work", type=Path, default=ROOT / "build_macos")
    parser.add_argument("--devkitpro", type=Path, default=Path(os.environ.get("DEVKITPRO", "/opt/devkitpro")))
    parser.add_argument("--wut", type=Path)
    parser.add_argument("--cafeglsl-ppc", type=Path)
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--opt", choices=("-O0", "-O1", "-O2", "-Os"))
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("This entry point is for macOS; use tools/linux/native_build.py on Linux.")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    build3ds.WORK = str(args.work.expanduser().resolve())
    build3ds.MIN_FREE_MB = 2500
    if args.command == "selftest":
        sys.path.insert(0, str(ROOT / "tools"))
        import selftest
        selftest.main()
        return
    configure_sdk(args, parser)
    if args.command == "shaders":
        compiler = ROOT / "third_party" / "cafeglsl_macos" / "glslcompiler"
        if not compiler.is_file():
            subprocess.run(["bash", str(ROOT / "tools" / "macos" / "build_cafeglsl.sh")], check=True)
        build3ds.GLSLC = str(compiler)
        sys.path.insert(0, str(ROOT / "tools"))
        from setup_fallback_compiler import ensure as ensure_fallback_compiler
        ensure_fallback_compiler()
    if not args.game_dir or not args.output:
        parser.error("--game-dir and --output are required for code/shaders")
    game_dir = args.game_dir.expanduser().resolve()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.command == "code":
        prepare_entries(game_dir, build3ds.CRO_BASE)
    game = build3ds.Game(args.name or game_dir.name, str(game_dir))
    game.observation_slug = observation_slug(game_dir, game.name)
    game.out = str(output)
    game.rpx = str(output / (game.name + ".rpx"))
    game.nm = str(output / "game.nm")
    game.shaders = str(output / "shaders")
    build_args = SimpleNamespace(jobs=args.jobs, force=False, extra_flags=None, only=None, opt=args.opt, link_flags=None)
    if args.command == "code":
        build3ds.build_code(game, build_args)
        manifest = {
            "game": game.name,
            "execution_mode": getattr(game, "mode", "classic"),
            "optimization": shlex.split(args.opt) if args.opt else game.opt or build3ds.GAME_OPT,
            "code_sha256": hashlib.sha256((game_dir / "code.bin").read_bytes()).hexdigest(),
            "rpx_sha256": hashlib.sha256(Path(game.rpx).read_bytes()).hexdigest(),
        }
        (output / "execution-build.json").write_text(json.dumps(manifest, indent=2) + "\n")
    else:
        build3ds.build_shaders(game, build_args)


if __name__ == "__main__":
    main()
