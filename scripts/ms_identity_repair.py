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
    args = parser.parse_args()
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Configured project Supabase service connection required')
    try:
        print(json.dumps(await recover_identity(client, **vars(args)), indent=2))
    finally:
        await client.aclose()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'status': 'failed', 'error_type': type(exc).__name__}))
        raise SystemExit(1) from None
