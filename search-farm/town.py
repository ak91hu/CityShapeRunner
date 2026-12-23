"""Streets of one box from the national index, shaped like an Overpass answer."""
import os,sys; HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE); DATA=os.environ.get("DATA",HERE+"/data")+"/"
import json,functools
import numpy as np
D=DATA
@functools.lru_cache(1)
def _index():
    a={k:np.load(D+k+'.npy',mmap_mode='r') for k in ('ids','lat','lon','idx','off','wid')}
    pos=[0]
    with open(D+'tags.jsonl','rb') as f:
        for l in f: pos.append(pos[-1]+len(l))
    return a,np.array(pos)
def streets(box):
    a,pos=_index(); s,w,n,e=box
    inside=(a['lat'][:]>=s)&(a['lat'][:]<=n)&(a['lon'][:]>=w)&(a['lon'][:]<=e)
    idx=a['idx'][:]; hit=np.add.reduceat((inside[idx]&(idx>=0)).astype(np.int32),a['off'][:-1])>0
    out=[];nodes=set()
    with open(D+'tags.jsonl','rb') as f:
        for k in np.flatnonzero(hit).tolist():
            i=idx[a['off'][k]:a['off'][k+1]]; i=i[i>=0].tolist()
            f.seek(pos[k]); t=json.loads(f.readline())
            nodes.update(i); out.append({'type':'way','id':int(a['wid'][k]),'nodes':a['ids'][i].tolist(),'tags':t})
    k=np.array(sorted(nodes))
    out+= [{'type':'node','id':i,'lat':y,'lon':x} for i,y,x in zip(a['ids'][k].tolist(),np.round(a['lat'][k],7).tolist(),np.round(a['lon'][k],7).tolist())]
    return out
