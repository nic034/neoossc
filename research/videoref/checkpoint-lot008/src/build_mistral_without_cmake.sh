#!/bin/sh
# Rebuild pinned Mistral when CMake is unavailable.  The source tree must
# already be checked out and patched by build_mistral.py.
set -eu

if [ "$#" -ne 3 ]; then
  echo "usage: $0 MISTRAL_SOURCE XZ_SOURCE BUILD_DIR" >&2
  exit 2
fi

src=$(realpath "$1")
xz=$(realpath "$2")
out=$(realpath -m "$3")
tools="$out/tools"
gen="$out/generator"
lib="$out/libmistral"
obj="$out/obj"
mkdir -p "$tools" "$gen" "$lib" "$obj"

python3 "$src/tools/drivers_to_source.py" "$src/data" driver-enum > "$tools/cv-drivertypes.ipp"
python3 "$src/tools/drivers_to_source.py" "$src/data" shape-enum > "$tools/cv-shapetypes.ipp"
python3 "$src/tools/porttypes_to_source.py" "$src/data" > "$tools/cv-porttypes.ipp"
python3 "$src/tools/mux_to_source.py" enum "$src/data" > "$tools/cv-bmuxtypes.ipp"
python3 "$src/tools/mux_to_source.py" mux "$src/data" > "$lib/cv-bmux-data.cc"
python3 "$src/tools/models_to_source.py" "$src/data" > "$lib/cv-models.cc"

cxxflags="-std=c++14 -O2 -Wall -I$src/generator -I$src/libmistral -I$tools -I$xz/src/liblzma/api"
g++ $cxxflags \
  "$src/generator/prefixtree.cc" "$src/generator/io.cc" \
  "$src/generator/nodes.cc" "$src/generator/routes.cc" \
  "$src/generator/rdriver.cc" "$src/generator/lines.cc" \
  "$src/generator/drivers.cc" "$src/generator/p2r.cc" \
  "$src/generator/p2p.cc" "$src/generator/inv.cc" \
  "$src/generator/one.cc" "$src/generator/dcram.cc" \
  "$src/generator/hps.cc" "$src/generator/pram.cc" \
  "$src/generator/iob.cc" "$src/generator/generator.cc" \
  "$src/libmistral/bdz-ph.cc" /usr/lib/x86_64-linux-gnu/liblzma.so.5 \
  -o "$gen/generator"

for die in e50f gx25f gt75f gt150f gt300f sx50f sx120f; do
  "$gen/generator" "$src/data" "$die" "$lib" 1
  (cd "$lib" && ld -r -b binary -o "cvd-$die-r.o" "$die-r.bin")
  python3 "$src/tools/pkg_to_source.py" "$src/data" "$die" > "$lib/cvd-$die-pkg.cc"
done
"$gen/generator" "$src/data" - "$lib" 1
(cd "$lib" && ld -r -b binary -o cv-global.o global.bin)

incs="-I$src/libmistral -I$tools -I$lib -I$xz/src/liblzma/api"
sources="
$src/libmistral/cv-bmux.cc
$src/libmistral/cv-files.cc
$src/libmistral/cv-inv.cc
$src/libmistral/cv-opt.cc
$src/libmistral/cv-pkg.cc
$src/libmistral/cv-rmux.cc
$src/libmistral/cv-rpats.cc
$src/libmistral/cyclonev.cc
$src/libmistral/bdz-ph.cc
$src/libmistral/mistral-analogsim.cc
$lib/cv-bmux-data.cc
$lib/cv-models.cc
"
for die in e50f gx25f gt75f gt150f gt300f sx50f sx120f; do
  sources="$sources
$src/libmistral/cvd-$die.cc
$lib/cvd-$die-pkg.cc"
done

objects=""
index=0
for source in $sources; do
  object="$obj/$index.o"
  g++ -std=c++14 -O2 -Wall $incs -c "$source" -o "$object"
  objects="$objects $object"
  index=$((index + 1))
done

g++ -std=c++14 -O2 -Wall $incs -c "$src/mistral-cv/main.cc" -o "$obj/main.o"
g++ "$obj/main.o" $objects "$lib"/cvd-*-r.o "$lib/cv-global.o" \
  /usr/lib/x86_64-linux-gnu/liblzma.so.5 -o "$out/mistral-cv"
echo "$out/mistral-cv"
