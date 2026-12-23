"""One pass over the extract: every usable street of Hungary as flat arrays. Run in the data folder that holds hu.pbf."""
import sys,json,re,time
import osmium, numpy as np
from array import array
t=time.time()
bad=re.compile(r'^(service|corridor|platform|construction|proposed|motorway|motorway_link|trunk|trunk_link|raceway)$')
keep_tags=None
refs=array('q');off=array('q',[0]);wid=array('q');tr=osmium.IdTracker()
with open('tags.jsonl','w',encoding='utf8') as f:
    for w in osmium.FileProcessor('hu.pbf',osmium.osm.WAY).with_filter(osmium.filter.KeyFilter('highway')):
        g=w.tags
        if bad.match(g['highway']) or g.get('footway')=='sidewalk': continue
        ns=[n.ref for n in w.nodes]
        if len(ns)<2: continue
        refs.extend(ns);off.append(len(refs));wid.append(w.id)
        for n in ns: tr.add_node(n)
        f.write(json.dumps({x.k:x.v for x in g},ensure_ascii=False)+'\n')
print('ways',len(wid),round(time.time()-t),'s',flush=True)
ids=array('q');la=array('i');lo=array('i')
for n in osmium.FileProcessor('hu.pbf',osmium.osm.NODE).with_filter(tr.id_filter()):
    l=n.location; ids.append(n.id);la.append(l.x and l.y);lo.append(l.x)
print('nodes',len(ids),round(time.time()-t),'s',flush=True)
ids=np.array(ids);o=np.argsort(ids);ids=ids[o]
np.save('ids',ids);np.save('lat',np.array(la)[o]/1e7);np.save('lon',np.array(lo)[o]/1e7)
i=np.searchsorted(ids,np.array(refs));i[i==len(ids)]=0
i[ids[i]!=np.array(refs)]=-1
np.save('idx',i.astype(np.int32));np.save('off',np.array(off));np.save('wid',np.array(wid))
print('done',round(time.time()-t),'s')
