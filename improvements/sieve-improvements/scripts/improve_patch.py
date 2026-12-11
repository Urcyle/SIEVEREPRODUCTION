#!/usr/bin/env python3
"""Apply the improvement-candidate implementation (docs/improvement_protocol.md section 2) to a clean artifact tree.

Kept as a script rather than as loose edits so the implementation is reproducible from tracked files: the C source
it produces is build output, and build output is gitignored. Run it on a tree that already has exact-counters,
sieve-variants and sieve-variants-round2 applied.

  python3 -B scripts/improve_patch.py build/improve-base

It is deliberately idempotent-hostile: it refuses to run twice on the same tree, so a partial application cannot be
mistaken for a complete one.
"""
import sys
from pathlib import Path

MARKER = "SIEVE_IMPROVEMENT_CANDIDATES"
RING = '''/* -------------------------------------------------------------------------------------------
 * Improvement candidates (docs/improvement_protocol.md section 2). Every one is off by default and its off
 * setting must reproduce plain SIEVE bit for bit:
 *   ghost-fp=g         a direct-mapped table of floor(g*C) ID fingerprints of recently evicted objects; a miss
 *                      whose fingerprint is present is inserted already visited, and the entry is consumed
 *   ghost-adapt=lo:hi  the usable part of that table moves between lo and hi of its size, driven by the
 *                      measured rate at which a fingerprint hit is followed by a real hit
 *   victim-k=k         at eviction, when the hand's first unvisited victim is remembered, consider the next
 *                      k-1 unvisited objects and take the first one that is not; k=1 is exactly SIEVE
 *   probation=a        a FIFO probationary segment of floor(a*C) objects in front of the SIEVE queue: a miss
 *                      enters it unvisited, a hit inside it promotes to the main queue already visited, and
 *                      while the main queue is at its own share the segment's oldest object is the victim, so
 *                      a one-hit wonder never displaces a retained object; a=0 is exactly SIEVE
 * The fingerprint width matters: a 16-bit value gave a ~9% false-positive rate at a 6,000-entry table, and every
 * false positive inserts an object visited that should not be, which measured worse than plain SIEVE. 32 bits makes
 * it about 1e-6 at the same size. State: 4 bytes plus one occupancy bit per remembered object, against 8 bytes plus
 * a hash-table entry for the ID-table ghost.
 * ------------------------------------------------------------------------------------------- */
typedef struct {
  uint32_t *slot;
  uint8_t *used;
  int64_t cap;
  int64_t limit;
  int64_t n;
} fp_table_t;

'''

FIELDS = '''
  /* improvement candidates; all inert unless their parameter is given */
  fp_table_t fp;
  int32_t fp_adapt;
  double fp_lo, fp_hi;
  int64_t fp_limit;
  int64_t fp_hits;
  int64_t fp_confirmed;
  int64_t fp_window;
  int64_t fp_window_left;
  bool fp_hit_pending;
  bool fp_confirm_pending;
  int32_t victim_k;
  int64_t k_probe;
  int64_t k_switch;
  /* probation (pf): a FIFO segment in front of the main queue. Probationary objects live in their own
   * list built from the same queue links, because an object is only ever in one of the two lists, and
   * membership is the low bit of freq being clear while bit 1 is set (freq == 2). With pf_cap == 0 the
   * segment is never touched and every code path below is the original SIEVE one. */
  cache_obj_t *pf_head;
  cache_obj_t *pf_tail;
  int64_t pf_cap;
  int64_t pf_count;
  int64_t pf_promote;
  int64_t pf_demote;
'''

DECLS = '''static void fp_table_init(fp_table_t *table, int64_t cap);
static void fp_table_free(fp_table_t *table);
static uint32_t fp_of(obj_id_t id);
static void fp_table_push(fp_table_t *table, obj_id_t id);
static bool fp_table_take(fp_table_t *table, obj_id_t id);
static bool fp_table_peek(fp_table_t *table, obj_id_t id);
static void fp_set_limit(Sieve_params_t *params, int64_t limit);
static void Sieve_parse_improve(const char *params, double *fp_ratio, double *fp_lo, double *fp_hi,
                                int64_t *victim_k, double *probation);

'''

