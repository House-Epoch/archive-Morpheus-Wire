"""Read-only Git recovery inventory. Writes a new manifest, never edits worktrees.

Ignored runtime files/secrets are not copied. A hash is evidence, not a backup;
missing worktrees and unreadable files remain explicit recovery blockers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ['git', '-C', str(root), *args], capture_output=True,
        env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'}, timeout=90,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace').strip())
    return result.stdout.decode('utf-8', 'surrogateescape')


def file_evidence(root: Path, relative: str) -> dict:
    path = root / relative
    record = {'path': relative}
    try:
        if path.is_symlink():
            record.update(kind='symlink', target=os.readlink(path))
        elif path.is_file():
            before = path.stat()
            with path.open('rb') as source:
                digest = hashlib.file_digest(source, 'sha256').hexdigest()
            after = path.stat()
            record.update(kind='file', size=after.st_size, sha256=digest,
                          stable_during_hash=(before.st_size, before.st_mtime_ns)
                          == (after.st_size, after.st_mtime_ns))
        elif path.is_dir():
            record.update(kind='directory_or_submodule')
        else:
            record.update(kind='absent')
    except OSError as exc:
        record.update(kind='unreadable', error=type(exc).__name__)
    return record


def dirty_files(root: Path) -> list[dict]:
    entries = iter(git(root, 'status', '--porcelain=v1', '-z',
                       '--untracked-files=all').split('\0'))
    records = []
    for entry in entries:
        if not entry:
            continue
        status, relative = entry[:2], entry[3:]
        record = {'status': status, **file_evidence(root, relative)}
        if 'R' in status or 'C' in status:
            record['original_path'] = next(entries)
        records.append(record)
    return records


def snapshot(root: Path) -> dict:
    head = git(root, 'rev-parse', 'HEAD').strip()
    status_before = git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
    record = {'head': head, 'dirty_files': dirty_files(root)}
    modules = git(root, 'submodule', 'status', '--recursive').splitlines()
    record['submodules'] = []
    for line in modules:
        parts = line[1:].split()
        if len(parts) < 2:
            continue
        commit, relative = parts[:2]
        module = root / relative
        item = {'path': relative, 'status_prefix': line[0], 'recorded_head': commit}
        if line[0] != '-' and module.is_dir():
            try:
                item.update(head=git(module, 'rev-parse', 'HEAD').strip(),
                            dirty_files=dirty_files(module))
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                item['error'] = str(exc)
        record['submodules'].append(item)
    record['stable_during_capture'] = (
        head == git(root, 'rev-parse', 'HEAD').strip()
        and status_before == git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
    )
    return record


def capture(root: Path) -> dict:
    main = git(root, 'rev-parse', 'main').strip()
    result = {'schema_version': 2, 'repository': str(root), 'main': main,
              'captured_at': datetime.now(timezone.utc).isoformat(),
              'scope': 'Git-visible dirty files including initialized submodules; no ignored runtime tree copy',
              'recovery_note': 'Hashes do not constitute backup. Preserve all source checkouts until reviewed recovery.',
              'worktrees': [], 'branches': [], 'prior_checkpoint_artifacts': []}
    for block in git(root, 'worktree', 'list', '--porcelain').strip().split('\n\n'):
        entry = {}
        for line in block.splitlines():
            key, _, value = line.partition(' ')
            entry[key] = value or True
        worktree = Path(entry['worktree'])
        if not worktree.is_dir():
            entry['recovery_status'] = 'missing_checkout_preserve_git_refs'
        else:
            try:
                entry.update(snapshot(worktree))
                entry['recovery_status'] = 'preserve_unique_dirty_work' if (
                    entry['dirty_files'] or any(m.get('dirty_files') for m in entry['submodules'])
                ) else 'committed_checkout_review_before_reuse'
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                entry.update(recovery_status='inventory_incomplete', error=str(exc))
        result['worktrees'].append(entry)
        print(json.dumps({'worktree': str(worktree), 'status': entry['recovery_status'],
                          'dirty_files': len(entry.get('dirty_files', [])),
                          'dirty_submodules': sum(bool(m.get('dirty_files')) for m in entry.get('submodules', []))}), flush=True)
    refs = git(root, 'for-each-ref', '--format=%(refname:short)|%(objectname)|%(upstream:short)', 'refs/heads')
    for line in refs.splitlines():
        name, commit, upstream = line.split('|')
        behind, ahead = map(int, git(root, 'rev-list', '--left-right', '--count', f'{main}...{commit}').split())
        result['branches'].append({'name': name, 'head': commit, 'upstream': upstream,
                                   'behind_main': behind, 'ahead_main': ahead,
                                   'classification': 'ancestor_of_main' if not ahead else 'unique_commits_review_required'})
    for path in sorted((root / '.artifacts').glob('morpheus-provenance*')):
        if path.is_file():
            result['prior_checkpoint_artifacts'].append(file_evidence(root, path.relative_to(root).as_posix()))
    result['completed_at'] = datetime.now(timezone.utc).isoformat()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = capture(args.root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create preserves every earlier inventory, even on accidental replay.
    with args.output.open('x', encoding='utf-8') as target:
        json.dump(report, target, ensure_ascii=True, indent=2)
        target.write('\n')
    print(json.dumps({'manifest': str(args.output), 'worktrees': len(report['worktrees']),
                      'branches': len(report['branches'])}), flush=True)


if __name__ == '__main__':
    main()
