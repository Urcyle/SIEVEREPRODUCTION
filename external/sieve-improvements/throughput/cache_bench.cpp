// Concurrent cache throughput harness: an independent implementation study.
//
// NOT the paper's CacheLib prototype. It compares three eviction policies on one shared
// hash table with striped spinlocks and a preallocated node pool:
//   lru_strict   one global lock around every operation (classic strict LRU)
//   lru_trylock  hits promote only if the LRU lock is free (skip promotion when contended)
//   sieve        hits only set an atomic visited flag under the bucket lock; the queue lock is
//                taken on misses only
// See docs/throughput_protocol.md. Lock order is always queue-lock -> bucket-lock; a hit path
// never takes the queue lock while holding a bucket lock (except lru_strict, which takes the
// queue lock first), so there is no inversion.

#include <algorithm>
#include <atomic>
#include <barrier>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <memory>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include <pthread.h>
#include <sched.h>

namespace {

constexpr uint64_t kNoKey = ~0ULL;

inline uint64_t mix(uint64_t x) {  // splitmix64 finalizer
  x += 0x9e3779b97f4a7c15ULL;
  x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
  x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
  return x ^ (x >> 31);
}

inline void cpu_relax() {
#if defined(__x86_64__)
  __builtin_ia32_pause();
#endif
}

class SpinLock {
 public:
  void lock() {
    while (flag_.exchange(true, std::memory_order_acquire)) {
      while (flag_.load(std::memory_order_relaxed)) cpu_relax();
    }
  }
  bool try_lock() { return !flag_.exchange(true, std::memory_order_acquire); }
  void unlock() { flag_.store(false, std::memory_order_release); }

 private:
  std::atomic<bool> flag_{false};
};

struct alignas(64) Node {
  uint64_t key = kNoKey;
  Node* hnext = nullptr;        // hash chain
  Node* toward_head = nullptr;  // queue/list neighbour toward the newest end
  Node* toward_tail = nullptr;  // toward the oldest end
  std::atomic<uint8_t> visited{0};  // SIEVE: visited bit. S3-FIFO: frequency counter capped at 3
  uint8_t seg = 0;                  // S3-FIFO only: 0 small queue, 1 main queue (guarded by the queue lock)
};

// ---- amendment 15 D1: ghost structures (all guarded by the owning cache's queue lock) ----

// The fingerprint and bucket rule of libCacheSim's Sieve ghost-fp (build/improve-src Sieve.c: fp_of, fp_bucket).
inline uint32_t fp_of(uint64_t x) {
  x ^= x >> 33;
  x *= 0xff51afd7ed558ccdULL;
  x ^= x >> 33;
  x *= 0xc4ceb9fe1a85ec53ULL;
  x ^= x >> 33;
  return static_cast<uint32_t>(x ^ (x >> 32));
}

// Direct-mapped table of 32-bit fingerprints: an eviction overwrites its bucket, a hit consumes the entry.
class FpTable {
 public:
  explicit FpTable(size_t cap) : cap_(cap), slot_(cap, 0), used_(cap, 0) {}
  bool take(uint64_t id) {
    if (cap_ == 0) return false;
    const uint32_t f = fp_of(id);
    const size_t b = f % static_cast<uint32_t>(cap_);
    if (used_[b] && slot_[b] == f) { used_[b] = 0; return true; }
    return false;
  }
  void push(uint64_t id) {
    if (cap_ == 0) return;
    const uint32_t f = fp_of(id);
    const size_t b = f % static_cast<uint32_t>(cap_);
    slot_[b] = f;
    used_[b] = 1;
  }

