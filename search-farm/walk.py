"""The full route of every published drawing from the local routing service. argv: part parts output"""
import json,os,sys,concurrent.futures as cf
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[HERE]
import run; b=run.b; b.PAUSE_S=0
part,parts,out=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
def one(x):
    try:
        r=b.measure(x["shape"],x["city"],x["sport"],x["distance_km"],x["placement"])
        return r and {"problems":r["problems"],"likeness":r["likeness"],"points":[[round(v,6) for v in p] for p in r["points"]]}
    except Exception as e: return {"error":f"{type(e).__name__}: {e}"}
L=json.load(open(HERE+"/lines.json",encoding="utf8"))[part::parts]
with cf.ThreadPoolExecutor(4) as ex: R=dict(zip([x["entry"] for x in L],ex.map(one,L)))
json.dump(R,open(out,"w",encoding="utf8"),ensure_ascii=False)
print(len(R),"asked",sum(bool(r and "points" in r) for r in R.values()),"answered",[r["error"] for r in R.values() if r and "error" in r][:3])
