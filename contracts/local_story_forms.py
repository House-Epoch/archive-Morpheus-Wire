"""Apply frozen Story Atom form fields to a local graph without provider calls."""
from copy import deepcopy
from uuid import uuid4

from contracts.local_mcp_runtime import ContractError


def apply_forms(doc, forms, definitions):
    """Prepare a batch in memory; the caller commits it and the job atomically.

    Unsupported semantic/retirement/state forms fail explicitly. Their schema
    discovery remains available; semantic DAG parity is tracked as a gap.
    """
    original = {n["id"]: n for n in doc["nodes"]}
    changed, edges = {}, []
    for kind, entries in forms.items():
        if kind in {"semantic_relation", "node_retire", "state"} and entries:
            raise ContractError(f"local_unavailable: {kind} needs the frozen semantic/version rules port")
        definition = definitions[kind]
        for entry in entries:
            if not isinstance(entry, dict):
                raise ContractError(f"{kind} entry must be an object")
            target_id = entry.get("time_point") if kind == "time_point" else entry.get("node")
            # flag.node describes the subject; flag.flag is the existing flag ID.
            if kind == "flag":
                target_id = entry.get("flag")
            if target_id in changed:
                raise ContractError("multiple updates to the same node in one form batch")
            target = original.get(target_id)
            if target_id and target is None:
                raise ContractError("form references unknown node")
            if target and target["type"] != kind:
                raise ContractError("form kind differs from target node kind")
            if kind == "time_point" and not target:
                raise ContractError("time_point form requires an existing time_point")
            if target and kind not in {"time_point", "flag"}:
                if entry.get("expected_version") != target.get("fields", {}).get("version", 1):
                    raise ContractError("stale node version")
            known = definition["fields"]
            extra = set(entry) - set(known) - {"node", "expected_version", "flag", "time_point"}
            if extra:
                raise ContractError("unknown form fields: " + ", ".join(sorted(extra)))
            required = [name for name, field in known.items() if field.get("required")]
            if target:
                required = []  # partial updates retain existing required values
            for name in required:
                if entry.get(name) in (None, "", []):
                    raise ContractError(f"{kind}.{name} is required")
            for name, value in entry.items():
                if name not in known or value is None:
                    continue
                field = known[name]
                typ = field["type"]
                valid = {
                    "text": lambda v: isinstance(v, str),
                    "ref": lambda v: isinstance(v, str),
                    "enum": lambda v: v in field["enum"],
                    "text[]": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
                    "ref[]": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
                    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
                    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
                }.get(typ)
                if valid is None or not valid(value):
                    raise ContractError(f"invalid form field {kind}.{name}")
                if typ in {"number", "integer"}:
                    if value < field.get("min", field.get("minimum", float('-inf'))) or value > field.get("max", float('inf')):
                        raise ContractError(f"form field out of range: {kind}.{name}")
                if typ in {"ref", "ref[]"}:
                    refs = value if isinstance(value, list) else [value]
                    for ref in refs:
                        if not ref:
                            continue
                        referenced = changed.get(ref) or original.get(ref)
                        if referenced is None:
                            raise ContractError(f"unknown reference: {kind}.{name}")
                        kinds = field.get("parent_kinds") or field.get("kinds")
                        if name == "time_points" or name == "time_point":
                            kinds = ["time_point"]
                        if isinstance(kinds, list) and referenced["type"] not in kinds:
                            raise ContractError(f"wrong reference kind: {kind}.{name}")
            node_id = target_id or f"{kind}_{uuid4().hex}"
            values = {k: deepcopy(v) for k, v in entry.items() if k not in {"expected_version", "flag"} and (k != "node" or kind == "flag")}
            fields = {**(target.get("fields", {}) if target else {}), **values}
            fields["version"] = (target.get("fields", {}).get("version", 1) + 1) if target else 1
            if kind == "flag":
                fields.setdefault("status", "open")
            changed[node_id] = {"id": node_id, "type": kind, "fields": fields}
            for parent in fields.get("born_from", []):
                edges.append({"from": parent, "to": node_id, "relation": "born_from"})
    return list(changed.values()), [key for key in changed if key in original], edges