 private:
  size_t cap_;
  std::vector<uint32_t> slot_;
  std::vector<uint8_t> used_;
};

// Exact-ID FIFO with removal, as libCacheSim's S3-FIFO ghost (a FIFO cache of IDs of floor(0.9*C) entries):
// insert evicts the oldest live entry when full; a ghost hit removes the entry and frees its space.
// Open addressing (linear probing, backward-shift deletion) maps id -> insertion sequence; a deque keeps the order,
// and entries removed early stay in it as stale records until they reach the front.
class GhostIds {
 public:
  explicit GhostIds(size_t cap) : cap_(cap) {
    size_t n = 16;
    while (n < cap * 2 + 2) n <<= 1;
    mask_ = n - 1;
    keys_.assign(n, kNoKey);
    seqs_.assign(n, 0);
  }
  bool remove(uint64_t id) {
    if (cap_ == 0) return false;
    size_t i = find_slot(id);
    if (keys_[i] != id) return false;
    erase_at(i);
    --live_;
    return true;
  }
  void insert(uint64_t id) {
    if (cap_ == 0) return;
    if (keys_[find_slot(id)] == id) return;  // already remembered: a FIFO hit changes nothing
    while (live_ >= cap_) {                  // evict the oldest live entry
      auto [old, s] = order_.front();
      order_.pop_front();
      size_t i = find_slot(old);
      if (keys_[i] == old && seqs_[i] == s) { erase_at(i); --live_; }
    }
    size_t i = find_slot(id);
    keys_[i] = id;
    seqs_[i] = ++seq_;
    order_.emplace_back(id, seq_);
    ++live_;
  }

 private:
  size_t find_slot(uint64_t id) const {
    size_t i = mix(id) & mask_;
    while (keys_[i] != kNoKey && keys_[i] != id) i = (i + 1) & mask_;
    return i;
  }
  void erase_at(size_t i) {
    size_t j = i;
    for (;;) {
      j = (j + 1) & mask_;
      if (keys_[j] == kNoKey) break;
      size_t home = mix(keys_[j]) & mask_;
      // move j back to i if its home is not cyclically in (i, j]
      if ((j > i && (home <= i || home > j)) || (j < i && (home <= i && home > j))) {
        keys_[i] = keys_[j];
        seqs_[i] = seqs_[j];
        i = j;
      }
    }
    keys_[i] = kNoKey;
  }
  size_t cap_, mask_ = 0, live_ = 0;
  uint64_t seq_ = 0;
  std::vector<uint64_t> keys_, seqs_;
  std::deque<std::pair<uint64_t, uint64_t>> order_;
};

struct Bucket {
  SpinLock lock;
  Node* head = nullptr;
};

class HashTable {
 public:
  explicit HashTable(size_t capacity) {
    size_t n = 1;
    while (n < capacity * 2) n <<= 1;
    mask_ = n - 1;
    buckets_ = std::make_unique<Bucket[]>(n);
  }
  Bucket& bucket(uint64_t key) { return buckets_[mix(key) & mask_]; }
  static Node* find(Bucket& b, uint64_t key) {
    for (Node* n = b.head; n != nullptr; n = n->hnext)
      if (n->key == key) return n;
    return nullptr;
  }
  static void insert(Bucket& b, Node* n) {
    n->hnext = b.head;
    b.head = n;
  }
  size_t entries() const {  // single-threaded use only (invariant checks)
    size_t total = 0;
    for (size_t i = 0; i <= mask_; ++i)
      for (Node* n = buckets_[i].head; n != nullptr; n = n->hnext) ++total;
    return total;
  }
  static void erase(Bucket& b, Node* n) {
    Node** link = &b.head;
    while (*link != n) link = &(*link)->hnext;
    *link = n->hnext;
    n->hnext = nullptr;
  }

 private:
  size_t mask_;
  std::unique_ptr<Bucket[]> buckets_;
};

// Intrusive doubly linked queue, head = newest.
struct Queue {
  Node* head = nullptr;
  Node* tail = nullptr;
  size_t size = 0;
  void push_head(Node* n) {
    n->toward_head = nullptr;
    n->toward_tail = head;
    if (head) head->toward_head = n;
    head = n;
    if (!tail) tail = n;
    ++size;
  }
  void unlink(Node* n) {
    if (n->toward_head) n->toward_head->toward_tail = n->toward_tail; else head = n->toward_tail;
    if (n->toward_tail) n->toward_tail->toward_head = n->toward_head; else tail = n->toward_head;
    n->toward_head = n->toward_tail = nullptr;
    --size;
  }
};

class Cache {
 public:
  virtual ~Cache() = default;
  virtual bool get(uint64_t key) = 0;  // true on hit; inserts on miss
  virtual bool check(std::string& why) = 0;
};

class CacheBase : public Cache {
 protected:
  explicit CacheBase(size_t capacity) : capacity_(capacity), table_(capacity), pool_(capacity) {
    for (size_t i = capacity; i-- > 0;) free_.push_back(&pool_[i]);
  }
  size_t capacity_;
  HashTable table_;
  std::vector<Node> pool_;
  std::vector<Node*> free_;  // guarded by the queue lock
  Queue queue_;

