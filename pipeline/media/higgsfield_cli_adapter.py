"""Read-only access to the official Higgsfield CLI's own OAuth session.

Credentials stay with the CLI. Connection checks cannot authorize paid media.
The subscription CLI is a different transport from the paid REST executor.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any


class HiggsfieldCLIAdapter:
    def locate_binary(self) -> str | None:
        # Never use `hf`: it commonly resolves to Hugging Face on this machine.
        candidate = shutil.which("higgsfield")
        if not candidate:
            return None
        path = Path(candidate)
        if path.suffix.lower() in {".cmd", ".ps1"}:
            # Official npm wrapper delegates to this native binary. Resolve it
            # directly so neither shell interpolation nor wrapper grandchildren
            # are involved in OAuth cancellation.
            path = path.parent / "node_modules" / "@higgsfield" / "cli" / "vendor" / "hf.exe"
        return str(path.resolve()) if path.is_file() else None

    @staticmethod
    def _run(binary: str, args: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
        return subprocess.run([binary, *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def status(self, *, live: bool = False) -> dict[str, Any]:
        result: dict[str, Any] = {"installed": False, "authenticated": None,
            "state": "missing", "message": "Install the official @higgsfield/cli, then restart Studio.",
            "version": None, "path": None, "paid_generation_verified": False}
        binary = self.locate_binary()
        if not binary:
            return result
        try:
            version = self._run(binary, ["version"], 5)
            match = re.match(r"^higgsfield (\d+\.\d+\.\d+)\b", version.stdout.strip())
            if version.returncode != 0 or not match:
                result.update(state="unsupported", message="The installed executable did not identify as Higgsfield CLI.")
                return result
            result.update(installed=True, version=match[1], path=binary, state="unchecked",
                message="CLI installed. Check account connection or sign in through your browser.")
            if live:
                probe = self._run(binary, ["account", "status", "--json"])
                if probe.returncode == 0:
                    account = json.loads(probe.stdout)
                    if not isinstance(account, dict) or not account:
                        raise ValueError
                    result.update(authenticated=True, state="authenticated",
                        message="Account connection confirmed. Paid media generation has not been checked.")
                else:
                    # Do not return account output, OAuth URLs, or raw errors.
                    if "No workspace selected" in probe.stderr:
                        result.update(authenticated=None, state="workspace_required", exit_code=probe.returncode,
                            message="Higgsfield requires a selected billing workspace before the account check. "
                                "Use the official CLI workspace list and workspace set commands, then retry. "
                                "No media was submitted.")
                    elif "no response received" in probe.stderr:
                        result.update(authenticated=None, state="connection_failed", exit_code=probe.returncode,
                            message="Higgsfield CLI received no provider response. Check connectivity, then retry.")
                    elif re.search(r"not authenticated|session expired|unauthorized", probe.stderr, re.I):
                        result.update(authenticated=False, state="auth_required", exit_code=probe.returncode,
                            message="Higgsfield CLI authentication is required. Sign in through your browser.")
                    else:
                        result.update(authenticated=None, state="probe_failed", exit_code=probe.returncode,
                            message=f"Account check failed (CLI exit {probe.returncode}). Retry the check.")
        except subprocess.TimeoutExpired:
            result.update(state="timed_out", message="Higgsfield CLI account check timed out. Retry the check.")
        except (OSError, ValueError):
            result.update(state="probe_failed", message="Higgsfield CLI could not return a valid account check.")
        return result

    def model_catalog(self) -> Any:
        """Let local pipeline planning inspect the authenticated provider catalog.

        This is read-only; paid submission still needs the executor's durable
        intent, authorization, and recovery contract before changing transports.
        """
        status = self.status()
        if not status["installed"]:
            raise RuntimeError(status["message"])
        response = self._run(status["path"], ["model", "list", "--json"])
        if response.returncode:
            raise RuntimeError(f"Higgsfield model catalog failed (CLI exit {response.returncode}).")
        try:
            return json.loads(response.stdout)
        except ValueError:
            raise RuntimeError("Higgsfield model catalog returned invalid JSON.") from None