INIT_DECL = '''  double fp_ratio = 0, fp_lo = 0, fp_hi = 0;
  int64_t victim_k = 1;
  double probation = 0;
  if (cache_specific_params != NULL) {
    Sieve_parse_improve(cache_specific_params, &fp_ratio, &fp_lo, &fp_hi, &victim_k, &probation);
  }
  if (probation > 0) {
    int64_t cap = (int64_t)(probation * (double)ccache_params.cache_size);
    params->pf_cap = cap < 1 ? 1 : cap;
  }
  if (fp_ratio > 0) {
    int64_t cap = (int64_t)(fp_ratio * (double)ccache_params.cache_size);
    fp_table_init(&params->fp, cap < 1 ? 1 : cap);
    params->fp_limit = params->fp.cap;
    if (fp_hi > 0) {
      params->fp_adapt = 1;
      params->fp_lo = fp_lo < 0 ? 0 : (fp_lo > 1 ? 1 : fp_lo);
      params->fp_hi = fp_hi > 1 ? 1 : fp_hi;
      if (params->fp_hi < params->fp_lo) {
        ERROR("Sieve ghost-adapt needs lo <= hi\\n");
        exit(1);
      }
      fp_set_limit(params, (int64_t)(params->fp_lo * (double)params->fp.cap));
      if (params->fp_limit < 1) fp_set_limit(params, 1);
      params->fp_window = (int64_t)ccache_params.cache_size;
      if (params->fp_window < 1) params->fp_window = 1;
      params->fp_window_left = params->fp_window;
    }
  }
  if (victim_k > 1) params->victim_k = (int32_t)victim_k;

'''

FREE = '''  fp_table_free(&params->fp);
'''

# An object can only be in one list, so a removal has to pick the right one: a probationary object is
# in the segment, everything else is in the main queue. The pinned code assumed one list.
REMOVE_OBJ = '''  if (params->pf_cap > 0 && obj_to_remove->sieve.freq == 2) {
    remove_obj_from_list(&params->pf_head, &params->pf_tail, obj_to_remove);
    params->pf_count -= 1;
    cache_remove_obj_base(cache, obj_to_remove, true);
    return;
  }
'''

# The simulator never frees its caches, so a diagnostic in Sieve_free would never run. Expose the victim-k counters
# through a callable hook instead, which sim.c invokes while writing the counter line.
HOOK = '''
/* How often the victim-k rule actually changed the victim, for the study report. Returns 0 when the rule is off. */
int64_t Sieve_improve_k_probe(const cache_t *cache) {
  if (cache == NULL || cache->eviction_params == NULL) return -1;
  const Sieve_params_t *params = (const Sieve_params_t *)cache->eviction_params;
  if (params->victim_k <= 1) return -1;
  return params->k_probe;
}

int64_t Sieve_improve_k_switch(const cache_t *cache) {
  if (cache == NULL || cache->eviction_params == NULL) return -1;
  const Sieve_params_t *params = (const Sieve_params_t *)cache->eviction_params;
  if (params->victim_k <= 1) return -1;
  return params->k_switch;
}
'''

GET_BEFORE = '''  params->fp_hit_pending = false;
  if (params->fp.cap > 0 && fp_table_take(&params->fp, req->obj_id)) {
    params->fp_hit_pending = true;
    params->fp_hits += 1;
  }
  bool this_ring_hit = params->fp_hit_pending;
  bool ck_hit = cache_get_base(cache, req);
'''

