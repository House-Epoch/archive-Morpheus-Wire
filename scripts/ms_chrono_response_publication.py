"""Review or publish the exact saved Orchid Chrono response without a provider."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.storyatom.chrono_publication import run_publication


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publication-id', required=True, help='Stable UUID reused after uncertain delivery')
    parser.add_argument('--build-revision', required=True, help='Exact 40-character deployed commit')
    parser.add_argument('--apply', action='store_true', help='Publish validated saved response under the project fence')
    args = parser.parse_args()
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Configured cloud persistence required')
    try:
        print(json.dumps(await run_publication(client, publication_id=args.publication_id,
            build_revision=args.build_revision, apply=args.apply), indent=2))
    finally:
        await client.aclose()


if __name__ == '__main__':
    asyncio.run(main())