  // Caller holds the queue lock. Returns a node whose key is no longer reachable by lookups.
  Node* take_node(Node* victim_or_null) {
    if (!free_.empty()) {
      Node* n = free_.back();
      free_.pop_back();
      return n;
    }
    Node* victim = victim_or_null;
    queue_.unlink(victim);
    Bucket& vb = table_.bucket(victim->key);
    vb.lock.lock();
    HashTable::erase(vb, victim);
    vb.lock.unlock();
    return victim;
  }

  bool check_structure(std::string& why) {
    size_t seen = 0;
    for (Node* n = queue_.head; n; n = n->toward_tail) {
      Bucket& b = table_.bucket(n->key);
      if (HashTable::find(b, n->key) != n) { why = "queued node missing from hash table"; return false; }
      if (n->toward_tail && n->toward_tail->toward_head != n) { why = "broken back link"; return false; }
      if (++seen > capacity_) { why = "queue longer than capacity"; return false; }
    }
    if (seen != queue_.size) { why = "queue size counter mismatch"; return false; }
    if (table_.entries() != seen) { why = "hash table holds nodes outside the queue (duplicate or stale key)"; return false; }
    if (seen + free_.size() != capacity_) { why = "node pool leak"; return false; }
    return true;
  }
};

class StrictLru final : public CacheBase {
 public:
  explicit StrictLru(size_t capacity) : CacheBase(capacity) {}
  bool get(uint64_t key) override {
    std::lock_guard<SpinLock> guard(qlock_);
    Bucket& b = table_.bucket(key);
    Node* n = HashTable::find(b, key);  // every table access is under qlock_ here
    if (n) {
      queue_.unlink(n);
      queue_.push_head(n);
      return true;
    }
    Node* node = take_node(queue_.tail);
    node->key = key;
    queue_.push_head(node);
    HashTable::insert(table_.bucket(key), node);
    return false;
  }
  bool check(std::string& why) override { return check_structure(why); }

 private:
  SpinLock qlock_;
};

class TryLockLru final : public CacheBase {
 public:
  explicit TryLockLru(size_t capacity) : CacheBase(capacity) {}
  bool get(uint64_t key) override {
    Bucket& b = table_.bucket(key);
    if (qlock_.try_lock()) {
      b.lock.lock();
      Node* n = HashTable::find(b, key);
      b.lock.unlock();
      if (n) {
        queue_.unlink(n);
        queue_.push_head(n);
        qlock_.unlock();
        return true;
      }
      return miss_locked(key);
    }
    b.lock.lock();
    bool hit = HashTable::find(b, key) != nullptr;
    b.lock.unlock();
    if (hit) return true;  // promotion skipped: queue lock busy
    qlock_.lock();
    return miss_locked(key);
  }
  bool check(std::string& why) override { return check_structure(why); }

