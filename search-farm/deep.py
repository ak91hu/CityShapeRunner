"""Find near misses of every place and settle them by small moves. argv: queue part parts seconds km..."""
import gc,json,os,random,sys,time,types
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE)
sys.path[:0]=[ROOT,ROOT+"/scripts",HERE]
m=types.ModuleType("gps_art_wizzard.orchestrator"); m.Orchestrator=None; sys.modules["gps_art_wizzard.orchestrator"]=m
import run; b=run.b
import street_tracer as st
from gps_art_wizzard.state import RoutePreferences
from gps_art_wizzard.tools import geo, ors_client, shape_similarity as ss, street_finds as sf, street_graph
queue,part,parts,seconds,*km=sys.argv[1:]; km=[float(x) for x in km]; seconds=float(seconds)
LIKE,WEAK=.84,.70  # closer than the site asks for (0.78 and 0.70)
names=set(json.load(open(HERE+"/shapes.json"))); keep=tuple(t for t in sf._templates() if t.name in names); sf._templates=lambda:keep; print(len(keep),"templates",flush=True)
def place(a):
    city,point=a.split("@"); c=tuple(map(float,point.split(","))); random.seed(1); end=time.time()+seconds
    E=b.streets_around(c,max(km)); P=b.Pavements(E); g=sf.main_network(street_graph.build_graph(E,"run",RoutePreferences())); del E
    if len(g.nodes)<60: return print(a,"too few streets",flush=True)
    N=st.StreetNet(g,c)
    def judge(t,cen,sc,rot,costs):
        o=sf.outline_at(t.name,cen,sc,rot); best=None
        for T in costs:
            p=st.trace(N,o,closed=t.closed,turn_m=T)
            if p is None: return best
            f=ss.similarity_diagnostics_between_routes(o,p); w=min(getattr(f,x) for x in sf.LIKENESS_PARTS); q=min(f.fidelity-LIKE,w-WEAK)
            long=geo.path_distance_m(p)
            if q>-.12 and (b.hard_to_follow(p) or P.unpleasant(p) or not 4200<=long<=24000): q-=.05
            if best is None or q>best[0]: best=(q,f.fidelity,w,p)
        return best
    L=[]
    for d in km: L+=sf.find_leads(g,c,distance_km=d,radius_m=2500.,positions=8,refined=140,per_shape=150)[0]
    L.sort(key=lambda l:l.cost+l.template.character); C=[]; n=0; start=time.time(); half=start+.45*max(60,end-start); end=max(end,start+120)
    for l in L:
        if time.time()>half: break
        n+=1; r=judge(l.template,l.center,l.scale_m,l.rotation_deg,(100.,))
        if r: C.append((r[0],l.template,l.center,l.scale_m,l.rotation_deg,r))
    C.sort(key=lambda x:-x[0]); before=[round(x[0],3) for x in C[:3]]; pool=[]
    for x in C:
        if sum(y[1].name==x[1].name for y in pool)<10: pool.append(x)
        if len(pool)==24: break
    late=time.time()+.35*(end-time.time())
    while time.time()<end and pool:
        if time.time()>late and len(pool)>8 and pool[8 if len(pool)>8 else -1][0]<0: pool=sorted(pool,key=lambda x:-x[0])[:8]; late=1e18
        for i,(q,t,cen,sc,rot,r) in enumerate(pool):
            w=random.choice((12,25,60,120)); k=random.choice((.3,1))
            cc=geo.unit_to_latlon(random.gauss(0,w),random.gauss(0,w),*cen,1); s2=sc*random.gauss(1,.035*k); r2=rot+random.gauss(0,4*k)
            z=judge(t,cc,s2,r2,(40.,100.,250.))
            if z and z[0]>q: pool[i]=(z[0],t,cc,s2,r2,z)
    pool.sort(key=lambda x:-x[0]); leads=[]
    for q,t,cen,sc,rot,(_,f,w,p) in pool:
        if q<0: continue
        leads.append({"shape":t.name,"sport":"run","distance_km":round(geo.path_distance_m(p)/1000,1),"likeness":round(f,3),"score":round(f+w,3),"street_preview":b.sketch(p),"placement":{"center_lat":round(cen[0],6),"center_lon":round(cen[1],6),"scale_m":round(sc,1),"rotation_deg":round(rot%360,2),"search_radius_m":200,"street_guides":[(round(y,5),round(x,5)) for y,x in ors_client._subsample(p,closed=p[0]==p[-1],max_points=50)]}})
    print(a,f"{n} of {len(L)} walked; before {before}; after",[(round(x[0],3),x[1].name) for x in pool[:4]],"kept",len(leads),flush=True)
    M=run.places[city]; json.dump({"city":city,"center":(round(M[1],4),round(M[2],4)),"leads":leads},open(b.WORK/f"{b.slug(a)}.run-urinal.json","w",encoding="utf8"),ensure_ascii=False,separators=(",",":"))
b.WORK.mkdir(parents=True,exist_ok=True)
for a in json.load(open(HERE+"/"+queue,encoding="utf8"))[int(part)::int(parts)]:
    t=time.time()
    try: place(a)
    except Exception as e: print(a,type(e).__name__,e,flush=True)
    gc.collect(); print(round(time.time()-t),"s",flush=True)