GET_AFTER = '''  if (params->fp_adapt) {
    if (ck_hit && params->fp_confirm_pending) params->fp_confirmed += 1;
    params->fp_confirm_pending = this_ring_hit;
    if (params->fp_window_left > 0) params->fp_window_left -= 1;
    if (params->fp_window_left <= 0 && params->fp_hits > 0) {
      int64_t lo = (int64_t)(params->fp_lo * (double)params->fp.cap);
      int64_t hi = (int64_t)(params->fp_hi * (double)params->fp.cap);
      if (lo < 1) lo = 1;
      if (hi < lo) hi = lo;
      int64_t limit = params->fp_limit;
      if (params->fp_confirmed * 2 >= params->fp_hits) {
        limit += limit >> 3;
        if (limit > hi) limit = hi;
      } else {
        limit -= limit >> 2;
        if (limit < lo) limit = lo;
      }
      fp_set_limit(params, limit);
      params->fp_hits = 0;
      params->fp_confirmed = 0;
      params->fp_window_left = params->fp_window;
    }
  }
'''

INSERT = '''  if (params->pf_cap > 0) {
    /* probation: the object enters the FRONT SEGMENT unvisited, and it must not also be linked into the main
     * queue: an object lives in exactly one list, and being in both corrupts both. freq == 2 marks segment
     * membership (bit 0 clear, bit 1 set); a promoted object carries freq == 1 like any visited entry.
     * The main queue is untouched, so a one-hit wonder never displaces an object that was already retained. */
    obj->sieve.freq = 2;
    prepend_obj_to_head(&params->pf_head, &params->pf_tail, obj);
    params->pf_count += 1;
    while (params->pf_count > params->pf_cap && params->pf_tail != NULL) {
      cache_obj_t *demoted = params->pf_tail;
      remove_obj_from_list(&params->pf_head, &params->pf_tail, demoted);
      params->pf_count -= 1;
      params->pf_demote += 1;
      demoted->sieve.freq = 0;
      prepend_obj_to_head(&params->q_head, &params->q_tail, demoted);
    }
  } else {
    prepend_obj_to_head(&params->q_head, &params->q_tail, obj);
    obj->sieve.freq = (params->ghost_hit_pending || params->fp_hit_pending) ? 1 : 0;
  }
'''

FIND = '''  if (cache_obj != NULL && update_cache && params->pf_cap > 0 && cache_obj->sieve.freq == 2) {
    /* probation: a second request while still in the front segment promotes the object to the main
     * queue, marked visited, so the hand gives it one more round. It is not promoted twice: after this
     * its freq is 1 and the ordinary hit rule below applies. */
    remove_obj_from_list(&params->pf_head, &params->pf_tail, cache_obj);
    params->pf_count -= 1;
    params->pf_promote += 1;
    prepend_obj_to_head(&params->q_head, &params->q_tail, cache_obj);
  }
'''

EVICT_PROBATION = '''  /* probation: the segment's oldest object is the victim while the segment is full, so a run of one-hit
   * wonders recycles itself instead of walking the hand through the retained queue. When the segment is below
   * its cap the ordinary SIEVE hand decides, exactly as before. This must be decided BEFORE the hand walk:
   * when every resident object is in the segment there is no main queue at all, so the walk would follow a
   * NULL q_tail. It also returns before any visited bit in the main queue is cleared, because no main-queue
   * object is being examined for this eviction. */
  if (params->pf_cap > 0 && params->pf_tail != NULL &&
      (params->pf_count >= params->pf_cap || params->q_tail == NULL)) {
    cache_obj_t *victim = params->pf_tail;
    remove_obj_from_list(&params->pf_head, &params->pf_tail, victim);
    params->pf_count -= 1;
    obj_id_t probation_id = victim->obj_id;
    cache_evict_base(cache, victim, true);
    if (params->ghost.map != NULL) idset_push(&params->ghost, probation_id);
    if (params->fp.cap > 0) fp_table_push(&params->fp, probation_id);
    return;
  }

'''

