"""Versioned JSON subprocess boundary for consumers; no editable installs.

stdin: {operation: validate|direction|allocate|schema, ...}; stdout is JSON only.
No provider calls or cloud credentials are used by this mechanical protocol.
"""
from __future__ import annotations
import json
import sys
from . import ContractError, VERSION, schema, validate
from .allocation import Candidate, allocate
from .direction import validate_direction


def main() -> int:
    try:
        request = json.load(sys.stdin)
        operation = request["operation"]
        result = None
        if operation == "validate":
            validate(request["type"], request["value"])
        elif operation == "direction":
            validate_direction(request["envelope"], **request["context"])
        elif operation == "allocate":
            slots, reserve = allocate(request["count"], [Candidate(**c) for c in request["candidates"]], request.get("mode", "banded"))
            result = {"frame_ids": slots, "reserve_slots": reserve}
        elif operation == "schema":
            result = schema()
        else:
            raise ContractError("UNKNOWN_OPERATION", "/operation", "unsupported contract operation")
        print(json.dumps({"schema_version": VERSION, "ok": True, "result": result}, ensure_ascii=False))
        return 0
    except (ContractError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"schema_version": VERSION, "ok": False,
                          "code": getattr(exc, "code", "INVALID_REQUEST"),
                          "pointer": getattr(exc, "pointer", "/"),
                          "message": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
