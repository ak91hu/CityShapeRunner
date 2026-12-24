"""Which mapped way lies under every 5 m of every route. argv: extract, output, route files"""
import sys,json,math,collections,time,gzip
import osmium, numpy as np
from shapely.geometry import LineString
from shapely import STRtree,points as pts
pbf,out,*files=sys.argv[1:]; t0=time.time()
R={}
for f in files: R.update(json.load(open(f,encoding='utf8')))
R={k:v for k,v in R.items() if v and v.get('points')}
G=.01; cells=set()
for v in R.values():
    for y,x in v['points']:
        for i in(-1,0,1):
            for j in(-1,0,1): cells.add((int(y/G)+i,int(x/G)+j))
KY=111195.; KX=KY*math.cos(math.radians(47.2)); U=lambda y,x:(x*KX,y*KY)
lines=[];meta=[]
fp=osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('highway','railway','public_transport','man_made'))
for w in fp:
    g={x.k:x.v for x in w.tags}
    if not('highway' in g or g.get('railway')=='platform' or g.get('public_transport')=='platform' or g.get('man_made')=='pier'): continue
    try: c=[(n.lat,n.lon) for n in w.nodes if n.location.valid()]
    except Exception: continue
    if len(c)<2 or not any((int(y/G),int(x/G)) in cells for y,x in c): continue
    lines.append(LineString([U(*p) for p in c])); meta.append((w.id,g))
print(len(lines),'ways near',len(R),'routes',round(time.time()-t0),'s',flush=True)
T=STRtree(lines); used={}; O={}
for k,v in R.items():
    L=LineString([U(*p) for p in v['points']]); S=np.arange(2.5,L.length,5); P=[L.interpolate(s) for s in S]
    near=collections.defaultdict(list)
    for a,i in zip(*T.query(P,predicate='dwithin',distance=30)): near[int(a)].append(int(i))
    runs=[]
    for n,(s,p) in enumerate(zip(S,P)):
        a,b=L.interpolate(max(0,s-2)),L.interpolate(min(L.length,s+2)); h=math.atan2(b.y-a.y,b.x-a.x); best=None
        for i in near[n]:
            l=lines[i]; d=l.distance(p); at=l.project(p); x,y=l.interpolate(max(0,at-2)),l.interpolate(min(l.length,at+2)); turn=abs(math.sin(h-math.atan2(y.y-x.y,y.x-x.x)))*3
            if best is None or d+turn<best[0]: best=(d+turn,d,i)
        i,d=(best[2],round(best[1],1)) if best else (-1,99)
        if i>=0: used[meta[i][0]]=meta[i][1]
        w=meta[i][0] if i>=0 else 0
        if runs and runs[-1][0]==w: runs[-1][2]=round(float(s)+2.5); runs[-1][3]=max(runs[-1][3],d)
        else: runs.append([w,round(float(s)-2.5),round(float(s)+2.5),d])
    O[k]={'problems':v['problems'],'likeness':v['likeness'],'points':v['points'],'runs':runs}
with gzip.open(out,'wt',encoding='utf8') as f: json.dump({'routes':O,'ways':used},f,ensure_ascii=False)
print('done',round(time.time()-t0),'s')