EVICT = '''  /* victim-k: only when the hand's own first unvisited victim is one the fingerprint table remembers does this
   * look further, and then it takes the first unvisited object the table does not remember. With k<=1, an absent
   * table, or an unremembered victim, the choice is exactly SIEVE's. */
  cache_obj_t *chosen = obj;
  if (params->victim_k > 1 && params->fp.cap > 0 && fp_table_peek(&params->fp, obj->obj_id)) {
    params->k_probe += 1;
    int32_t seen = 1;
    cache_obj_t *probe = obj->queue.prev == NULL ? params->q_tail : obj->queue.prev;
    while (seen < params->victim_k && probe != NULL && probe != obj) {
      if (probe->sieve.freq == 0) {
        seen += 1;
        if (!fp_table_peek(&params->fp, probe->obj_id)) {
          chosen = probe;
          params->k_switch += 1;
          break;
        }
      }
      probe = probe->queue.prev == NULL ? params->q_tail : probe->queue.prev;
    }
  }

  params->pointer = chosen->queue.prev;
  obj_id_t evicted_id = chosen->obj_id;
  remove_obj_from_list(&params->q_head, &params->q_tail, chosen);
  cache_evict_base(cache, chosen, true);
  if (params->ghost.map != NULL) idset_push(&params->ghost, evicted_id);
  if (params->fp.cap > 0) fp_table_push(&params->fp, evicted_id);
'''