 private:
  // Called with qlock_ held; releases it.
  bool miss_locked(uint64_t key) {
    Bucket& b = table_.bucket(key);
    b.lock.lock();
    Node* raced = HashTable::find(b, key);
    b.lock.unlock();
    if (raced) {  // another thread inserted it between our lookup and the lock
      queue_.unlink(raced);
      queue_.push_head(raced);
      qlock_.unlock();
      return true;
    }
    Node* node = take_node(queue_.tail);
    node->key = key;
    queue_.push_head(node);
    b.lock.lock();
    HashTable::insert(b, node);
    b.lock.unlock();
    qlock_.unlock();
    return false;
  }
  SpinLock qlock_;
};

class Sieve final : public CacheBase {
 public:
  // ghost_ratio > 0 adds the fingerprint table of floor(ghost_ratio * capacity) entries (at least 1), as libCacheSim's
  // ghost-fp. It is read and written only on the miss path, under the queue lock; the hit path is unchanged.
  explicit Sieve(size_t capacity, double ghost_ratio = 0.0)
      : CacheBase(capacity),
        ghost_(ghost_ratio > 0 ? std::max<size_t>(1, static_cast<size_t>(ghost_ratio * static_cast<double>(capacity)))
                               : 0) {}
  bool get(uint64_t key) override {
    Bucket& b = table_.bucket(key);
    b.lock.lock();
    Node* n = HashTable::find(b, key);
    if (n) {
      if (!n->visited.load(std::memory_order_relaxed)) n->visited.store(1, std::memory_order_relaxed);
      b.lock.unlock();
      return true;
    }
    b.lock.unlock();
    qlock_.lock();
    b.lock.lock();
    n = HashTable::find(b, key);
    b.lock.unlock();
    if (n) {  // inserted by another thread while we waited for the queue lock
      n->visited.store(1, std::memory_order_relaxed);
      qlock_.unlock();
      return true;
    }
    const bool remembered = ghost_.take(key);  // decided before this miss's eviction, as in libCacheSim
    Node* victim = free_.empty() ? pick_victim() : nullptr;
    if (victim) ghost_.push(victim->key);
    Node* node = take_node(victim);
    node->key = key;
    node->visited.store(remembered ? 1 : 0, std::memory_order_relaxed);
    queue_.push_head(node);
    b.lock.lock();
    HashTable::insert(b, node);
    b.lock.unlock();
    qlock_.unlock();
    return false;
  }
  bool check(std::string& why) override { return check_structure(why); }

 private:
  // Algorithm 1: sweep from the hand (or tail) toward the head, clearing visited bits.
  Node* pick_victim() {
    Node* o = hand_ ? hand_ : queue_.tail;
    while (o->visited.load(std::memory_order_relaxed)) {
      o->visited.store(0, std::memory_order_relaxed);
      o = o->toward_head ? o->toward_head : queue_.tail;
    }
    hand_ = o->toward_head;
    return o;
  }
  SpinLock qlock_;
  Node* hand_ = nullptr;
  FpTable ghost_;
};

// S3-FIFO as in the pinned libCacheSim (S3FIFO.c, defaults fifo-size-ratio=0.10, ghost-size-ratio=0.90,
// move-to-main-threshold=2): a small FIFO, a main FIFO with reinsertion, and an exact-ID ghost FIFO.
// Hit path: bucket lock and a counter increment capped at 3 (libCacheSim's counter is unbounded, but every decision
// reads it as >= 2 or min(f, 3), so the cap changes no decision). Miss path: queue lock.
class S3Fifo final : public CacheBase {
 public:
  explicit S3Fifo(size_t capacity)
      : CacheBase(capacity),
        small_cap_(static_cast<size_t>(static_cast<double>(capacity) * 0.10)),
        main_cap_(capacity - small_cap_),
        ghost_(static_cast<size_t>(static_cast<double>(capacity) * 0.90)) {}
  bool get(uint64_t key) override {
    Bucket& b = table_.bucket(key);
    b.lock.lock();
    Node* n = HashTable::find(b, key);
    if (n) {
      bump(n);
      b.lock.unlock();
      return true;
    }
    b.lock.unlock();
    qlock_.lock();
    b.lock.lock();
    n = HashTable::find(b, key);
    if (n) {  // inserted by another thread while we waited for the queue lock
      bump(n);
      b.lock.unlock();
      qlock_.unlock();
      return true;
    }
    b.lock.unlock();
    const bool remembered = ghost_.remove(key);
    if (small_cap_ < 1) { qlock_.unlock(); return false; }  // S3FIFO_can_insert: size 1 must fit the small queue
    while (small_.size + main_.size + 1 > capacity_) evict();
    if (!remembered && small_cap_ <= 1) { qlock_.unlock(); return false; }  // S3FIFO_insert refuses it
    Node* node = free_.back();
    free_.pop_back();
    node->key = key;
    node->visited.store(0, std::memory_order_relaxed);
    if (remembered) { node->seg = 1; main_.push_head(node); } else { node->seg = 0; small_.push_head(node); }
    b.lock.lock();
    HashTable::insert(b, node);
    b.lock.unlock();
    qlock_.unlock();
    return false;
  }
  bool check(std::string& why) override {
    size_t seen = 0;
    for (Queue* q : {&small_, &main_}) {
      size_t in_q = 0;
      for (Node* n = q->head; n; n = n->toward_tail) {
        if (HashTable::find(table_.bucket(n->key), n->key) != n) { why = "queued node missing from hash table"; return false; }
        if (n->toward_tail && n->toward_tail->toward_head != n) { why = "broken back link"; return false; }
        if (n->seg != (q == &main_ ? 1 : 0)) { why = "segment flag mismatch"; return false; }
        if (++in_q > capacity_) { why = "queue longer than capacity"; return false; }
      }
      if (in_q != q->size) { why = "queue size counter mismatch"; return false; }
      seen += in_q;
    }
    if (table_.entries() != seen) { why = "hash table holds nodes outside the queues"; return false; }
    if (seen + free_.size() != capacity_) { why = "node pool leak"; return false; }
    return true;
  }

