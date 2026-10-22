from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
import json
from contracts.local_mcp_runtime import ProjectStore, ContractError
root = Path('docs/local-rebuild/evidence/phase2') / ('bulk-roundtrip-' + __import__('uuid').uuid4().hex[:10])
store = ProjectStore(root)
store.grant_lease('phase2-lease-001', 'phase2-run-001', 0)
request = {'contractVersion':'local-mcp/v1','projectId':'phase2-disposable','expectedRevision':0,'sourceRevision':0,'idempotencyKey':'phase2-import-001','writer':{'kind':'coordinator','runId':'phase2-run-001','attemptId':'phase2-attempt-001','leaseId':'phase2-lease-001'},'nodes':[{'id':'time_0001','type':'time_point','label':'A quiet beginning','fields':{'text':'A quiet beginning.'}}],'edges':[]}
first = store.import_graph(request)
replay = store.import_graph(request)
assert first['revision'] == 1 and not first['replayed']
assert replay['revision'] == 1 and replay['replayed']
with store._connect() as db: db.execute('DELETE FROM graph_index')
recovered = ProjectStore(root)
with recovered._connect() as db: index = db.execute('SELECT revision,node_count,edge_count FROM graph_index').fetchone()
assert index == (1,1,0)
(root/'roundtrip-evidence.json').write_text(json.dumps({'request':request,'firstImport':first,'idempotentReplay':replay,'recoveredIndex':{'revision':index[0],'nodes':index[1],'edges':index[2]},'canonicalGraphSha256':__import__('hashlib').sha256(recovered.graph_path.read_bytes()).hexdigest()}, indent=2)+'\n',encoding='utf-8')
print(json.dumps({'firstImport':first,'idempotentReplay':replay,'recoveredIndex':index,'graph':str(recovered.graph_path)}))