RING_IMPL = '''/* ------------------------------------------------ fingerprint table */

static uint32_t fp_of(obj_id_t id) {
  uint64_t x = (uint64_t)id;
  x ^= x >> 33;
  x *= 0xff51afd7ed558ccdULL;
  x ^= x >> 33;
  x *= 0xc4ceb9fe1a85ec53ULL;
  x ^= x >> 33;
  return (uint32_t)(x ^ (x >> 32));
}

static void fp_table_init(fp_table_t *table, int64_t cap) {
  memset(table, 0, sizeof(*table));
  table->cap = cap;
  table->limit = cap;
  table->slot = (uint32_t *)calloc((size_t)cap, sizeof(uint32_t));
  table->used = (uint8_t *)calloc((size_t)cap, sizeof(uint8_t));
  if (table->slot == NULL || table->used == NULL) {
    ERROR("Sieve ghost-fp could not allocate %lld entries\\n", (long long)cap);
    exit(1);
  }
}

static void fp_table_free(fp_table_t *table) {
  free(table->slot);
  free(table->used);
  memset(table, 0, sizeof(*table));
}

/* The bucket comes from the allocated size, never from the current limit, so shrinking the usable part cannot
 * remap the entries that stay live. This is what makes the adaptive rule safe. */
static inline int64_t fp_bucket(const fp_table_t *table, uint32_t fp) {
  return (int64_t)(fp % (uint32_t)table->cap);
}

static void fp_table_push(fp_table_t *table, obj_id_t id) {
  if (table->limit <= 0) return;
  uint32_t fp = fp_of(id);
  int64_t b = fp_bucket(table, fp);
  if (b >= table->limit) return;
  if (!table->used[b]) table->n += 1;
  table->slot[b] = fp;
  table->used[b] = 1;
}

static bool fp_table_peek(fp_table_t *table, obj_id_t id) {
  if (table->limit <= 0) return false;
  uint32_t fp = fp_of(id);
  int64_t b = fp_bucket(table, fp);
  return table->used[b] && table->slot[b] == fp;
}

static bool fp_table_take(fp_table_t *table, obj_id_t id) {
  if (table->limit <= 0) return false;
  uint32_t fp = fp_of(id);
  int64_t b = fp_bucket(table, fp);
  if (table->used[b] && table->slot[b] == fp) {
    table->used[b] = 0;
    table->n -= 1;
    return true;
  }
  return false;
}

static void fp_set_limit(Sieve_params_t *params, int64_t limit) {
  fp_table_t *table = &params->fp;
  if (table->cap <= 0) return;
  if (limit < 1) limit = 1;
  if (limit > table->cap) limit = table->cap;
  if (limit < table->limit) {
    int64_t dropped = 0;
    for (int64_t i = limit; i < table->cap; i++) {
      if (table->used[i]) {
        table->used[i] = 0;
        dropped += 1;
      }
    }
    table->n -= dropped;
  }
  table->limit = limit;
  params->fp_limit = limit;
}

static void Sieve_parse_improve(const char *cache_specific_params, double *fp_ratio, double *fp_lo, double *fp_hi,
                                int64_t *victim_k, double *probation) {
  char *params_str = strdup(cache_specific_params);
  char *old_params_str = params_str;
  while (params_str != NULL && params_str[0] != '\\0') {
    char *key = strsep((char **)&params_str, "=");
    char *value = strsep((char **)&params_str, ",");
    while (params_str != NULL && *params_str == ' ') params_str++;
    if (strcasecmp(key, "ghost-fp") == 0) {
      *fp_ratio = strtod(value, NULL);
      if (*fp_ratio < 0) {
        ERROR("Sieve ghost-fp must be non-negative\\n");
        exit(1);
      }
    } else if (strcasecmp(key, "ghost-adapt") == 0) {
      char *sep = value == NULL ? NULL : strchr(value, ':');
      if (sep == NULL) {
        ERROR("Sieve ghost-adapt needs lo:hi\\n");
        exit(1);
      }
      *sep = '\\0';
      *fp_lo = strtod(value, NULL);
      *fp_hi = strtod(sep + 1, NULL);
      if (*fp_lo < 0 || *fp_hi < 0 || *fp_hi < *fp_lo) {
        ERROR("Sieve ghost-adapt needs 0 <= lo <= hi\\n");
        exit(1);
      }
    } else if (strcasecmp(key, "victim-k") == 0) {
      long k = strtol(value, NULL, 10);
      if (k < 1 || k > 64) {
        ERROR("Sieve victim-k must be in [1,64]\\n");
        exit(1);
      }
      *victim_k = k;
    } else if (strcasecmp(key, "probation") == 0) {
      *probation = strtod(value, NULL);
      if (*probation < 0 || *probation > 1) {
        ERROR("Sieve probation must be in [0,1]\\n");
        exit(1);
      }
    }
  }
  /* ghost-adapt is meaningless without a table to size */
  if (*fp_hi > 0 && *fp_ratio <= 0) {
    ERROR("Sieve ghost-adapt needs ghost-fp\\n");
    exit(1);
  }
  free(old_params_str);
}

'''

ALLOW = '''    } else if (strcasecmp(key, "ghost-fp") == 0 || strcasecmp(key, "ghost-adapt") == 0 ||
               strcasecmp(key, "victim-k") == 0 || strcasecmp(key, "probation") == 0) {
      /* consumed by Sieve_parse_improve */
    } else if (strcasecmp(key, "print") == 0) {'''