 private:
  static void bump(Node* n) {
    uint8_t f = n->visited.load(std::memory_order_relaxed);
    if (f < 3) n->visited.store(f + 1, std::memory_order_relaxed);
  }
  void drop(Queue& q, Node* n) {  // caller holds the queue lock
    q.unlink(n);
    Bucket& vb = table_.bucket(n->key);
    vb.lock.lock();
    HashTable::erase(vb, n);
    vb.lock.unlock();
    free_.push_back(n);
  }
  void evict() {
    if (main_.size > main_cap_ || small_.size == 0) evict_main(); else evict_small();
  }
  void evict_small() {  // S3FIFO_evict_fifo
    while (small_.size > 0) {
      Node* t = small_.tail;
      if (t->visited.load(std::memory_order_relaxed) >= 2) {
        small_.unlink(t);
        t->visited.store(0, std::memory_order_relaxed);  // a fresh main object starts at 0
        t->seg = 1;
        main_.push_head(t);
      } else {
        ghost_.insert(t->key);
        drop(small_, t);
        return;
      }
    }
  }
  void evict_main() {  // S3FIFO_evict_main
    while (main_.size > 0) {
      Node* t = main_.tail;
      uint8_t f = t->visited.load(std::memory_order_relaxed);
      if (f >= 1) {
        main_.unlink(t);
        t->visited.store(static_cast<uint8_t>(std::min<int>(f, 3) - 1), std::memory_order_relaxed);
        main_.push_head(t);
      } else {
        drop(main_, t);
        return;
      }
    }
  }
  SpinLock qlock_;
  size_t small_cap_, main_cap_;
  Queue small_, main_;
  GhostIds ghost_;
};

// Independent partitions chosen by the high bits of the key hash (the bucket index uses the low
// bits). Each shard has its own table, node pool and locks; capacity is split evenly (rounded up).
class Sharded final : public Cache {
 public:
  Sharded(const std::string& base, size_t capacity, size_t shards) {
    const size_t per = (capacity + shards - 1) / shards;
    for (size_t i = 0; i < shards; ++i) shards_.push_back(make_base(base, per));
  }
  bool get(uint64_t key) override { return shards_[(mix(key) >> 32) % shards_.size()]->get(key); }
  bool check(std::string& why) override {
    for (auto& s : shards_) if (!s->check(why)) return false;
    return true;
  }
  static size_t shard_of(uint64_t key, size_t shards) { return (mix(key) >> 32) % shards; }

