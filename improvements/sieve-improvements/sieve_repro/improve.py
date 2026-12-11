"""Independent model of the improvement candidates (docs/improvement_protocol.md section 2).

Written from the protocol text, not from the C source, so that a differential test can catch a mistake in either.
The state after every request is comparable with the C build's SIEVE_IMPROVE_STATE line.
"""

from __future__ import annotations

# Configurations frozen in docs/improvement_protocol.md. `off` must equal plain SIEVE.
IMPROVE_CONFIGS = {
    "base": {},
    "fp0.5": {"ghost_fp": 0.5},
    "fp1.0": {"ghost_fp": 1.0},
    "fp0.25": {"ghost_fp": 0.25},
    "fp0.5-k2": {"ghost_fp": 0.5, "victim_k": 2},
    "fp1.0-k2": {"ghost_fp": 1.0, "victim_k": 2},
    "fp0.5-ad": {"ghost_fp": 0.5, "adapt": (0.25, 1.0)},
    "fp1.0-ad": {"ghost_fp": 1.0, "adapt": (0.1, 2.0)},
    "pf0.1": {"probation": 0.1},
    "pf0.25": {"probation": 0.25},
    "pf0.5": {"probation": 0.5},
    "pf0.25-fp0.5": {"probation": 0.25, "ghost_fp": 0.5},
}


def eviction_params(spec: dict) -> str | None:
    """The --eviction-params text for a configuration, or None for plain SIEVE."""
    parts = []
    if spec.get("ghost_fp"):
        parts.append(f"ghost-fp={spec['ghost_fp']}")
    if spec.get("adapt"):
        lo, hi = spec["adapt"]
        parts.append(f"ghost-adapt={lo}:{hi}")
    if spec.get("victim_k"):
        parts.append(f"victim-k={spec['victim_k']}")
    if spec.get("probation"):
        parts.append(f"probation={spec['probation']}")
    return ",".join(parts) or None


def fp_of(obj_id: int) -> int:
    """The same 32-bit fingerprint the C build uses (MurmurHash3 finalizer, folded to 32 bits)."""
    mask = (1 << 64) - 1
    x = obj_id & mask
    x ^= x >> 33
    x = (x * 0xFF51AFD7ED558CCD) & mask
    x ^= x >> 33
    x = (x * 0xC4CEB9FE1A85EC53) & mask
    x ^= x >> 33
    return (x ^ (x >> 32)) & 0xFFFFFFFF


