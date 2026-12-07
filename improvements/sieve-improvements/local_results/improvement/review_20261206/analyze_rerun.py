import glob, re, csv, statistics as st, os
S=os.path.dirname(os.path.abspath(__file__))
U={r["file"]:r for r in csv.DictReader(open(S+"/true_unique_objects.csv"))}
cell={}
for p in glob.glob(S+"/rerun_logs/*.log"):
    f,fr,par=re.match(r".*/(.+\.zst)\.(0\.001|0\.1)\.(.+)\.log$",p).groups()
    m=re.search(r"cache_size=(\d+) n_req=(\d+) n_miss=(\d+)",open(p).read())
    if m: cell[(f,fr,par)]=tuple(map(int,m.groups()))
name=lambda f:f.split(".oracleGeneral")[0]
rows=[]
exact={}
for f in sorted(U):
    for fr in ("0.001","0.1"):
        b=cell.get((f,fr,"base"))
        if not b: continue
        r=dict(trace=name(f),fraction=fr,unique=U[f]["unique"],capacity=b[0],n_req=b[1],sieve_miss=b[2],sieve_mr=round(b[2]/b[1],6))
        for p in ("ghost-fp=0.25","ghost-fp=0.5","ghost-ratio=0.25","ghost-ratio=0.5"):
            c=cell.get((f,fr,p)); r[p]=round(100*(b[2]-c[2])/b[2],3) if c else ""
            # exact miss-count difference: the rule's sign tests use this, not the rounded percentage
            # (corrected 2026-12-06: msr_web_2 gains 6 misses at 0.1%, which rounds to 0.000%)
            exact[(r["trace"],fr,p)]=(b[2]-c[2]) if c else None
        rows.append(r)
w=csv.DictWriter(open(S+"/consistency_corrected.csv","w",newline=""),fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(f"{'trace':34s} {'frac':5s} {'cap':>8s} {'SIEVE':>7s} | fp.25   fp.5  gr.25   gr.5")
for r in rows: print(f"{r['trace'][:34]:34s} {r['fraction']:5s} {r['capacity']:8d} {r['sieve_mr']:7.4f} | "+" ".join(f"{r[p]:6.2f}" if r[p]!="" else "   -  " for p in ("ghost-fp=0.25","ghost-fp=0.5","ghost-ratio=0.25","ghost-ratio=0.5")))
print("\nPre-declared panel rule (consistency_panel_protocol.md) on corrected capacities:")
for p in ("ghost-fp=0.25","ghost-fp=0.5","ghost-ratio=0.25","ghost-ratio=0.5"):
    for fam in ("msr","fiu"):
        s=[r for r in rows if r["trace"].startswith(fam) and r[p]!=""]
        sm=[r[p] for r in s if r["fraction"]=="0.001"]; allv=[r[p] for r in s]
        if not sm: continue
        d01=[exact[(r["trace"],"0.001",p)] for r in s if r["fraction"]=="0.001"]
        neg=sum(d<=0 for d in d01); bad=sum(v<-1.0 for v in allv); med=st.median(sm)
        v="consistent" if neg==0 and med>=0.5 and bad==0 else ("inconsistent" if any(d<0 for d in d01) or bad>=2 else "mixed")
        tiny=[(r["trace"],exact[(r["trace"],"0.001",p)]) for r in s if r["fraction"]=="0.001" and abs(r[p])<0.01]
        print(f"  {p:17s} {fam.upper():4s} n={len(sm):2d} median0.1%={med:+.3f} min0.1%={min(sm):+.3f} nonpos0.1%={neg} worst_any={min(allv):+.3f} (<-1%: {bad}) -> {v}"
              + (f"  [near zero at 0.1%: {', '.join(f'{t} {d:+d} misses' for t,d in tiny)}]" if tiny else ""))
    l10=[r[p] for r in rows if r["fraction"]=="0.1" and r[p]!=""]
    print(f"  {p:17s} 10% cache: median {st.median(l10):+.3f}, negatives {sum(v<0 for v in l10)}/{len(l10)}, worst {min(l10):+.3f}")
d=[abs(r["ghost-fp=0.25"]-r["ghost-ratio=0.25"]) for r in rows if r["ghost-ratio=0.25"]!=""]
e=[abs(r["ghost-fp=0.5"]-r["ghost-ratio=0.5"]) for r in rows if r["ghost-ratio=0.5"]!=""]
print(f"\nfp vs exact |diff|: 0.25 median {st.median(d):.3f} max {max(d):.3f} (>0.5pp: {sum(x>0.5 for x in d)}/{len(d)});  0.5 median {st.median(e):.3f} max {max(e):.3f} (>0.5pp: {sum(x>0.5 for x in e)}/{len(e)})")
