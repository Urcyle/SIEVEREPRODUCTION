"""Summarise the cloudphysics w01 re-run at exact cache sizes (review 2026-12-06).

Distinct objects were counted with a full pass over the trace (true_unique_objects.csv). Capacity is
int(fraction x distinct). Reads logs/*.log and writes summary.csv; rel = (SIEVE - variant)/SIEVE in percent.
"""
import csv, glob, os, re
D = os.path.dirname(os.path.abspath(__file__))
u = next(csv.DictReader(open(D + "/true_unique_objects.csv")))
cell = {}
for p in glob.glob(D + "/logs/*.log"):
    fr, par = re.match(r".*\.zst\.(0\.001|0\.1)\.(.+)\.log$", p).groups()
    m = re.search(r"cache_size=(\d+) n_req=(\d+) n_miss=(\d+)", open(p).read())
    cell[(fr, par)] = tuple(map(int, m.groups()))
rows = []
for fr in ("0.001", "0.1"):
    cap, nreq, base = cell[(fr, "base")]
    assert cap == int(float(fr) * int(u["unique"])), (cap, fr)
    assert nreq == int(u["n_req"])
    row = {"trace": "cloudphysics_w01", "fraction": fr, "unique": u["unique"], "capacity": cap, "n_req": nreq,
           "sieve_miss": base, "sieve_mr": round(base / nreq, 6), "compulsory_floor": round(int(u["unique"]) / nreq, 6)}
    for par in ("ghost-fp=0.25", "ghost-fp=0.5", "ghost-ratio=0.25", "ghost-ratio=0.5"):
        row[par] = round(100 * (base - cell[(fr, par)][2]) / base, 3)
    rows.append(row)
w = csv.DictWriter(open(D + "/summary.csv", "w", newline=""), fieldnames=list(rows[0]))
w.writeheader(); w.writerows(rows)
for r in rows: print(r)
