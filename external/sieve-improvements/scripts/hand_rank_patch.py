#!/usr/bin/env python3
"""D5 (amendment 15): where in the queue does the SIEVE hand take its victims?

Applied to a copy of the ghost diagnostic tree (build/improve-diag-src), never to the study tree. For every eviction it
records the victim's rank from the head: the number of cached objects inserted after the victim, divided by the number
of cached objects at that moment (0 = newest, close to 1 = oldest). The rank is kept exactly with a Fenwick tree over
insertion order (+1 on insert, -1 on eviction or removal). It also counts victims that were never hit while cached.
Every run of this build must reproduce the study binary's miss count exactly before its counters are read.

Output, once at exit:
  SIEVE_HAND_RANK evictions=E young1=.. young5=.. young10=.. young25=.. young50=.. rank_sum=.. nohit=..
where youngP counts evictions whose rank fraction is below P%.

  python3 -B scripts/hand_rank_patch.py build/improve-diag-src build/improve-rank-src
"""
import shutil
import sys
from pathlib import Path

SIEVE = "libCacheSim/libCacheSim/cache/eviction/Sieve.c"
OBJH = "libCacheSim/libCacheSim/include/libCacheSim/cacheObj.h"
MARK = "SIEVE_HAND_RANK"

GLOBALS = r'''
/* SIEVE_HAND_RANK (scripts/hand_rank_patch.py): exact victim rank from the head via a Fenwick tree. */
static int32_t *hr_tree;          /* Fenwick tree, 1-based, over insertion sequence numbers */
static uint8_t *hr_live;          /* 1 if the object with this sequence number is cached */
static int64_t hr_cap, hr_seq, hr_n_live;
static long long hr_evict, hr_y1, hr_y5, hr_y10, hr_y25, hr_y50, hr_nohit, hr_registered;
static double hr_rank_sum;
static void hr_add(int64_t i, int32_t d) { for (; i <= hr_cap; i += i & -i) hr_tree[i] += d; }
static int64_t hr_prefix(int64_t i) { int64_t s = 0; for (; i > 0; i -= i & -i) s += hr_tree[i]; return s; }
static void hr_grow(void) {
  int64_t ncap = hr_cap == 0 ? (1 << 20) : hr_cap * 2;
  hr_live = (uint8_t *)realloc(hr_live, (size_t)(ncap + 1));
  memset(hr_live + hr_cap + 1, 0, (size_t)(ncap - hr_cap));
  free(hr_tree);
  hr_tree = (int32_t *)calloc((size_t)(ncap + 1), sizeof(int32_t));
  if (hr_tree == NULL || hr_live == NULL) { ERROR("hand rank: out of memory\n"); exit(1); }
  hr_cap = ncap;
  for (int64_t i = 1; i <= hr_cap; i++) {   /* O(n) rebuild */
    hr_tree[i] += hr_live[i];
    int64_t j = i + (i & -i);
    if (j <= hr_cap) hr_tree[j] += hr_tree[i];
  }
}
static void hr_insert(cache_obj_t *obj) {
  hr_seq += 1;
  while (hr_seq > hr_cap) hr_grow();
  obj->sieve.ins_seq = hr_seq;
  obj->sieve.was_hit = 0;
  hr_live[hr_seq] = 1;
  hr_add(hr_seq, 1);
  hr_n_live += 1;
}
static void hr_drop(cache_obj_t *obj) {
  int64_t s = obj->sieve.ins_seq;
  if (s <= 0 || s > hr_cap || !hr_live[s]) { ERROR("hand rank: unknown object\n"); abort(); }
  hr_live[s] = 0;
  hr_add(s, -1);
  hr_n_live -= 1;
}
static void hr_victim(cache_obj_t *obj) {
  int64_t after = hr_prefix(hr_seq) - hr_prefix(obj->sieve.ins_seq);
  double f = hr_n_live > 0 ? (double)after / (double)hr_n_live : 0.0;
  hr_evict += 1;
  hr_rank_sum += f;
  if (f < 0.01) hr_y1 += 1;
  if (f < 0.05) hr_y5 += 1;
  if (f < 0.10) hr_y10 += 1;
  if (f < 0.25) hr_y25 += 1;
  if (f < 0.50) hr_y50 += 1;
  if (!obj->sieve.was_hit) hr_nohit += 1;
}
static void hr_print(void) {
  printf("SIEVE_HAND_RANK evictions=%lld young1=%lld young5=%lld young10=%lld young25=%lld young50=%lld "
         "rank_sum=%.6f nohit=%lld live_end=%lld\n", hr_evict, hr_y1, hr_y5, hr_y10, hr_y25, hr_y50, hr_rank_sum,
         hr_nohit, (long long)hr_n_live);
  fflush(stdout);
}

'''


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"anchor {label!r} found {text.count(old)} times")
    return text.replace(old, new, 1)


