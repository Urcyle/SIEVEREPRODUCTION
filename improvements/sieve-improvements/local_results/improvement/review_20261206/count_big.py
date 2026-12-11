# Exact distinct count for traces too large for RAM: partition ids by hash into P files on disk, then unique each.
import sys, os, subprocess, numpy as np
dt=np.dtype([("t","<u4"),("id","<u8"),("sz","<u4"),("nx","<i8")]); P=32
path, tmp = sys.argv[1], sys.argv[2]; os.makedirs(tmp, exist_ok=True)
outs=[open(f"{tmp}/p{i}.bin","wb") for i in range(P)]
p=subprocess.Popen(["zstd","-dcq",path],stdout=subprocess.PIPE); n=0
while True:
    buf=p.stdout.read(24*4_000_000)
    if not buf: break
    a=np.frombuffer(buf[:len(buf)//24*24],dtype=dt)["id"]; n+=len(a)
    k=((a*np.uint64(0x9E3779B97F4A7C15))>>np.uint64(59)).astype(np.int64)
    for i in range(P):
        s=a[k==i]
        if s.size: outs[i].write(np.unique(s).tobytes())
p.wait(); [o.close() for o in outs]
u=0
for i in range(P):
    f=f"{tmp}/p{i}.bin"; u+=np.unique(np.fromfile(f,dtype="<u8")).size; os.remove(f)
print(f"{os.path.basename(path)},{n},{u}",flush=True)
