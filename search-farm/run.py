"""The repository builder with streets and centres read from the national map index."""
import os,sys; HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE); DATA=os.environ.get("DATA",HERE+"/data")+"/"
import sys,json,math
sys.path[:0]=[ROOT,ROOT+'/scripts',HERE]
import build_street_finds as b, town
from gps_art_wizzard.tools import geocoder,street_finds,street_graph
places={}
for n,k,p,y,x in json.load(open(HERE+'/places.json',encoding='utf8')):
    if n not in places or p>places[n][0]: places[n]=(p,y,x)
real=geocoder.geocode
def geocode(name,*a,**k):
    if name in geocoder._DEFAULTS or name not in places: return real(name,*a,**k)
    y,x=places[name][1:]; return geocoder.GeoResult(name,y,x,geocoder._route_search_bbox(y,x,None))
geocoder.geocode=geocode
b.streets_around=lambda c,w: street_graph._with_side_paths(town.streets(street_finds.search_area(c,w,b.RADIUS_M)))
import numpy as np, heapq
from numba import njit
@njit(cache=True)
def _pc(cost,gx,gy,d,px,py):
    n=len(d);k=max(1,n//8);out=np.empty(len(px))
    v=np.empty(n)
    for p in range(len(px)):
        t=0.
        for i in range(n): v[i]=cost[d[i],gy[i]+py[p],gx[i]+px[p]]; t+=v[i]
        w=0.
        for _ in range(k):
            j=0
            for i in range(1,n):
                if v[i]>v[j]: j=i
            w+=v[j]; v[j]=-1.
        out[p]=t/n+.35*w/k
    return out
def placement(cost,cells,directions,positions):
    g=np.rint(cells).astype(np.int64)+cost.shape[1]//2; q=positions.astype(np.int64)
    return _pc(cost,g[:,0],g[:,1],directions.astype(np.int64),q[:,0].copy(),q[:,1].copy())
slow=street_finds._placement_costs
street_finds._placement_costs=placement
if __name__=='__main__': b.main()
