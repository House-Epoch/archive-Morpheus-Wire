"""Supabase migration versions must not collide when old PRs are reconciled."""
from collections import Counter
from pathlib import Path
import re


def test_supabase_migration_versions_are_unique():
    migrations = Path(__file__).resolve().parents[1] / 'supabase' / 'migrations'
    versions = Counter()
    for path in migrations.glob('*.sql'):
        match = re.fullmatch(r'(\d{14})_.+\.sql', path.name)
        assert match, f'Invalid migration name: {path.name}'
        versions[match[1]] += 1
    assert versions
    assert {version: count for version, count in versions.items() if count > 1} == {}
