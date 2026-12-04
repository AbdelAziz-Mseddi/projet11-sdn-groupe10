"""Contrôle de cohérence du squelette, sans privilèges réseau ni dépendance SDN."""
from pathlib import Path
import json
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]

def read(path):return json.loads((ROOT/path).read_text())
top=read('config/topology.json');assert len(top['hosts'])==4 and len(top['switches'])==4 and len(top['links'])==8
ports=set();adj={}
for link in top['links']:
 assert len(link['directions'])==2
 a,b=link['endpoints']
 for ep in [a,b]:
  key=(ep['node'],ep['port']);assert key not in ports,key;ports.add(key)
 adj.setdefault(a['node'],set()).add(b['node']);adj.setdefault(b['node'],set()).add(a['node'])
for path in top['paths'].values():
 for a,b in zip(path,path[1:]):assert b in adj[a],(a,b)
schemas=sorted((ROOT/'contracts').glob('*.schema.json'))
for path in schemas:Draft202012Validator.check_schema(json.loads(path.read_text(encoding='utf-8')))
tasks=read('coordination/tasks.json');byid={t['id']:t for t in tasks};assert len(byid)==len(tasks)
visiting=set();done=set()
def visit(id):
 assert id in byid,id
 assert id not in visiting,'Cycle de tâches : '+id
 if id in done:return
 visiting.add(id)
 for dep in byid[id]['deps']:visit(dep)
 visiting.remove(id);done.add(id)
for id in byid:visit(id)
b=read('config/benchmarks.json');total=0
for name in ['B1','B2','B3']:
 block=b[name];count=len(block['strategies'])*len(block['profiles'])*b['repetitions'];assert count==block['new_runs'];total+=count
assert total==b['unique_runs']==150
assert b['warmup_s']+b['reference_s']+(b['event_end_s']-b['event_start_s'])+b['recovery_s']==b['run_duration_s']
print(f'Catalogue cohérent ; {len(schemas)} schémas valides ; {len(tasks)} tâches sans cycle ; 150 essais prévus. Aucun essai réseau exécuté.')
