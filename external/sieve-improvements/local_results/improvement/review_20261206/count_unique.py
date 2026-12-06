# Exact distinct-object count of an oracleGeneral trace (24-byte records: u32 time, u64 id, u32 size, i64 next).
import sys, subprocess, numpy as np
dt=np.dtype([("t","<u4"),("id","<u8"),("sz","<u4"),("nx","<i8")])
for path in sys.argv[1:]:
    p=subprocess.Popen(["zstd","-dcq",path],stdout=subprocess.PIPE)
    ids=[]; n=0; consec=0; last=None
    while True:
        buf=p.stdout.read(24*4_000_000)
        if not buf: break
        a=np.frombuffer(buf[:len(buf)//24*24],dtype=dt)["id"]
        n+=len(a)
        # capacity-1 misses = requests whose id differs from the previous request
        d=np.count_nonzero(a[1:]!=a[:-1]) + (1 if last is None or a[0]!=last else 0)
        consec+=d; last=a[-1]
        ids.append(np.unique(a))
    p.wait()
    u=np.unique(np.concatenate(ids)).size
    print(f"{path.split('/')[-1]},{n},{u},{consec}",flush=True)
