#!/usr/bin/env python3
"""Build the native Apple Silicon 3Dii U Builder .app and compressed DMG.

Run on an Apple Silicon Mac with Xcode Command Line Tools, Python 3 and the
macOS devkitPro Wii U toolchain installed. No Homebrew is required.
"""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "dist"
WORK = ROOT / "build_macos" / "app"
NAME = "3Dii U Builder"
SDK = Path(os.environ.get("DEVKITPRO", "/opt/devkitpro")).expanduser().resolve()
ENGINE_DIRS = (
    "third_party/3ds-link", "tools", "phase0/tools", "phase0/title_code", "port",
    "third_party/3dsrecomp/runtime", "third_party/3dsrecomp/tools", "third_party/3dsrecomp/games",
    "third_party/nlohmann", "third_party/system_archives", "third_party/stb",
    "third_party/cafeglsl_ppc/cafeglsl-1.0.0-rc1-wiiu-ppc",
    "third_party/cafeglsl_fallback/macos-arm64", "toolchain/network_ppc", "toolchain/aac_ppc",
)
ENGINE_FILES = (
    "builder/multiplayer-defaults.json", "builder/compat.json",
    "third_party/cafeglsl_macos/glslcompiler",
    "third_party/3dsrecomp/LICENSE",
)


def checked(command, **kwargs):
    subprocess.run(command, check=True, **kwargs)


def build_native_tools():
    if platform.machine().lower() not in ("arm64", "aarch64"):
        raise SystemExit("This first macOS package target is Apple Silicon (arm64).")
    for tool in ("clang", "clang++", "git", "python3", "sips", "iconutil", "hdiutil", "codesign"):
        if not shutil.which(tool):
            raise SystemExit(f"Missing {tool}. Install Xcode Command Line Tools and retry.")
    if (not (SDK / "devkitPPC/bin/powerpc-eabi-g++").is_file()
            or not (SDK / "wut/include").is_dir()
            or not (SDK / "wut/lib").is_dir()
            or not (SDK / "tools/bin/elf2rpl").is_file()):
        raise SystemExit("Missing native devkitPro Wii U SDK. Install devkitPro pacman, wiiu-dev and wut-tools.")
    checked([sys.executable, str(ROOT / "tools/macos/setup_wiiu_deps.py")])
    checked(["bash", str(ROOT / "tools/macos/build_cafeglsl.sh")])
    checked([sys.executable, str(ROOT / "tools/macos/setup_makerom.py")])
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(ROOT / "tools/win"))
    import build3ds
    build3ds.WORK = str(ROOT / "build_macos")
    build3ds.DKP = str(SDK)
    build3ds.WUT = str(SDK / "wut")
    build3ds.BIN = str(SDK / "devkitPPC/bin/powerpc-eabi-")
    build3ds.ELF2RPL = str(SDK / "tools/bin/elf2rpl")
    build3ds.GLSLC = str(ROOT / "third_party/cafeglsl_macos/glslcompiler")
    build3ds.build_shadergen(type("Args", (), {"jobs": min(4, os.cpu_count() or 1), "force": False, "extra_flags": None, "only": None, "opt": None})())
    sys.path.insert(0, str(ROOT / "tools"))
    from setup_fallback_compiler import ensure
    ensure("macos-arm64")