 private:
  static std::unique_ptr<Cache> make_base(const std::string& policy, size_t capacity) {
    if (policy == "lru_strict") return std::make_unique<StrictLru>(capacity);
    if (policy == "lru_trylock") return std::make_unique<TryLockLru>(capacity);
    if (policy == "sieve") return std::make_unique<Sieve>(capacity);
    if (policy == "sieve_ghost") return std::make_unique<Sieve>(capacity, 0.25);  // amendment 15 D1
    if (policy == "s3fifo") return std::make_unique<S3Fifo>(capacity);           // amendment 15 D1
    std::fprintf(stderr, "unknown policy %s\n", policy.c_str());
    std::exit(2);
  }
  std::vector<std::unique_ptr<Cache>> shards_;
};

std::unique_ptr<Cache> make_cache(const std::string& policy, size_t capacity, size_t shards) {
  if (shards > 1) return std::make_unique<Sharded>(policy, capacity, shards);
  return std::make_unique<Sharded>(policy, capacity, 1);
}

struct Args {
  std::string policy = "sieve";
  int threads = 1;
  size_t capacity_per_thread = 100000;
  size_t objects_per_thread = 1000000;
  double alpha = 1.0;
  size_t requests = 2000000;   // timed requests per thread
  size_t warmup = 1000000;     // untimed requests per thread
  uint64_t seed = 42;
  std::string trace;           // oracleGeneral file: single-thread differential mode
  size_t shards = 1;           // >1: independent partitions (see Sharded)
  bool shared_keys = false;    // all threads draw from one key space (stress/race testing)
  bool check = false;
  std::string cpus;            // comma separated pin list; empty = no pinning
};

std::vector<uint64_t> read_trace(const std::string& path, size_t limit) {
  std::ifstream in(path, std::ios::binary);
  if (!in) { std::fprintf(stderr, "cannot open %s\n", path.c_str()); std::exit(2); }
  std::vector<uint64_t> ids;
  char rec[24];
  while (in.read(rec, 24) && ids.size() < limit) {
    uint64_t id;
    std::memcpy(&id, rec + 4, 8);  // <I Q I q little-endian
    ids.push_back(id);
  }
  return ids;
}

std::vector<uint64_t> zipf_stream(const std::vector<double>& cdf, size_t n, uint64_t seed, uint64_t offset) {
  std::mt19937_64 rng(seed);
  std::uniform_real_distribution<double> uni(0.0, 1.0);
  std::vector<uint64_t> out(n);
  for (auto& id : out) {
    size_t rank = std::lower_bound(cdf.begin(), cdf.end(), uni(rng)) - cdf.begin();
    if (rank >= cdf.size()) rank = cdf.size() - 1;
    id = offset + rank;
  }
  return out;
}

void pin_to(int cpu) {
  cpu_set_t set;
  CPU_ZERO(&set);
  CPU_SET(cpu, &set);
  pthread_setaffinity_np(pthread_self(), sizeof(set), &set);
}

}  // namespace

