"""Search one share of the queued districts deeply. argv: queue part parts walk_seconds km..."""
import gc,json,os,sys,time,types
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE); DATA=os.environ.get("DATA",HERE+"/data")+"/"
sys.path[:0]=[ROOT,ROOT+"/scripts",HERE]
m=types.ModuleType("gps_art_wizzard.orchestrator"); m.Orchestrator=None; sys.modules["gps_art_wizzard.orchestrator"]=m
import run; b=run.b
from gps_art_wizzard.tools import street_finds as sf
queue,part,parts,walk,*km=sys.argv[1:]; km=[float(x) for x in km]
# An outside judge named these at most once in seven, whatever the streets.
DROP=set("toilet battery submarine truck tulip plug lock teapot space_invader camera shovel pencil baseball_cap rocket bus anvil stairs chess_knight".split())
old=sf._templates(); keep=tuple(t for t in old if t.name not in DROP); sf._templates=lambda:keep; print(len(keep),"templates",flush=True)
shallow=sf.find_leads
sf.find_leads=lambda *a,**k: shallow(*a,**{**k,"positions":6,"refined":80,"per_shape":30})
b.SPARES_PER_SHAPE=6
b.WORK.mkdir(parents=True,exist_ok=True)
for a in json.load(open(HERE+"/"+queue,encoding="utf8"))[int(part)::int(parts)]:
    t=time.time(); b.search([a],"run",km,float(walk)); gc.collect(); print(round(time.time()-t),"s",flush=True)