class SieveImproveReference:
    """SIEVE plus the opt-in improvement mechanisms, one request at a time.

    queue and freq follow the pinned artifact: the queue runs head (newest) to tail (oldest), a hit sets the
    object's visited bit without moving it, and the hand walks tail to head clearing bits.
    """

    def __init__(self, capacity: int, ghost_fp: float = 0.0, adapt: tuple[float, float] | None = None,
                 victim_k: int = 1, probation: float = 0.0):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        if ghost_fp < 0:
            raise ValueError("ghost_fp must be non-negative")
        if victim_k < 1:
            raise ValueError("victim_k must be at least 1")
        if not 0.0 <= probation <= 1.0:
            raise ValueError("probation must be in [0, 1]")
        self.capacity = capacity
        self.queue: list[int] = []
        self.freq: dict[int, int] = {}
        self.hand: int | None = None
        self.victim_k = victim_k if victim_k > 1 else 1
        # probation segment: a FIFO in front of the main queue. `freq == 2` marks a segment member, which is
        # the same encoding the C build uses; the main queue never contains a 2.
        self.pf_cap = max(1, int(probation * capacity)) if probation > 0 else 0
        self.pf: list[int] = []  # head (newest) to tail (oldest)
        self.pf_promote = 0
        self.pf_demote = 0
        # fingerprint table
        self.fp_cap = max(1, int(ghost_fp * capacity)) if ghost_fp > 0 else 0
        self.fp_slot: list[int | None] = [None] * self.fp_cap
        self.fp_limit = self.fp_cap
        self.adapt = adapt
        self.fp_lo = adapt[0] if adapt else 0.0
        self.fp_hi = adapt[1] if adapt else 0.0
        self.fp_hits = 0
        self.fp_confirmed = 0
        self.fp_window = capacity if adapt else 0
        self.fp_window_left = self.fp_window
        if adapt:
            # The adaptive ghost starts at its lower bound, clamped to at least one usable bucket.
            self.fp_limit = max(1, int(self.fp_lo * self.fp_cap))
        self.fp_confirm_pending = False
        self.fp_hit_pending = False
        self.n = 0

    # ---------------------------------------------------------------- ring
    def _bucket(self, fp: int) -> int:
        return fp % self.fp_cap

    def _peek(self, obj_id: int) -> bool:
        if self.fp_limit <= 0:
            return False
        b = self._bucket(fp_of(obj_id))
        return self.fp_slot[b] == fp_of(obj_id)

    def _take(self, obj_id: int) -> bool:
        if self.fp_limit <= 0:
            return False
        fp = fp_of(obj_id)
        b = self._bucket(fp)
        if self.fp_slot[b] == fp:
            self.fp_slot[b] = None
            return True
        return False

    def _push(self, obj_id: int) -> None:
        if self.fp_limit <= 0:
            return
        fp = fp_of(obj_id)
        b = self._bucket(fp)
        if b >= self.fp_limit:
            return
        self.fp_slot[b] = fp

    def _set_limit(self, limit: int) -> None:
        limit = max(1, min(limit, self.fp_cap))
        if limit < self.fp_limit:
            for i in range(limit, self.fp_cap):
                self.fp_slot[i] = None
        self.fp_limit = limit

    # ---------------------------------------------------------------- policy
    def access(self, obj_id: int) -> bool:
        self.n += 1
        self.fp_hit_pending = self.fp_cap > 0 and self._take(obj_id)
        if self.fp_hit_pending:
            self.fp_hits += 1
        hit = obj_id in self.freq
        if hit:
            if self.pf_cap > 0 and self.freq[obj_id] == 2:
                # a second request while still in the segment promotes to the main queue, marked visited
                self.pf.remove(obj_id)
                self.pf_promote += 1
                self.queue.insert(0, obj_id)
                self.freq[obj_id] = 1
            else:
                self.freq[obj_id] = 1
        # The order here matches the C build: test the previous request's ring hit against this request's hit,
        # then record this request's ring hit for the next one, then move the adaptation window.
        if self.adapt:
            if hit and self.fp_confirm_pending:
                self.fp_confirmed += 1
            self.fp_confirm_pending = self.fp_hit_pending
            if self.fp_window_left > 0:
                self.fp_window_left -= 1
            if self.fp_window_left <= 0 and self.fp_hits > 0:
                full = self.fp_cap
                lo = max(1, int(self.fp_lo * full))
                hi = max(lo, int(self.fp_hi * full))
                limit = self.fp_limit
                if self.fp_confirmed * 2 >= self.fp_hits:
                    limit = min(hi, limit + (limit >> 3))
                else:
                    limit = max(lo, limit - (limit >> 2))
                self._set_limit(limit)
                self.fp_hits = 0
                self.fp_confirmed = 0
                self.fp_window_left = self.fp_window
        if hit:
            return True
        if len(self.queue) + len(self.pf) >= self.capacity:
            self._evict()
        if self.pf_cap > 0:
            # the miss enters the segment unvisited; the main queue is not touched
            self.pf.insert(0, obj_id)
            self.freq[obj_id] = 2
            while len(self.pf) > self.pf_cap:
                demoted = self.pf.pop()
                self.pf_demote += 1
                self.queue.insert(0, demoted)
                self.freq[demoted] = 0
        else:
            self.queue.insert(0, obj_id)
            self.freq[obj_id] = 1 if self.fp_hit_pending else 0
        self.fp_hit_pending = False
        return False

    def _first_unvisited(self) -> int:
        """The object the SIEVE hand would evict: from the hand (or the tail), clear visited bits walking toward
        the head with wraparound, and stop at the first unvisited object."""
        pointer = len(self.queue) - 1 if self.hand is None else self.queue.index(self.hand)
        while True:
            if self.freq[self.queue[pointer]] == 0:
                return pointer
            self.freq[self.queue[pointer]] = 0
            pointer = pointer - 1 if pointer > 0 else len(self.queue) - 1

    def _evict(self) -> None:
        # probation: while the segment is full its oldest object is the victim; when it is below its cap the
        # ordinary SIEVE hand decides. `not self.queue` also takes the segment victim, matching the C NULL test.
        if self.pf_cap > 0 and self.pf and (len(self.pf) >= self.pf_cap or not self.queue):
            obj_id = self.pf.pop()
            del self.freq[obj_id]
            self._push(obj_id)
            return
        index = self._first_unvisited()
        if self.victim_k > 1 and self.fp_cap > 0 and self._peek(self.queue[index]):
            seen = 1
            probe = index - 1 if index > 0 else len(self.queue) - 1
            while seen < self.victim_k and probe != index:
                if self.freq[self.queue[probe]] == 0:
                    seen += 1
                    if not self._peek(self.queue[probe]):
                        index = probe
                        break
                probe = probe - 1 if probe > 0 else len(self.queue) - 1
        obj_id = self.queue[index]
        self.hand = self.queue[index - 1] if index > 0 else None
        del self.queue[index]
        del self.freq[obj_id]
        self._push(obj_id)

    # ---------------------------------------------------------------- inspection
    def state(self) -> dict:
        return {"hand": self.hand, "queue": [(k, self.freq[k]) for k in self.queue],
                "fp": [v for v in self.fp_slot if v is not None], "fp_limit": self.fp_limit,
                "fp_hits": self.fp_hits, "fp_confirmed": self.fp_confirmed,
                "pf": list(self.pf), "pf_cap": self.pf_cap,
                "pf_promote": self.pf_promote, "pf_demote": self.pf_demote}
