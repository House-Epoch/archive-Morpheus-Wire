"""Local navigator host contracts. Reads the native tables, never legacy projections."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import hashlib

from contracts.local_mcp_runtime import ContractError, confined
from contracts.local_story_core import state_of
from contracts.local_media import state_of as media_state

OPS = {'open_workspace', 'service_status', 'verify_workspace', 'get_connection_status'}


def call_ui(service, name, arguments):
    if not isinstance(arguments, dict) or arguments:
        raise ContractError('host read operations take no arguments')
    doc = service.store.read()
    tables = state_of(doc)['tables']
    media = media_state(doc)
    assets = []
    missing = []
    for asset in media['media'].values():
        if asset.get('internal'):
            continue
        item = dict(asset)
        item['available'] = confined(service.root, item['clean_path']).is_file()
        labels = [link.get('label') for link in media['links'].values() if link['media_id'] == item['media_id'] and link.get('label')]
        if labels:
            item['details'] = {**item.get('details', {}), 'label': labels[0]}
        if not item.get('width') and item.get('display_path'):
            from PIL import Image
            try:
                with Image.open(confined(service.root, item['display_path'])) as preview:
                    item['width'], item['height'] = preview.size
            except OSError:
                pass
        if not item['available']:
            missing.append(item['media_id'])
        assets.append(item)
    ids = {row['id'] for table in ('sa_nodes', 'sa_time_points') for row in tables.get(table, [])}
    links = [row for row in media['links'].values() if not row.get('retired')]
    invalid = [row['link_id'] for row in links if row['node'] not in ids]
    receipt = {'local': True, 'projectId': doc['projectId'], 'revision': doc['revision'],
               'observedAt': datetime.now(timezone.utc).isoformat(), 'contract': 'local-ui/v1'}
    if name == 'service_status':
        return {**receipt, 'service': 'Morpheus local', 'storage': 'project-files',
                'nativeGraph': bool(tables), 'capabilities': ['graph-navigator', 'media-read', 'timeline-edit', 'local-remotion-render'],
                'build': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'runtime': {'node': bool(shutil.which('node')), 'ffmpeg': bool(shutil.which('ffmpeg'))}}
    if name == 'get_connection_status':
        from contracts.higgsfield_local import HiggsfieldCLI
        from pipeline.llm.cli_route_client import SDK_ENTRY
        # Identity is queried through the user's CLI; no token/account fields leave it here.
        try:
            HiggsfieldCLI().profile()
            higgsfield = {'installed': True, 'connection': 'verified'}
        except (ContractError, OSError, TimeoutError) as exc:
            higgsfield = {'installed': bool(shutil.which('higgsfield')), 'connection': 'unavailable', 'error': type(exc).__name__}
        return {**receipt, 'storage': 'readable', 'providers': {
            'higgsfield': higgsfield,
            'cli_route': {'sdkPresent': SDK_ENTRY.is_file(), 'connection': 'not_checked', 'reason': 'A model call is required to verify provider execution.'}},
            'message': 'Local editing needs no provider. Provider execution is never inferred from installation.'}
    if name == 'verify_workspace':
        return {**receipt, 'verified': bool(tables) and not missing and not invalid,
                'checks': {'nativeTables': bool(tables), 'mediaFiles': not missing, 'mediaTargets': not invalid},
                'missingMedia': missing, 'invalidLinks': invalid}
    nodes = [dict(row) for row in tables.get('sa_nodes', []) if not row.get('retired')]
    points = [dict(row) for row in tables.get('sa_time_points', [])]
    return {**receipt, 'status': 'ready' if tables else 'native_graph_required',
            'nodes': nodes, 'timePoints': points, 'edges': tables.get('sa_edges', []),
            'sources': tables.get('sa_sources', []), 'workspaces': tables.get('sa_workspaces', []),
            'media': assets, 'links': links, 'flags': tables.get('sa_flags', []),
            'stream': {'transport': 'revision-poll', 'revision': doc['revision']}}


def main():
    import sys
    from contracts.local_story_atom import LocalStoryAtom
    request = json.load(sys.stdin)
    root = Path(request['projectDir']).resolve(strict=True)
    graph = confined(root, 'graph/project_graph.json')
    if not graph.is_file() or 'revision' not in json.loads(graph.read_text(encoding='utf-8')):
        raise ContractError('This project needs a native Story Atom graph. Its original files were preserved.')
    print(json.dumps(LocalStoryAtom(root).call(request.get('operation', 'open_workspace'), {}), ensure_ascii=True))


if __name__ == '__main__':
    main()
