#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run cinema.lua inside the EdgeTX 2.12.6 simulator core (RadioMaster Pocket target),
# headless, and write every rendered LCD frame to $OUT as 128x64 PGM files.
#
#   tools/edgetx-sim/run.sh [OUT_DIR]
#
# Env: EDGETX_SRC  existing EdgeTX v2.12.6 checkout (cloned into ./.edgetx if unset)
#      EDGETX_BUILD  build directory (default: $EDGETX_SRC/build-pocket)
#      JOBS        parallel build jobs (default: nproc)
# Needs: git, cmake, gcc/g++, python3 with jinja2 (EdgeTX build requirement).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
out="$(realpath -m "${1:-$repo/.sim-out}")"
src="${EDGETX_SRC:-$repo/.edgetx}"
jobs="${JOBS:-$(nproc)}"

if [[ ! -d "$src/radio" ]]; then
  git clone --depth 1 --branch v2.12.6 --recurse-submodules --shallow-submodules \
    https://github.com/EdgeTX/edgetx.git "$src"
fi
tag="$(git -C "$src" describe --tags --exact-match 2>/dev/null || echo unknown)"
[[ "$tag" == v2.12.6 ]] || echo "warning: $src is at '$tag', not v2.12.6" >&2

tests="$src/radio/src/tests"
install -D -m644 "$here/cinema_sim.cpp" "$tests/cinema_sim.cpp"
# The simulator SD card root for gtests is radio/src/tests
install -D -m644 "$repo/lua/SCRIPTS/TELEMETRY/cinema.lua" "$tests/SCRIPTS/TELEMETRY/cinema.lua"

build="${EDGETX_BUILD:-$src/build-pocket}"
if [[ ! -f "$build/native/CMakeCache.txt" ]]; then
  mkdir -p "$build"
  (cd "$build" && cmake -DCMAKE_BUILD_TYPE=Debug -Wno-dev -DPCB=X7 -DPCBREV=POCKET \
     -DTESTS_ASAN=OFF -DDISABLE_COMPANION=ON "$src" >/dev/null && \
   cmake --build . --target native-configure >/dev/null)
fi
cmake --build "$build/native" --target gtests-radio --parallel "$jobs" >/dev/null

rm -rf "$out" && mkdir -p "$out"
CINEMA_OUT="$out" "$build/native/gtests-radio" --gtest_filter='Cinema.*:CinemaIntro.*'
echo "Frames written to $out"
