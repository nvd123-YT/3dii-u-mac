#!/usr/bin/env bash
# Build the project's pinned CafeGLSL v0.2.0 host compiler natively for this Mac.
# Requires Xcode Command Line Tools, Python 3 and Git; no Homebrew or sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
REVISION="e3e385c700e6e70dd2d9d6cd015162991084df6b"
SOURCE="$ROOT/build_macos/cafeglsl-src"
BUILD="$SOURCE/build-macos"
VENV="$ROOT/build_macos/cafeglsl-venv"
PATCH="$ROOT/tools/win/cafeglsl_deterministic.patch"
OUTPUT="$ROOT/third_party/cafeglsl_macos/glslcompiler"
JOBS="${JOBS:-4}"

for tool in git python3 clang clang++ make bison flex; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "Missing $tool. Install Xcode Command Line Tools and Python 3, then retry." >&2
        exit 1
    }
done

mkdir -p "$ROOT/build_macos"
if [[ ! -d "$SOURCE/.git" ]]; then
    git clone --quiet --depth 1 --branch v0.2.0 https://github.com/Exzap/CafeGLSL.git "$SOURCE"
fi
actual="$(git -C "$SOURCE" rev-parse HEAD)"
if [[ "$actual" != "$REVISION" ]]; then
    echo "CafeGLSL source mismatch: expected $REVISION, found $actual" >&2
    exit 1
fi

# This patch makes shader scheduling deterministic and is shared with the tested
# Windows build. The Windows-only compatibility patch is intentionally not used.
if ! git -C "$SOURCE" -c core.autocrlf=false apply --reverse --check "$PATCH" >/dev/null 2>&1; then
    git -C "$SOURCE" -c core.autocrlf=false apply --check "$PATCH"
    git -C "$SOURCE" -c core.autocrlf=false apply "$PATCH"
fi

# CafeGLSL's upstream wrapper puts Mesa headers inside extern "C" after
# undefining __cplusplus. Modern Apple SDK headers and Mesa's own C++ guard
# reject that pattern. Keep the compiler in C++ mode and let each Mesa header
# provide its own linkage declarations.
python3 - "$SOURCE/cafecompiler/cafe_glsl_compiler.cpp" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()

old_start = '''#define __cplusplusTMP __cplusplus
#undef __cplusplus
extern "C"
{
'''
new_start = '''#define __cplusplusTMP __cplusplus
'''
if old_start not in source:
    raise SystemExit("Unexpected CafeGLSL include wrapper start")
source = source.replace(old_start, new_start, 1)

old_end = '''}
#define __cplusplus 201703L

#include "gallium/drivers/r600/sfn/sfn_nir.h"
'''
new_end = '''#include "gallium/drivers/r600/sfn/sfn_nir.h"
'''
if old_end not in source:
    raise SystemExit("Unexpected CafeGLSL include wrapper terminator")
source = source.replace(old_end, new_end, 1)

# builtin_functions.h declares APIs using GLSL IR types but does not include
# their definitions. Include ir.h first, as required by this Mesa revision.
needle = '#include "compiler/glsl/program.h"' + chr(10) + '#include "compiler/glsl/builtin_functions.h"'
replacement = '#include "compiler/glsl/program.h"' + chr(10) + '#include "compiler/glsl/ir.h"' + chr(10) + '#include "compiler/glsl/builtin_functions.h"'
if needle not in source:
    raise SystemExit("Could not find expected GLSL header include sequence")
source = source.replace(needle, replacement, 1)

path.write_text(source)
PY
if [[ ! -x "$VENV/bin/meson" || ! -x "$VENV/bin/ninja" ]]; then
    python3 -m venv "$VENV"
    "$VENV/bin/python" -m pip install --upgrade pip
    "$VENV/bin/python" -m pip install meson ninja mako
fi
export PATH="$VENV/bin:$PATH"

if [[ -f "$BUILD/build.ninja" ]]; then
    meson setup --reconfigure "$BUILD" "$SOURCE" \
        -Db_sanitize=none -Dtools=glsl -Dvulkan-drivers= -Dgallium-drivers=r600 \
        -Db_lundef=false -Dglx=disabled -Degl=disabled -Dplatforms= \
        -Dllvm=disabled -Dzstd=disabled --buildtype=release
else
    meson setup "$BUILD" "$SOURCE" \
        -Db_sanitize=none -Dtools=glsl -Dvulkan-drivers= -Dgallium-drivers=r600 \
        -Db_lundef=false -Dglx=disabled -Degl=disabled -Dplatforms= \
        -Dllvm=disabled -Dzstd=disabled --buildtype=release
fi
ninja -C "$BUILD" -j "$JOBS" cafecompiler/glslcompiler.elf

compiler="$BUILD/cafecompiler/glslcompiler.elf"
if [[ ! -x "$compiler" ]]; then
    echo "CafeGLSL build completed without the expected compiler: $compiler" >&2
    exit 1
fi
mkdir -p "$(dirname "$OUTPUT")"
staging="$OUTPUT.tmp.$$"
cp "$compiler" "$staging"
chmod 755 "$staging"
file "$staging" | grep -q 'Mach-O' || {
    echo "The compiler output is not a native macOS executable." >&2
    rm -f "$staging"
    exit 1
}
mv -f "$staging" "$OUTPUT"
echo "Built native CafeGLSL v0.2.0: $OUTPUT"