def patch_sieve(text: str) -> str:
    if MARK in text:
        raise SystemExit("already patched")
    if "SIEVE_GHOST_DIAG" not in text:
        raise SystemExit("apply to the ghost diagnostic tree (build/improve-diag-src)")
    text = once(text, "cache_t *Sieve_init(const common_cache_params_t ccache_params,",
                GLOBALS + "cache_t *Sieve_init(const common_cache_params_t ccache_params,", "globals")
    text = once(text, "  if (!diag_registered) { diag_registered = 1; atexit(diag_print); }\n",
                "  if (!diag_registered) { diag_registered = 1; atexit(diag_print); }\n"
                "  if (!hr_registered) { hr_registered = 1; atexit(hr_print); }\n", "init")
    text = once(text, "    if (cache_obj->sieve.epoch_stamp == 1) { diag_redundant += 1;",
                "    cache_obj->sieve.was_hit = 1;\n    if (cache_obj->sieve.epoch_stamp == 1) { diag_redundant += 1;",
                "hit")
    text = once(text, "  if (obj->sieve.epoch_stamp == 1) diag_readmit += 1;\n",
                "  if (obj->sieve.epoch_stamp == 1) diag_readmit += 1;\n  hr_insert(obj);\n", "insert")
    text = once(text, "  params->pointer = chosen->queue.prev;\n  obj_id_t evicted_id = chosen->obj_id;\n",
                "  hr_victim(chosen);\n  hr_drop(chosen);\n"
                "  params->pointer = chosen->queue.prev;\n  obj_id_t evicted_id = chosen->obj_id;\n", "evict")
    text = once(text, "  remove_obj_from_list(&params->q_head, &params->q_tail, obj_to_remove);\n"
                      "  cache_remove_obj_base(cache, obj_to_remove, true);\n",
                "  hr_drop(obj_to_remove);\n"
                "  remove_obj_from_list(&params->q_head, &params->q_tail, obj_to_remove);\n"
                "  cache_remove_obj_base(cache, obj_to_remove, true);\n", "remove")
    return text


def patch_objh(text: str) -> str:
    return once(text, "  uint32_t epoch_stamp;  // used only when age-period-x > 0\n} __attribute__((packed)) Sieve_obj_params_t;",
                "  uint32_t epoch_stamp;  // used only when age-period-x > 0\n"
                "  int64_t ins_seq;       // SIEVE_HAND_RANK: insertion sequence number\n"
                "  uint8_t was_hit;       // SIEVE_HAND_RANK: hit since insertion\n"
                "} __attribute__((packed)) Sieve_obj_params_t;", "objh")


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if dst.exists():
        raise SystemExit(f"{dst} exists; refusing to overwrite")
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("_build", "build"))
    (dst / SIEVE).write_text(patch_sieve((dst / SIEVE).read_text()))
    (dst / OBJH).write_text(patch_objh((dst / OBJH).read_text()))
    print(f"patched {dst / SIEVE} and {dst / OBJH}")


if __name__ == "__main__":
    main()