DEBUG = '''#ifdef SIEVE_IMPROVE_STATE_DEBUG
  /* One line per request, emitted after this request's find/evict/insert, so it reports the complete state this
   * request left behind. Compared request by request with sieve_repro/improve.py in tests/test_sieve_improve.py. */
  if (params->req_idx > 0) {
    fprintf(stderr, "SIEVE_IMPROVE_STATE hit=%d hand=", ck_hit ? 1 : 0);
    if (params->pointer == NULL) fprintf(stderr, "none");
    else fprintf(stderr, "%llu", (unsigned long long)params->pointer->obj_id);
    fprintf(stderr, " queue=");
    for (cache_obj_t *o = params->q_head; o != NULL; o = o->queue.next)
      fprintf(stderr, "%s%llu:%d", o == params->q_head ? "" : ",", (unsigned long long)o->obj_id, o->sieve.freq);
    fprintf(stderr, " fp=");
    if (params->fp.cap > 0) {
      int first = 1;
      for (int64_t i = 0; i < params->fp.cap; i++)
        if (params->fp.used[i]) {
          fprintf(stderr, "%s%u", first ? "" : ",", (unsigned)params->fp.slot[i]);
          first = 0;
        }
    }
    fprintf(stderr, " limit=%lld hits=%lld confirmed=%lld pf=", (long long)params->fp_limit,
            (long long)params->fp_hits, (long long)params->fp_confirmed);
    for (cache_obj_t *o = params->pf_head; o != NULL; o = o->queue.next)
      fprintf(stderr, "%s%llu", o == params->pf_head ? "" : ",", (unsigned long long)o->obj_id);
    fprintf(stderr, " pf_cap=%lld pf_count=%lld promote=%lld demote=%lld\\n",
            (long long)params->pf_cap, (long long)params->pf_count,
            (long long)params->pf_promote, (long long)params->pf_demote);
  }
#endif
'''


SIM_DECL = '''/* Improvement-study diagnostics (docs/improvement_protocol.md). Declared weak so a build of the pinned artifact
 * without the improvement patch still links. */
extern int64_t Sieve_improve_k_probe(const cache_t *cache) __attribute__((weak));
extern int64_t Sieve_improve_k_switch(const cache_t *cache) __attribute__((weak));

'''

SIM_PRINT = '''
  if (getenv("SIEVE_IMPROVE_K") != NULL && Sieve_improve_k_probe != NULL) {
    printf("SIEVE_IMPROVE_K probe=%lld switch=%lld\\n",
           (long long)Sieve_improve_k_probe(cache), (long long)Sieve_improve_k_switch(cache));
  }
'''


def patch_sim(text: str) -> str:
    """Wire the victim-k counters into the counter line, gated on SIEVE_IMPROVE_K."""
    old = "void simulate(reader_t *reader, cache_t *cache, int report_interval,"
    if old not in text:
        raise SystemExit("sim anchor not found: simulate signature")
    text = text.replace(old, SIM_DECL + old, 1)
    old = "         (unsigned long long)req_byte, (unsigned long long)miss_byte);"
    if text.count(old) != 1:
        raise SystemExit(f"sim counter anchor not unique ({text.count(old)}x)")
    return text.replace(old, old + SIM_PRINT, 1)


