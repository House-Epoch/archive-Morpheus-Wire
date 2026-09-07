"""Inspect or apply an exact historical body-reference repair under a cloud fence."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.storyatom.identity_repair import recover_identity


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('project-id', 'owner-user-id', 'repair-id', 'missing', 'correct', 'label'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--declaration-json', type=Path, help='Reviewed source-backed prop declaration JSON')
    parser.add_argument('--stale-reviews-json', type=Path, help='Exact dependency snapshots and review evidence')
    args = parser.parse_args()
    values = vars(args)
    declaration_path = values.pop('declaration_json')
    reviews_path = values.pop('stale_reviews_json')
    if reviews_path:
        values['stale_reviews'] = json.loads(reviews_path.read_text(encoding='utf-8-sig'))
    if declaration_path:
        values['declaration'] = json.loads(declaration_path.read_text(encoding='utf-8-sig'))
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Configured project Supabase service connection required')
    try:
        print(json.dumps(await recover_identity(client, **values), indent=2))
    finally:
        await client.aclose()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'status': 'failed', 'error_type': type(exc).__name__}))
        raise SystemExit(1) from None
