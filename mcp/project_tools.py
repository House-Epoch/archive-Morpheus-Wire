"""Project-confined lifecycle/PREGRAPH tools shared by MCP and terminal clients."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

from contracts.local_mcp_runtime import ContractError, confined


def tool_list():
    def tool(name, description, properties, required=()):
        return {'name': name, 'description': description, 'inputSchema': {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}}
    string = {'type': 'string', 'minLength': 1}
    return [
        tool('project_initialize', 'Create or open this bound local project; never selects another directory.', {'name': string}, ['name']),
        tool('project_source', 'Add a UTF-8 source to this project before PREGRAPH. Existing source bytes cannot be overwritten. Omit text to read an existing project-relative file.', {'path': string, 'text': string}, ['path']),
        tool('pregraph_run', 'Run/resume both PREGRAPH stages on a project source. Real cli-route light agents, at most ten; one canonical import. This may take several minutes. Do not first call story_atom_start: PREGRAPH creates the native source itself.', {'run_id': string, 'source_path': string, 'provider': {'enum': ['codex']}, 'model': {'enum': ['gpt-6-luna']}, 'timeout': {'type': 'integer', 'minimum': 30, 'maximum': 900}}, ['run_id', 'source_path']),
        tool('pregraph_status', 'Read durable PREGRAPH coverage, attempts and actual canonical import receipt.', {'run_id': string}, ['run_id']),
        tool('pregraph_retry_failed', 'After a real implementation fix, archive failed attempts and start a bounded correction cohort on the same source. Accepted results stay unchanged. No retry without changed implementation.', {'run_id': string, 'reason': string}, ['run_id', 'reason']),
    ]


def summary(job):
    run = job.read()
    return {**{k: run[k] for k in ('runId', 'status', 'sourceName', 'sourceSha256', 'peakActive', 'durationSeconds', 'stageA', 'stageB')},
            'points': len(run['points']), 'accepted': sum(p['status'] == 'accepted' for p in run['points']),
            'failures': [{'point': p['id'], 'errors': [a.get('error') for a in p['attempts'] if a.get('error')]} for p in run['points'] if p['status'] != 'accepted'],
            'alignmentErrors': [a.get('error') for a in run['alignment']['attempts'] if a.get('error')],
            'alignmentAttempts': len(run['alignment']['attempts']),
            'canonicalImport': run['alignment'].get('receipt'), 'manifest': str(job.path)}


def call(root, name, args):
    root = Path(root).resolve(strict=True)
    if name == 'project_initialize':
        from core.local_project import LocalProject
        if not (root / 'project.json').exists():
            # MCP may already have created the canonical store/journal in the bound
            # directory. Initialize metadata in place, without silently suffixing it.
            from core.local_project import ProjectManifest, slugify
            from pipeline.pregraph import now, atomic_json
            from uuid import uuid4
            from dataclasses import asdict
            manifest = ProjectManifest(id='proj_'+uuid4().hex[:12], name=args['name'], slug=slugify(args['name']), created_at=now(), updated_at=now())
            atomic_json(root / 'project.json', asdict(manifest))
        project = LocalProject(root)
        return {'projectRoot': str(root), 'name': project.get_manifest().name, 'transcript': str(root / 'chat/transcript.jsonl')}
    if name == 'project_source':
        target = confined(root, args['path'])
        if root / 'source' not in target.parents or target.suffix.lower() not in {'.txt', '.md', '.fountain'}:
            raise ContractError('source must be a text file beneath source/')
        if 'text' in args:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x', encoding='utf-8') as out:
                out.write(args['text'])
        text = target.read_text(encoding='utf-8-sig')
        return {'path': str(target.relative_to(root)), 'text': text, 'words': len(text.split()), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}
    from pipeline.pregraph import Pregraph
    job = Pregraph(root, args['run_id'])
    if name == 'pregraph_status':
        return summary(job)
    if name == 'pregraph_retry_failed':
        job.retry_failed(args['reason'])
        job.run()
        return summary(job)
    source = confined(root, args['source_path'])
    if root / 'source' not in source.parents:
        raise ContractError('PREGRAPH source must be beneath source/')
    text = source.read_text(encoding='utf-8-sig')
    if not job.path.exists():
        from pipeline.llm import cli_route_client
        # Connectivity is established with an actual provider call, not inferred
        # from executable presence or a caller-supplied connected=true claim.
        receipt = cli_route_client.call('codex', 'Reply exactly MORPHEUS_READY.', cwd=root, model='gpt-6-luna', effort='low', timeout=60, read_only=True)
        if receipt.get('exitCode') != 0 or 'MORPHEUS_READY' not in receipt.get('text', ''):
            raise ContractError('PREGRAPH CLI connectivity probe failed')
        model = {'provider': 'codex', 'model': 'gpt-6-luna', 'effort': 'low', 'lowestEffort': 'low', 'light': True, 'costRank': 0, 'connected': True,
                 'evidence': {k: receipt.get(k) for k in ('provider', 'model', 'effort', 'sessionId', 'exitCode')}}
        job.create(text, connected=[model], last_selected=model, timeout=args.get('timeout', 180), source_name=source.name)
    elif job.read()['sourceSha256'] != hashlib.sha256(text.encode()).hexdigest():
        raise ContractError('resume source does not match original run')
    job.run()
    return summary(job)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('tool')
    parser.add_argument('--arguments', default='{}', help='JSON object, or - to read stdin')
    args = parser.parse_args()
    from mcp.project_chat_server import dispatch, tool_list as all_tools
    if args.tool == 'list':
        result = all_tools()
    else:
        result = dispatch(args.project, args.tool, json.load(sys.stdin) if args.arguments == '-' else json.loads(args.arguments))
    print(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
