"""PID/creation-time scoped TCP capture; no command lines or payloads collected.

Usage: python scripts/capture_run_network.py EVIDENCE_DIRECTORY
capture-roots.json contains [{"pid": ..., "created": psutil creation time}].
The caller registers roots before launching their children. Existing process
receipts supplement ancestry after an intermediate parent exits. Stop by
creating stop-fast-capture. Sampling is evidence, not a packet firewall: TCP
connections shorter than a sample and UDP are outside this collector's proof.
"""
import ipaddress
import json
from pathlib import Path
import sys
import time
import threading
from datetime import datetime, timezone
import psutil


def capture(base):
    seen = set()
    identities = {}
    history = {}
    roots = {}
    refreshed = 0
    last = time.monotonic()
    samples = 0
    max_gap = 0

    def emit(file, **row):
        with (base / file).open('a', encoding='utf-8') as out:
            out.write(json.dumps({'at': datetime.now(timezone.utc).isoformat(), **row}) + '\n')

    def identity(pid):
        # Recheck creation time to prevent PID reuse from inheriting membership.
        try:
            process = psutil.Process(pid)
            created = process.create_time()
            cached = identities.get(pid)
            if cached and cached['created'] == created:
                return cached
            row = {'pid': pid, 'created': created, 'ppid': process.ppid(), 'process': process.name()}
            identities[pid] = row
            history[pid] = row
            return row
        except psutil.Error:
            return None

    def ancestry(pid):
        chain = []
        visited = set()
        child_created = float('inf')
        while pid and pid not in visited:
            visited.add(pid)
            row = identity(pid) or history.get(pid)
            if not row or row['created'] > child_created:
                return None, chain  # unknown, never silently excluded
            chain.append(row)
            if roots.get(pid) == row['created']:
                return True, chain
            if roots and row['created'] < min(roots.values()):
                # A process predating every run root cannot be its descendant.
                return False, chain
            child_created = row['created']
            pid = row['ppid']
        return False, chain

    def raw_sampler():
        """Socket sampling must not wait for expensive process-name queries."""
        prior = set()
        count = 0
        previous = time.monotonic()
        gap = 0
        while not (base / 'stop-fast-capture').exists():
            tick = time.monotonic()
            try:
                current = set()
                for c in psutil.net_connections(kind='tcp'):
                    if not c.raddr or ipaddress.ip_address(c.raddr.ip).is_loopback:
                        continue
                    key = (c.pid, tuple(c.laddr), tuple(c.raddr), c.status)
                    current.add(key)
                    if key not in prior:
                        emit('raw-tcp.jsonl', pid=c.pid, local=list(c.laddr), remote=list(c.raddr), status=c.status)
                prior = current
                count += 1
                gap = max(gap, tick-previous)
                previous = tick
                if count % 200 == 0:
                    emit('raw-events.jsonl', event='sample', samples=count, maxGapSeconds=gap)
            except Exception as exc:
                emit('raw-events.jsonl', event='error', error=type(exc).__name__)
            time.sleep(max(0, .05-(time.monotonic()-tick)))
        emit('raw-events.jsonl', event='stop', samples=count, maxGapSeconds=gap)

    raw = threading.Thread(target=raw_sampler)
    raw.start()
    emit('fast-events.jsonl', event='start', targetIntervalSeconds=.05)
    while not (base / 'stop-fast-capture').exists():
        tick = time.monotonic()
        try:
            if tick - refreshed > 1:
                roots = {r['pid']: r['created'] for r in json.loads((base / 'capture-roots.json').read_text())}
                # The slower whole-tree collector retains short-lived ancestors.
                receipts = base / 'processes.jsonl'
                if receipts.exists():
                    for line in receipts.read_text().splitlines():
                        row = json.loads(line)
                        history[row['pid']] = {'pid': row['pid'], 'ppid': row['ppid'],
                            'created': row['create_time'], 'process': row['name']}
                refreshed = tick
            for connection in psutil.net_connections(kind='tcp'):
                if not connection.raddr or ipaddress.ip_address(connection.raddr.ip).is_loopback:
                    continue
                row = identity(connection.pid) if connection.pid else None
                key = (connection.pid, row and row['created'], tuple(connection.laddr), tuple(connection.raddr), connection.status)
                if key in seen:
                    continue
                owned, chain = ancestry(connection.pid) if row else (None, [])
                # Unknown identities can be resolved by a later root/ancestor
                # receipt. Keep collecting them until classification succeeds.
                if owned is not None:
                    seen.add(key)
                emit('fast-connections.jsonl' if owned else 'outside-connections.jsonl',
                     owned=owned, ancestry=chain, pid=connection.pid,
                     local=list(connection.laddr), remote=list(connection.raddr), status=connection.status)
            samples += 1
            max_gap = max(max_gap, tick-last)
            last = tick
            if samples % 200 == 0:
                emit('fast-events.jsonl', event='sample', samples=samples, maxGapSeconds=max_gap)
        except Exception as exc:
            emit('fast-events.jsonl', event='error', error=type(exc).__name__)
        time.sleep(max(0, .05 - (time.monotonic()-tick)))
    emit('fast-events.jsonl', event='stop', samples=samples, maxGapSeconds=max_gap)
    raw.join()


if __name__ == '__main__':
    capture(Path(sys.argv[1]).resolve(strict=True))
