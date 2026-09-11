"""Durable in-memory recovery rows for composed cloud adapter tests.

The actual SQL migration suite proves ownership, fencing, scheduling locks and
accounting isolation. This double exercises adapter behavior across new service
instances without making local scratch an authority.
"""
from copy import deepcopy
from datetime import datetime, timedelta


def install_recovery_rpc(db):
    previous = getattr(db, 'rpc', None)
    rows = db.provider_recovery_rows = {}

    async def rpc(name, values):
        if name != 'morpheuswire_provider_recovery_step':
            if previous is None:
                raise AssertionError('Unimplemented RPC: '+name)
            return await previous(name, values)
        from pipeline.directing import paid
        now = paid.datetime.now(paid.timezone.utc)
        key, action = values['p_attempt_id'], values['p_action']
        observation = values['p_observation']
        row = rows.get(key)
        if action == 'claim':
            allowed = row is None or row['status'] == 'recovered' or (
                row['status'] == 'waiting' and datetime.fromisoformat(row['next_check_at']) <= now)
            return {**deepcopy(row or {}), 'check_allowed': allowed}
        if action == 'unavailable':
            if row and row['status'] in {'response_unavailable', 'reconciliation_required'}:
                return deepcopy(row)
            if row is None:
                first = datetime.fromisoformat(observation['first_unavailable_at'])
                row = rows[key] = {'attempt_id': key, 'provider_request_id': observation['provider_request_id'],
                    'status': 'waiting', 'first_unavailable_at': first.isoformat(),
                    'expires_at': (first + timedelta(minutes=10)).isoformat(), 'check_count': 0}
            expires = datetime.fromisoformat(row['expires_at'])
            row.update(last_checked_at=now.isoformat(), check_count=row['check_count']+1,
                diagnostic_reference=observation['diagnostic_reference'])
            if now >= expires and observation.get('failure_class') == 'provider_response_unavailable':
                row.update(status='response_unavailable', next_check_at=None)
            else:
                row['next_check_at'] = min(now+timedelta(seconds=min(240,120*row['check_count'])), expires).isoformat()
            return deepcopy(row)
        if action in {'recovered', 'check_failed'}:
            if row is None:
                return {}
            if action == 'recovered':
                row.update(status='recovered', next_check_at=None)
            elif now >= datetime.fromisoformat(row['expires_at']):
                row.update(status='reconciliation_required', next_check_at=None)
            return deepcopy(row)
        raise AssertionError('Unimplemented recovery action: '+action)

    db.rpc = rpc
