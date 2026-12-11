#!/usr/bin/env bash
# Build the concurrent throughput harness (release) and a ThreadSanitizer copy for correctness checks.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
mkdir -p "$root/build/throughput"
src="$root/throughput/cache_bench.cpp"
g++ -std=c++20 -O2 -pthread -Wall -Wextra -o "$root/build/throughput/cache_bench" "$src"
g++ -std=c++20 -O1 -g -pthread -fsanitize=thread -Wall -Wextra -o "$root/build/throughput/cache_bench_tsan" "$src"
sha256sum "$root/build/throughput/cache_bench" "$root/build/throughput/cache_bench_tsan"
g++ --version | head -1