def bundle_engine(destination):
    sys.path.insert(0, str(ROOT / "tools"))
    import observation_catalog
    observation_catalog.validate(ROOT)
    engine = Path(destination)
    engine.mkdir(parents=True, exist_ok=True)

    def ignore(folder, names):
        return [name for name in names if name == "__pycache__" or name.endswith(".pyc") or
                (Path(folder) == ROOT / "tools" and name.startswith("console_"))]
    for relative in ENGINE_DIRS:
        source = ROOT / relative
        if not source.exists():
            raise FileNotFoundError(f"Required engine component is missing: {source}")
        target = engine / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, ignore=ignore)
    for relative in ENGINE_FILES:
        source = ROOT / relative
        if not source.is_file():
            raise FileNotFoundError(f"Required engine file is missing: {source}")
        target = engine / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    # Ship only the project's learned entrypoint and shader observations, never game dumps.
    local_games = ROOT / "games"
    if local_games.is_dir():
        sys.path.insert(0, str(HERE))
        import make_app as common
        for slug in sorted(p.name for p in local_games.iterdir() if p.is_dir()):
            source = local_games / slug
            target = engine / "games" / slug
            functions = source / "functions.txt"
            if functions.is_file():
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(functions, target / "functions.txt")
            if (source / "shader_logs").is_dir():
                common.bundle_logs(source, target)

    sdk_target = engine / "devkitpro"
    sdk_target.mkdir(parents=True, exist_ok=True)
    for folder in ("devkitPPC", "wut", "tools", "portlibs"):
        source = SDK / folder
        if source.is_dir():
            shutil.copytree(source, sdk_target / folder, ignore=shutil.ignore_patterns("pacman", "*.pyc", "__pycache__"))
    if not (sdk_target / "devkitPPC/bin/powerpc-eabi-g++").is_file():
        raise RuntimeError("Bundled engine is missing its native PowerPC compiler.")
    (engine / "bin").mkdir(exist_ok=True)
    sys.path.insert(0, str(ROOT / "tools/win"))
    import build3ds
    build3ds.WORK = str(ROOT / "build_macos")
    build3ds.DKP = str(SDK)
    build3ds.WUT = str(SDK / "wut")
    build3ds.BIN = str(SDK / "devkitPPC/bin/powerpc-eabi-")
    build3ds.ELF2RPL = str(SDK / "tools/bin/elf2rpl")
    build3ds.GLSLC = str(ROOT / "third_party/cafeglsl_macos/glslcompiler")
    shadergen = build3ds.build_shadergen(type("Args", (), {"jobs": min(4, os.cpu_count() or 1), "force": False, "extra_flags": None, "only": None, "opt": None})())
    shutil.copy2(shadergen, engine / "bin/shadergen")
    (engine / "stamp.txt").write_text(str(time.time_ns()))
    sys.path.insert(0, str(HERE))
    import package_audit
    package_audit.verify(ROOT, engine, (*ENGINE_DIRS, *ENGINE_FILES))
    return sum(p.stat().st_size for p in engine.rglob("*") if p.is_file())


def make_icns():
    iconset = WORK / "3Dii U Builder.iconset"
    iconset.mkdir(parents=True, exist_ok=True)
    source = HERE / "icon.png"
    for size in (16, 32, 64, 128, 256, 512):
        for scale in (1, 2):
            pixels = size * scale
            name = f"icon_{size}x{size}" + ("@2x" if scale == 2 else "") + ".png"
            checked(["sips", "-z", str(pixels), str(pixels), str(source), "--out", str(iconset / name)],
                    stdout=subprocess.DEVNULL)
    output = WORK / "3Dii U Builder.icns"
    checked(["iconutil", "-c", "icns", str(iconset), "-o", str(output)])
    return output


