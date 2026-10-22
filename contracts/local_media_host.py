"""Studio subprocess boundary. Confirmation is invoked only by Studio's
single-use card handler; the agent-facing JSONL dispatcher has no such method.
"""
import json
from pathlib import Path
import sys
from contracts.local_story_atom import LocalStoryAtom
from contracts.local_media import LocalMedia, state_of


def main():
    request=json.load(sys.stdin)
    root=Path(request['projectDir'])
    graph=root/'graph/project_graph.json'
    if request['action']=='cards' and graph.is_file() and 'revision' not in json.loads(graph.read_text(encoding='utf-8')):
        print(json.dumps({'cards':[],'status':'legacy_project','message':'Native local graph required for media jobs.'}))
        return
    service=LocalStoryAtom(root)
    media=LocalMedia(service)
    if request['action']=='cards':
        doc=service.store.read()
        result={'revision':doc['revision'],'cards':[j for j in state_of(doc)['jobs'].values() if j['state']=='prepared']}
    elif request['action']=='confirm':
        result=media.confirm_card(request['job_id'],request['manifest_hash'],request['expected_version'],request.get('capability'))
    else:
        raise ValueError('unknown host operation')
    print(json.dumps(result))


if __name__=='__main__':
    main()
