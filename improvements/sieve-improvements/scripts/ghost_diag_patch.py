#!/usr/bin/env python3
"""Diagnostic copy of the improvement build that counts what happens to every object the ghost re-admits.

Used only to explain the sealed Wiki loss (docs/ghost_diagnosis_protocol.md). It is never used for a verdict cell:
the study binary (build/sieve-improve) is unchanged, and every diagnostic run must reproduce that binary's saved
miss count exactly before its counters are read.

A re-admitted object (a miss whose ID the ghost remembers) is inserted already visited. Its fate is one of:
  redundant  hit before the hand first reaches it. It was inserted at the head, so plain SIEVE would also have
             kept it this long: the visited bit changed nothing for this hit.
  rescued    the hand cleared its bit (the extra lap the ghost bought), and it was then hit before eviction.
             Plain SIEVE would have evicted it at that point, so this hit is the ghost's gain.
  wasted     the hand cleared its bit and it was evicted with no hit at all. It held a slot for one extra lap,
             which pushed some other object out earlier: this is the ghost's cost.
The per-object state lives in sieve.epoch_stamp, which the pinned code reads only when aging is on (age-period-x);
the diagnostic refuses to count when aging is on. Counters print once at exit as one SIEVE_GHOST_DIAG line.

  python3 -B scripts/ghost_diag_patch.py build/improve-src build/improve-diag-src
"""
import shutil
import sys
from pathlib import Path

REL = "libCacheSim/libCacheSim/cache/eviction/Sieve.c"
MARK = "SIEVE_GHOST_DIAG"

GLOBALS = '''
/* SIEVE_GHOST_DIAG: diagnostic counters (scripts/ghost_diag_patch.py). epoch_stamp states with aging off:
 * 0 ordinary, 1 re-admitted and not yet passed by the hand, 2 re-admitted, bit cleared once, no hit yet. */
static long long diag_readmit, diag_redundant, diag_rescued, diag_wasted, diag_evict, diag_registered;
static void diag_print(void) {
  printf("SIEVE_GHOST_DIAG readmit=%lld redundant=%lld rescued=%lld wasted=%lld evictions=%lld\\n",
         diag_readmit, diag_redundant, diag_rescued, diag_wasted, diag_evict);
  fflush(stdout);
}

'''


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"anchor {label!r} found {text.count(old)} times")
    return text.replace(old, new, 1)


def patch(text: str) -> str:
    if MARK in text:
        raise SystemExit("already patched")
    text = once(text, "cache_t *Sieve_init(const common_cache_params_t ccache_params,",
                GLOBALS + "cache_t *Sieve_init(const common_cache_params_t ccache_params,", "globals")
    text = once(text, "  if (victim_k > 1) params->victim_k = (int32_t)victim_k;\n\n  return cache;",
                "  if (victim_k > 1) params->victim_k = (int32_t)victim_k;\n"
                "  if (params->age_period > 0) { ERROR(\"ghost diagnostic needs aging off\\n\"); exit(1); }\n"
                "  if (!diag_registered) { diag_registered = 1; atexit(diag_print); }\n\n  return cache;", "init")
    # hit: classify the first hit of a re-admitted object
    text = once(text, "    if (params->age_period > 0) {\n      cache_obj->sieve.epoch_stamp = (uint32_t)params->cur_epoch;\n    }\n",
                "    if (cache_obj->sieve.epoch_stamp == 1) { diag_redundant += 1; cache_obj->sieve.epoch_stamp = 0; }\n"
                "    else if (cache_obj->sieve.epoch_stamp == 2) { diag_rescued += 1; cache_obj->sieve.epoch_stamp = 0; }\n",
                "find")
    # insert: mark a re-admission
    text = once(text, "  obj->sieve.epoch_stamp =\n      params->age_period > 0 ? (uint32_t)params->cur_epoch : 0;\n",
                "  obj->sieve.epoch_stamp = (params->ghost_hit_pending || params->fp_hit_pending) ? 1 : 0;\n"
                "  if (obj->sieve.epoch_stamp == 1) diag_readmit += 1;\n", "insert")
    # hand clears a bit: a re-admitted object has now used its extra lap
    text = once(text, "    obj->sieve.freq -= 1;\n    obj = obj->queue.prev == NULL ? params->q_tail : obj->queue.prev;\n",
                "    obj->sieve.freq -= 1;\n    if (obj->sieve.epoch_stamp == 1) obj->sieve.epoch_stamp = 2;\n"
                "    obj = obj->queue.prev == NULL ? params->q_tail : obj->queue.prev;\n", "sweep")
    text = once(text, "  params->pointer = chosen->queue.prev;\n  obj_id_t evicted_id = chosen->obj_id;\n",
                "  diag_evict += 1;\n  if (chosen->sieve.epoch_stamp == 2) diag_wasted += 1;\n"
                "  params->pointer = chosen->queue.prev;\n  obj_id_t evicted_id = chosen->obj_id;\n", "evict")
    return text


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if dst.exists():
        raise SystemExit(f"{dst} exists; refusing to overwrite")
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("_build", "build"))
    f = dst / REL
    f.write_text(patch(f.read_text()))
    print(f"patched {f}")


if __name__ == "__main__":
    main()
