#!/usr/bin/env bash
# Build the improvement-candidate binaries from the pinned artifact (docs/improvement_protocol.md section 2).
#   build/sieve-improve/bin/cachesim        production, used for every measured run
#   build/sieve-improve-state/bin/cachesim  per-request state line, used only by tests/test_sieve_improve.py
#
# A suffix builds into separate directories instead, so a candidate can be tested while a run is using the
# production binary:
#   scripts/build_sieve_improve.sh -pf   ->  build/sieve-improve-pf, build/sieve-improve-pf-state
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
source_dir="$root/external/NSDI24-SIEVE"
expected=0861f8261c37b8286a70449a1defb5a4749c72d2
[[ $(git -C "$source_dir" rev-parse HEAD) == "$expected" ]] || { echo 'artifact pin mismatch' >&2; exit 1; }
[[ -z $(git -C "$source_dir" status --porcelain) ]] || { echo 'artifact checkout dirty' >&2; exit 1; }
available_kib=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( available_kib >= 5 * 1024 * 1024 )) || { echo 'need at least 5 GiB available before one-job build' >&2; exit 1; }
suffix=${1:-}
name="sieve-improve${suffix}"
tree="$root/build/improve-src${suffix}"
rm -rf "$tree" "$root/build/$name" "$root/build/$name-state"
mkdir -p "$tree"
git -C "$source_dir" archive HEAD libCacheSim | tar -xf - -C "$tree"
for patch in exact-counters sieve-variants sieve-variants-round2; do
  patch --forward --batch -d "$tree" -p1 < "$root/patches/$patch.patch"
done
python3 -B "$root/scripts/improve_patch.py" "$tree"
cmake -S "$tree/libCacheSim" -B "$root/build/$name" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTS=OFF -DUSE_HUGEPAGE=OFF -DOPT_SUPPORT_ZSTD_TRACE=ON
cmake --build "$root/build/$name" --target cachesim --parallel 1
cmake -S "$tree/libCacheSim" -B "$root/build/$name-state" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTS=OFF -DUSE_HUGEPAGE=OFF -DOPT_SUPPORT_ZSTD_TRACE=ON \
  -DCMAKE_C_FLAGS=-DSIEVE_IMPROVE_STATE_DEBUG
cmake --build "$root/build/$name-state" --target cachesim --parallel 1
sha256sum "$root/build/$name/bin/cachesim" "$root/build/$name-state/bin/cachesim"
