"""Route approved lines with the local routing service, exactly as `publish` does. argv: part parts output"""
import json,os,sys,concurrent.futures as cf
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[HERE]
import run; b=run.b; b.PAUSE_S=0
part,parts,out=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
def one(x):
    try:
        ask=lambda p: b.measure(x["shape"],x["city"],x["sport"],x["distance_km"],p)
        place=x["placement"]; r=ask(place)
        if r is None: return None
        shorter=b.without_dead_ends(place,r["points"])
        if shorter:
            again=ask(shorter)
            if again and not again["problems"]: place,r=shorter,again
        d={"problems":r["problems"],"likeness":r["likeness"],"distance_km":r["distance_km"]}
        if not r["problems"]: d["find"]={"shape":x["shape"],"sport":x["sport"],"distance_km":r["distance_km"],"likeness":r["likeness"],"placement":place,"street_preview":b.sketch(r["points"])}
        return d
    except Exception as e: return {"error":f"{type(e).__name__}: {e}"}
L=json.load(open(HERE+"/lines.json",encoding="utf8"))[part::parts]
with cf.ThreadPoolExecutor(4) as ex: R=dict(zip([x["entry"] for x in L],ex.map(one,L)))
json.dump(R,open(out,"w",encoding="utf8"),ensure_ascii=False)
print(len(R),"asked",sum(bool(r and "find" in r) for r in R.values()),"passed",sum(r is None for r in R.values()),"no answer",[r["error"] for r in R.values() if r and "error" in r][:3])