def patch(text: str) -> str:
    def once(old: str, new: str, label: str) -> str:
        nonlocal text
        if old not in text:
            raise SystemExit(f"anchor not found: {label}")
        text = text.replace(old, new, 1)
        return text

    once("typedef struct {\n  cache_obj_t *q_head;", RING + "typedef struct {\n  cache_obj_t *q_head;", "ring type")
    once("  bool ghost_hit_pending;\n} Sieve_params_t;", "  bool ghost_hit_pending;\n" + FIELDS + "} Sieve_params_t;",
         "params fields")
    once("static bool Sieve_can_insert(cache_t *cache, const request_t *req);\n",
         "static bool Sieve_can_insert(cache_t *cache, const request_t *req);\n" + DECLS, "declarations")
    once("  if (age_mult > 0) {\n    params->age_period = age_mult * (int64_t)ccache_params.cache_size;\n"
         "    if (params->age_period < 1) params->age_period = 1;\n  }\n\n  return cache;",
         "  if (age_mult > 0) {\n    params->age_period = age_mult * (int64_t)ccache_params.cache_size;\n"
         "    if (params->age_period < 1) params->age_period = 1;\n  }\n" + INIT_DECL + "  return cache;",
         "init")
    once("static void Sieve_free(cache_t *cache) {\n  Sieve_params_t *params = (Sieve_params_t *)cache->eviction_params;\n",
         "static void Sieve_free(cache_t *cache) {\n  Sieve_params_t *params = (Sieve_params_t *)cache->eviction_params;\n"
         + FREE, "free")
    once("  bool ck_hit = cache_get_base(cache, req);", GET_BEFORE + GET_AFTER,
         "get")
    once("  cache_obj_t *cache_obj = cache_find_base(cache, req, update_cache);\n"
         "  if (cache_obj != NULL && update_cache) {",
         "  cache_obj_t *cache_obj = cache_find_base(cache, req, update_cache);\n" + FIND +
         "  if (cache_obj != NULL && update_cache) {", "find promotion")
    once("  prepend_obj_to_head(&params->q_head, &params->q_tail, obj);\n"
         "  obj->sieve.freq = params->ghost_hit_pending ? 1 : 0;", INSERT, "insert")
    once("static void Sieve_evict(cache_t *cache, const request_t *req) {\n"
         "  Sieve_params_t *params = cache->eviction_params;\n",
         "static void Sieve_evict(cache_t *cache, const request_t *req) {\n"
         "  Sieve_params_t *params = cache->eviction_params;\n" + EVICT_PROBATION,
         "evict probation first")
    once("  params->pointer = obj->queue.prev;\n  obj_id_t evicted_id = obj->obj_id;\n"
         "  remove_obj_from_list(&params->q_head, &params->q_tail, obj);\n"
         "  cache_evict_base(cache, obj, true);\n  if (params->ghost.map != NULL) idset_push(&params->ghost, evicted_id);\n",
         EVICT, "evict")
    once("static void Sieve_remove_obj(cache_t *cache, cache_obj_t *obj_to_remove) {\n"
         "  DEBUG_ASSERT(obj_to_remove != NULL);\n"
         "  Sieve_params_t *params = cache->eviction_params;\n",
         "static void Sieve_remove_obj(cache_t *cache, cache_obj_t *obj_to_remove) {\n"
         "  DEBUG_ASSERT(obj_to_remove != NULL);\n"
         "  Sieve_params_t *params = cache->eviction_params;\n" + REMOVE_OBJ, "remove picks the list")
    once("static void idset_init(id_set_t *set, int64_t cap) {", RING_IMPL + "static void idset_init(id_set_t *set, int64_t cap) {",
         "ring implementation")
    once('    } else if (strcasecmp(key, "print") == 0) {', ALLOW, "parameter allow list")
    once('  fprintf(stderr, "\\n");\n#endif\n  return ck_hit;\n}',
         '  fprintf(stderr, "\\n");\n#endif\n' + DEBUG + "  return ck_hit;\n}", "state debug")
    once("static void Sieve_verify(cache_t *cache) {", HOOK + "static void Sieve_verify(cache_t *cache) {", "hook")
    if MARKER in text:
        raise SystemExit("tree already patched")
    return text.replace("#include <strings.h>", "#include <strings.h>\n\n/* " + MARKER + " */", 1)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    source = Path(sys.argv[1]) / "libCacheSim/libCacheSim/cache/eviction/Sieve.c"
    if not source.exists():
        source = Path(sys.argv[1]) / "libCacheSim/cache/eviction/Sieve.c"
    if not source.exists():
        raise SystemExit(f"no Sieve.c under {sys.argv[1]}")
    text = source.read_text()
    if MARKER in text:
        raise SystemExit("this tree already carries the improvement patch")
    source.write_text(patch(text))
    sims = [Path(sys.argv[1]) / "libCacheSim/libCacheSim/bin/cachesim/sim.c",
            Path(sys.argv[1]) / "libCacheSim/bin/cachesim/sim.c"]
    sim = next((p for p in sims if p.exists()), None)
    if sim is None:
        raise SystemExit(f"no cachesim sim.c under {sys.argv[1]}")
    sim.write_text(patch_sim(sim.read_text()))
    print(f"patched {source}")
    print(f"patched {sim}")


if __name__ == "__main__":
    main()