def package_app():
    import PyInstaller.__main__
    import gui
    sys.path.insert(0, str(ROOT / "tools"))
    import observation_catalog
    observation_catalog.validate(ROOT)
    common = __import__("make_app")
    with (HERE / "compat.json").open(encoding="utf-8") as f:
        import json
        loose = common.unconfirmed(json.load(f), str(ROOT / "games"), str(observation_catalog.directory(ROOT) / "games"))
    if loose:
        raise SystemExit("Complete in compat.json has no confirmed shader list: " + ", ".join(loose))

    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    icon = make_icns()
    makerom = HERE / "bin" / "makerom"
    if not makerom.is_file():
        raise FileNotFoundError("Native makerom was not installed.")
    args = [
        str(HERE / "app.py"), "--name", NAME, "--windowed", "--onedir", "--noconfirm", "--clean",
        "--distpath", str(OUT), "--workpath", str(WORK), "--specpath", str(WORK),
        "--icon", str(icon), "--osx-bundle-identifier", "org.3diiu.builder",
        "--target-architecture", "arm64", "--codesign-identity", "-",
        "--paths", str(HERE),
        "--add-data", f"{HERE / 'ui'}{os.pathsep}ui",
        "--add-data", f"{HERE / 'compat.json'}{os.pathsep}.",
        "--add-data", f"{HERE / 'faq.json'}{os.pathsep}.",
        "--add-data", f"{HERE / 'HOMEBREW_GUIDE.txt'}{os.pathsep}.",
        "--add-data", f"{HERE / 'faq.nl.json'}{os.pathsep}.",
        "--add-data", f"{HERE / 'lang'}{os.pathsep}lang",
        "--add-data", f"{HERE / 'icon.png'}{os.pathsep}.",
        "--add-data", f"{makerom}{os.pathsep}bin",
        "--collect-submodules", "pyctr", "--hidden-import", "gui", "--hidden-import", "covers",
        "--hidden-import", "cia_to_decrypted_3ds", "--hidden-import", "wup_update",
    ]
    for module in common.SCRIPT_MODULES:
        args += ["--hidden-import", module]
    for module in common.EXCLUDE:
        args += ["--exclude-module", module]
    PyInstaller.__main__.run(args)

    app = OUT / (NAME + ".app")
    if not app.is_dir():
        raise RuntimeError("PyInstaller did not produce the expected macOS .app bundle.")
    resources = app / "Contents" / "Resources"
    resources.mkdir(parents=True, exist_ok=True)
    engine = resources / "engine"
    engine_size = bundle_engine(engine)

    readme = (HERE / "app_readme_macos.txt").read_text(encoding="utf-8").replace("{version}", gui.VERSION)
    (resources / "Read me first.txt").write_text(readme, encoding="utf-8")
    shutil.copy2(HERE / "app_notices.txt", resources / "Third-party notices.txt")
    shutil.copy2(HERE / "HOMEBREW_GUIDE.txt", resources / "Homebrew import guide.txt")
    import aroma_support
    module = os.environ.get("THREEDII_AROMA_MODULE")
    source = os.environ.get("THREEDII_AROMA_SOURCE")
    if module and source:
        aroma_support.bundle(resources, module, source)
    elif module or source:
        raise SystemExit("Set both THREEDII_AROMA_MODULE and THREEDII_AROMA_SOURCE, or leave both unset.")
    else:
        print("Aroma update-loader add-on not bundled (optional).", flush=True)
    shutil.copy2(ROOT / "LICENSE", resources / "LICENSE.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.md", resources / "THIRD_PARTY_LICENSES.md")
    sys.path.insert(0, str(HERE))
    import user_files
    leaked = user_files.bundled(app)
    if leaked:
        raise SystemExit("The app contains user-supplied files and was not packaged:\n  " + "\n  ".join(leaked))
    internal = resources / "_internal"
    internal.mkdir(exist_ok=True)
    shutil.copy2(engine / "stamp.txt", internal / "stamp.txt")
    count = sum(len(files) for _, _, files in os.walk(resources)) + 1
    (internal / "files.txt").write_text(str(count))

    staging = Path(tempfile.mkdtemp(prefix="3diiu-dmg-", dir=OUT))
    try:
        shutil.copytree(app, staging / app.name, symlinks=True)
        (staging / "Applications").symlink_to("/Applications")
        dmg = OUT / f"3Dii-U-Builder-{gui.VERSION}-macos-arm64.dmg"
        checked(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(staging), "-ov", "-format", "UDZO", str(dmg)])
        checked(["hdiutil", "verify", str(dmg)])
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    print(f"Created {app} ({engine_size >> 20} MB engine)")
    print(f"Created {dmg} ({dmg.stat().st_size >> 20} MB)")


def main():
    if sys.platform != "darwin":
        raise SystemExit("Run this packager on macOS.")
    build_native_tools()
    package_app()


if __name__ == "__main__":
    main()
