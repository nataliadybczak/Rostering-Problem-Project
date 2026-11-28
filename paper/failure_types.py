"""Failure types of the first attempts of benchmark runs (Table tab:failures).

    python paper/failure_types.py runs/<run> [runs/<run> ...]
"""
import csv,sys,re,collections,glob
def cls(row):
    if row["passed_first_attempt"]=="True": return "verified"
    f=row["first_failure"]
    if f.startswith("cannot load"): return "load"
    m=re.match(r"error while building or solving: (\w+): (.*)",f)
    if not m: return "wrong"
    e,msg=m.groups()
    if e=="AttributeError":
        if "'Instance'" in msg: return "data"
        if re.search(r"'ArModel'|CpModel|cp_model|Constraint|IntVar|LinearExpr",msg): return "api"
    return "runtime"
for r in sys.argv[1:]:
    rows=list(csv.DictReader(open(r+"/benchmark.csv")))
    c=collections.Counter(cls(x) for x in rows); n=len(rows)
    lv=collections.defaultdict(list)
    for x in rows: lv[x["set"]].append(x["passed"]=="True")
    rates=[100*sum(v)/len(v) for k,v in sorted(lv.items())]
    print(r.split("/")[-1][:60], n, " ".join(f"{v:.1f}" for v in rates), f"all {sum(rates)/5:.1f}")
    print("   ", {k:round(100*c[k]/n,1) for k in ["verified","wrong","api","data","runtime","load"]})