int main(int argc, char** argv) {
  Args a;
  for (int i = 1; i < argc; ++i) {
    std::string k = argv[i];
    auto next = [&]() -> std::string { if (i + 1 >= argc) { std::fprintf(stderr, "missing value for %s\n", k.c_str()); std::exit(2); } return argv[++i]; };
    if (k == "--policy") a.policy = next();
    else if (k == "--threads") a.threads = std::stoi(next());
    else if (k == "--capacity-per-thread") a.capacity_per_thread = std::stoull(next());
    else if (k == "--objects-per-thread") a.objects_per_thread = std::stoull(next());
    else if (k == "--alpha") a.alpha = std::stod(next());
    else if (k == "--requests") a.requests = std::stoull(next());
    else if (k == "--warmup") a.warmup = std::stoull(next());
    else if (k == "--seed") a.seed = std::stoull(next());
    else if (k == "--trace") a.trace = next();
    else if (k == "--shards") a.shards = std::stoull(next());
    else if (k == "--shared-keys") a.shared_keys = true;
    else if (k == "--check") a.check = true;
    else if (k == "--cpus") a.cpus = next();
    else { std::fprintf(stderr, "unknown argument %s\n", k.c_str()); return 2; }
  }
  std::vector<int> cpus;
  for (size_t p = 0; p < a.cpus.size();) {
    size_t q = a.cpus.find(',', p);
    cpus.push_back(std::stoi(a.cpus.substr(p, q == std::string::npos ? q : q - p)));
    if (q == std::string::npos) break;
    p = q + 1;
  }
  if (!cpus.empty() && cpus.size() < static_cast<size_t>(a.threads)) {
    std::fprintf(stderr, "need at least one CPU per thread\n");
    return 2;
  }

  const size_t total_capacity = a.capacity_per_thread * a.threads;
  std::vector<std::vector<uint64_t>> streams(a.threads);
  if (!a.trace.empty()) {
    if (a.threads != 1) { std::fprintf(stderr, "--trace needs --threads 1\n"); return 2; }
    streams[0] = read_trace(a.trace, a.warmup + a.requests);
    if (streams[0].size() < a.warmup + a.requests) { a.requests = streams[0].size() - a.warmup; }
  } else {
    std::vector<double> cdf(a.objects_per_thread);
    double sum = 0;
    for (size_t r = 0; r < cdf.size(); ++r) { sum += std::pow(static_cast<double>(r + 1), -a.alpha); cdf[r] = sum; }
    for (auto& c : cdf) c /= sum;
    for (int t = 0; t < a.threads; ++t) {
      uint64_t offset = a.shared_keys ? 0 : static_cast<uint64_t>(t) * a.objects_per_thread;
      streams[t] = zipf_stream(cdf, a.warmup + a.requests, a.seed + 1000003ULL * (t + 1), offset);
    }
  }

  if (a.shards == 0) { std::fprintf(stderr, "--shards must be positive\n"); return 2; }
  auto cache = make_cache(a.policy, total_capacity, a.shards);
  std::vector<uint64_t> misses(a.threads, 0), warm_misses(a.threads, 0);
  std::barrier sync(a.threads + 1);
  std::vector<std::thread> workers;
  for (int t = 0; t < a.threads; ++t) {
    workers.emplace_back([&, t] {
      if (!cpus.empty()) pin_to(cpus[t]);
      uint64_t m = 0;
      for (size_t i = 0; i < a.warmup; ++i) m += !cache->get(streams[t][i]);
      warm_misses[t] = m;
      sync.arrive_and_wait();  // everyone warmed
      sync.arrive_and_wait();  // timed region released
      m = 0;
      for (size_t i = a.warmup; i < a.warmup + a.requests; ++i) m += !cache->get(streams[t][i]);
      misses[t] = m;
      sync.arrive_and_wait();  // done
    });
  }
  sync.arrive_and_wait();
  auto t0 = std::chrono::steady_clock::now();
  sync.arrive_and_wait();
  sync.arrive_and_wait();
  auto t1 = std::chrono::steady_clock::now();
  for (auto& w : workers) w.join();

  const double seconds = std::chrono::duration<double>(t1 - t0).count();
  uint64_t miss_total = 0, warm_total = 0;
  for (int t = 0; t < a.threads; ++t) { miss_total += misses[t]; warm_total += warm_misses[t]; }
  const uint64_t requests_total = static_cast<uint64_t>(a.requests) * a.threads;
  std::string why;
  bool ok = !a.check || cache->check(why);
  std::printf("{\"policy\":\"%s\",\"shards\":%zu,\"threads\":%d,\"capacity_total\":%zu,\"objects_per_thread\":%zu,"
              "\"alpha\":%.3f,\"requests_per_thread\":%zu,\"warmup_per_thread\":%zu,\"seed\":%llu,"
              "\"timed_requests\":%llu,\"timed_misses\":%llu,\"warmup_misses\":%llu,"
              "\"seconds\":%.6f,\"mops\":%.4f,\"structure_ok\":%s,\"structure_note\":\"%s\"}\n",
              a.policy.c_str(), a.shards, a.threads, total_capacity, a.objects_per_thread, a.alpha, a.requests,
              a.warmup, static_cast<unsigned long long>(a.seed),
              static_cast<unsigned long long>(requests_total), static_cast<unsigned long long>(miss_total),
              static_cast<unsigned long long>(warm_total), seconds,
              static_cast<double>(requests_total) / seconds / 1e6, ok ? "true" : "false", why.c_str());
  return ok ? 0 : 3;
}
