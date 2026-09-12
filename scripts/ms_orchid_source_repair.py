"""Review or apply the exact owner-approved Orchid source reconciliation."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.storyatom.orchid_source_repair import run_repair


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repair-id', required=True, help='Stable UUID, reused after any uncertain result')
    parser.add_argument('--apply', action='store_true', help='Publish the seven reviewed pointers under a cloud fence')
    args = parser.parse_args()
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Configured project Supabase service connection required')
    try:
        print(json.dumps(await run_repair(client, repair_id=args.repair_id, apply=args.apply), indent=2))
    finally:
        await client.aclose()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'status': 'failed', 'error_type': type(exc).__name__}))
        raise SystemExit(1) from None
