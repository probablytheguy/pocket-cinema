#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
src=$(realpath "${1:?Pass the absolute path of a clean EdgeTX v2.12.6 checkout}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -r hello pocket pack.cjs "$tmp/"
cp -r "$src/radio" "$tmp/"
(cd "$tmp" && git apply --check "$OLDPWD/edgetx.patch" && git apply "$OLDPWD/edgetx.patch" && node pack.cjs)
gui="$tmp/radio/src/gui/128x64"
cp "$tmp/pocket_duo.inc" "$gui/"
cp "$gui/startup_shutdown.cpp" "$tmp/"
g++ -std=c++17 -DRADIO_POCKET -Isim -I"$tmp" sim/t.cpp -o "$tmp/check"
"$tmp/check" > "$tmp/actual"
node - "$tmp/actual" <<'JS'
const fs = require('fs')
const frames = ['hello/hello','pocket/peace'].map(p =>
  Buffer.from(fs.readFileSync(p+'.lbm','utf8').trim().split(',').slice(2,-1).map(Number)))
const expected = Buffer.concat([...frames, frames[1].subarray(-1024)])
require('assert').deepStrictEqual(fs.readFileSync(process.argv[2]), expected)
console.log('24 animation frames, final wink and warning path passed')
JS
