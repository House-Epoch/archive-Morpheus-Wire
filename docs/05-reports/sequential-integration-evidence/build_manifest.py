"""Rebuild the evidence index from owned checkouts, without copying source blobs."""
import gzip
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
VENDOR = ROOT / 'vendors/story_atom'
BASE = 'aa801f2fe8629fe0175bcede6397af80421b16bc'
MAIN = '5cf1f70c5621ca9eed765035de5f22b6abc4340e'
VBASE = 'd050322f5b1fcf96f141b0a1b4e1cd1e837e0251'


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', *args], cwd=cwd, text=True, encoding='utf-8').strip()


def changes(base, cwd=ROOT):
    return [dict(zip(('status', 'path'), line.split('\t', 1)))
            for line in git('diff', '--name-status', base, 'HEAD', cwd=cwd).splitlines()]


def files(base, head):
    return git('diff', '--name-only', base, head).splitlines()


dispositions = {
    787: 'Merged initial foundation and latest Q01-Q03 corrections once; remaining runtime gates open.',
    785: 'Integration base; retain recovery/contract fixes and historical prompt releases.',
    783: 'Already ancestor of #785; do not integrate again.',
    760: 'Inspected; defer useful reasoning to NEW immutable release, do not restore scene prerequisites.',
    762: 'Inspected; authenticated streaming exports and projection useful but not ported in this increment.',
    692: 'Inspected AV migrations/runtime overlap; do not replay historical migrations.',
    708: 'Inspected audit/admission overlap; no blind removal or duplicated policy changes.',
    780: 'Historical report preserved as dated evidence, not current execution proof.',
    784: 'Historical report preserved as dated evidence, not current execution proof.',
}
snapshot = OUT / 'pr-snapshot.json'
prior = json.loads(snapshot.read_text(encoding='utf-8-sig')) if snapshot.exists() else []
prs = []
for item in prior:
    number, head, base = item['number'], item['headRefOid'], item['baseRefOid']
    if number == 787:
        head = 'a601adc94fb7bdeceb7db9af5581b03ce3f45ad0'
    paths = files(base, head)
    prs.append({'number': number, 'head': head, 'base': base, 'disposition': dispositions[number],
                'files': paths, 'migrations': [p for p in paths if p.startswith('supabase/migrations/')],
                'prompt_paths': [p for p in paths if 'prompt' in p.lower() or 'schema' in p.lower()]})

# Preserve exact raw logs while keeping generated evidence compact. No live
# provider/source content is collected here. Do not archive downloaded web pages
# or full PR discussion snapshots.
for path in OUT.glob('*.log'):
    if path.name.startswith('full-consumer-'):
        continue  # caller freezes these only after completion
    path.with_suffix('.txt.gz').write_bytes(gzip.compress(path.read_bytes(), mtime=0))

manifest = {'consumer_code_head': git('rev-parse', 'HEAD'), 'consumer_integration_base': BASE,
            'consumer_main': MAIN, 'vendor_head': git('rev-parse', 'HEAD', cwd=VENDOR),
            'vendor_base': VBASE, 'vendor_pin': (ROOT/'vendors/STORY_ATOM_REF').read_text().strip(),
            'consumer_changes_from_stack': changes(BASE), 'consumer_changes_from_main': changes(MAIN),
            'vendor_changes': changes(VBASE, VENDOR), 'overlap': prs,
            'new_prompt_release': None, 'prompt_note': 'Existing immutable releases retained; new sequential release is missing.',
            'new_migration': 'supabase/migrations/20260913105750_ms_sequential_frame_position_guard.sql',
            'production_migration_applied': False, 'artifacts': []}
for path in sorted(OUT.iterdir()):
    if path.suffix == '.gz' or path.name in ('platform.txt', 'python-packages.txt', 'ffmpeg.txt', 'runtime-readonly.json', 'test-results.md'):
        manifest['artifacts'].append({'path': path.name, 'bytes': path.stat().st_size,
                                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
for item in manifest['consumer_changes_from_stack']:
    path = ROOT/item['path']
    if path.is_file():
        item['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        item['git_blob'] = git('rev-parse', 'HEAD:'+item['path'])
(OUT/'revision-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
