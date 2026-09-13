"""Mechanical MS SDK calls through the pinned Story Atom subprocess.

The SDK is not copied or imported from a sibling checkout. Deployment restores
the same committed Git submodule as development, and the normal pin preflight
applies before every contract subprocess.
"""
from __future__ import annotations
import asyncio
import json
import os
import sys
import subprocess

from core.vendor_pins import STORY_ATOM_PINNED_REF, story_atom_installed_ref, vendors_root


class HandoffContractError(ValueError):
    def __init__(self, message, *, code=None, pointer=None):
        self.code, self.pointer = code, pointer
        super().__init__(message)


def contract_call_sync(request: dict) -> dict:
    """Mechanical boundary for the synchronous authoring worker only.

    Never use on the gateway event loop. The same pin and credential isolation
    as contract_call apply; this does not execute semantic or provider work.
    """
    if story_atom_installed_ref() != STORY_ATOM_PINNED_REF:
        raise HandoffContractError('Story Atom installed revision does not match vendors/STORY_ATOM_REF')
    env = {key: value for key, value in os.environ.items() if key in
           {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL'}}
    env['PYTHONUTF8'] = '1'
    try:
        proc = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
            cwd=str(vendors_root() / 'story_atom'), env=env,
            input=json.dumps(request, ensure_ascii=False, allow_nan=False).encode(),
            capture_output=True, timeout=30)
        response = json.loads(proc.stdout)
    except (subprocess.TimeoutExpired, ValueError, UnicodeError) as exc:
        raise HandoffContractError('Story Atom mechanical contract did not return a complete response') from exc
    if proc.returncode or not response.get('ok'):
        raise HandoffContractError(f"{response.get('code', 'CONTRACT_ERROR')} at {response.get('pointer', '/')}",
            code=response.get('code', 'CONTRACT_ERROR'), pointer=response.get('pointer', '/'))
    return response


async def contract_call(request: dict) -> dict:
    if story_atom_installed_ref() != STORY_ATOM_PINNED_REF:
        raise HandoffContractError("Story Atom installed revision does not match vendors/STORY_ATOM_REF")
    vendor = vendors_root() / "story_atom"
    if not (vendor / "storyatom/contracts/__main__.py").is_file():
        raise HandoffContractError("Pinned Story Atom does not implement ms.handoff/1.0.0")
    # This mechanical subprocess needs no provider/storage credentials.
    env = {key: value for key, value in os.environ.items() if key in
           {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL"}}
    env["PYTHONUTF8"] = "1"
    proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "storyatom.contracts",
        cwd=str(vendor), env=env, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(json.dumps(request, ensure_ascii=False, allow_nan=False).encode()), timeout=30)
    except BaseException:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    try:
        response = json.loads(stdout)
    except (ValueError, UnicodeError) as exc:
        raise HandoffContractError("Story Atom contract subprocess returned an invalid response") from exc
    if proc.returncode or not response.get("ok"):
        # Return rule/pointer only; rejected values can be private source data.
        raise HandoffContractError(f"{response.get('code', 'CONTRACT_ERROR')} at {response.get('pointer', '/')}",
            code=response.get("code", "CONTRACT_ERROR"), pointer=response.get("pointer", "/"))
    return response
