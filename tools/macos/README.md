# Native macOS build

The first supported target is Apple Silicon (arm64). The macOS path uses native
Mach-O tools throughout; it does not run the Windows compiler through Wine.

## Build dependencies

1. Install Apple's Xcode Command Line Tools: `xcode-select --install`.
2. Install the official devkitPro macOS pacman package from
   [devkitPro/pacman releases](https://github.com/devkitPro/pacman/releases/latest).
3. Install the Wii U compiler, WUT and conversion tools:

   ```sh
   sudo dkp-pacman -Syu --needed wiiu-dev wut-tools
   ```

   The builder expects `/opt/devkitpro/devkitPPC`, `/opt/devkitpro/wut`,
   and `/opt/devkitpro/tools/bin/elf2rpl`. The SDK is copied into the finished
   app, so users installing the DMG do not need devkitPro or administrator access.
4. Install the Python app dependencies:

   ```sh
   python3 -m pip install -r builder/requirements-macos.txt
   ```

## Build and test the native compiler

The Wii U shader output depends on the project's pinned CafeGLSL **v0.2.0**
compiler and deterministic patch. The later CafeGLSL 1.0.0-rc1 binary is used
only for the bounded fallback shader pack; it is not a substitute for v0.2.0.

```sh
bash tools/macos/build_cafeglsl.sh
python3 tools/macos/setup_makerom.py
python3 tools/macos/native_build.py selftest
```

To compile a game whose extracted build directory is available:

```sh
python3 tools/macos/native_build.py code --game-dir /path/to/game --output /path/to/output
python3 tools/macos/native_build.py shaders --game-dir /path/to/game --output /path/to/output
```

The game directory must contain the files produced by the normal dump-preparation
pipeline. Use only dumps and console keys you own.

## Build the app and DMG

The app packager also includes the requested Aroma update loader and its
corresponding source archive, just like the Windows package. Supply their paths:

```sh
export THREEDII_AROMA_MODULE=/path/to/RPXLoadingModule.wms
export THREEDII_AROMA_SOURCE=/path/to/RPXLoadingModule-source
python3 builder/make_app_macos.py
```

The output is an Apple Silicon `.app` inside a compressed `.dmg` in
`builder/dist/`. The DMG is ad-hoc signed, not notarized; macOS may require
right-click > Open the first time. A release is not considered ready until the
DMG opens on a clean Apple Silicon Mac and a real game build completes.
