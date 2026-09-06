"""Inspect or explicitly dispatch an exact owned AV audit selection.

No FFmpeg, provider transport, local queue worker or wallet execution occurs in
this CLI. Actual execution belongs to the recognized Railway worker operation.
"""
from __future__ import annotations

import argparse
import asyncio
import json

from persistence import get_persistence_client
from pipeline.production.av_multivideo_operator import (
    CONTROL_FORMAT,
    SELECTION_FORMAT,
    MultivideoAVOperator,
)
from pipeline.production.av_operator import FORMAT, AVOperator, OperatorError


async def main(args):
    client = get_persistence_client()
    try:
        operator = AVOperator(client)
        artifact = await operator.cloud.describe(project_id=args.project_id, user_id=args.user_id,
            artifact_id=args.artifact_id, maximum_bytes=4_000_000)
        reference = artifact.reference()
        document = await operator.document(args.project_id, args.user_id, reference)
        if document.get('format') in {CONTROL_FORMAT, SELECTION_FORMAT}:
            operator = MultivideoAVOperator(client)
        if args.dispatch:
            return await operator.dispatch(source_project_id=args.project_id, user_id=args.user_id,
                selection_reference=reference, worker_revision=args.worker_revision)
        if args.resume:
            return await operator.resume(project_id=args.project_id, user_id=args.user_id,
                control_reference=reference, request_id=args.resume_request_id, reason=args.reason)
        if document.get('format') in {FORMAT, CONTROL_FORMAT}:
            return await operator.inspect_control(args.project_id, args.user_id, reference)
        selected = await operator.load_selection(args.project_id, args.user_id, reference)
        result = await operator.inspect(selected)
        return {key: result[key] for key in ('format', 'source_reference', 'image_count', 'maximum_micro_usd',
            'provider_posts', 'source_bytes_decoded', 'human_accepted')}
    finally:
        await client.aclose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-id', required=True)
    parser.add_argument('--user-id', required=True)
    parser.add_argument('--artifact-id', required=True, help='Exact immutable cloud selection or control artifact')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--dispatch', action='store_true', help='Explicit operator authorization to enqueue the selected pair')
    action.add_argument('--resume', action='store_true', help='Explicit same-job recovery of known paid identities only')
    parser.add_argument('--resume-request-id', help='Exact new UUID for an explicit resume, reused on an uncertain RPC')
    parser.add_argument('--reason', help='Concrete operator reason for resuming the same known paid work')
    parser.add_argument('--worker-revision', help='Deployed worker build revision, required with --dispatch')
    args = parser.parse_args()
    try:
        print(json.dumps(asyncio.run(main(args))))
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: operator output is redacted; no provider execution in this CLI
        print(json.dumps({'status': 'stopped', 'error_type': type(exc).__name__,
            'message': str(exc) if isinstance(exc, OperatorError) else 'Read the exact cloud evidence; no provider execution occurred in this CLI.'}))
        raise SystemExit(1) from None
