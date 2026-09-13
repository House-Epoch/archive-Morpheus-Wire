"""Deterministic graph registries exposed to Story Atom agents.

Registry availability follows the executable roster, not stale descriptive wave
metadata in canon. This matters during migrations such as Arc's 3.4 execution
stage: scheduling truth must determine what a later agent can actually read.
"""
from __future__ import annotations
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from storyatom import canon
from storyatom.context.assembly import SEG_CUT,SEG_DIALOGUE,SEG_LENSES,SEG_WAVE1,SEG_WAVE2,Segment,wave_number
from storyatom.store.db import Node,Store
from storyatom.store.query import registry
from storyatom.waves.spec import AGENTS

__all__=["CUT_PREFIXES","DIALOGUE_PREFIXES","PRE_INDEX_PREFIXES","WAVE_1_PREFIXES",
"WAVE_2_PREFIXES","WAVE_3_PREFIXES","WAVE_3_4_PREFIXES","WAVE_3_5_PREFIXES",
"serialize","wave_registries"]

def _execution_wave(prefix:str)->str|None:
    if prefix in canon.LEGACY_NAMESPACES:return None
    ns=canon.NAMESPACES.get(prefix)
    if ns is None:return None
    spec=AGENTS.get(ns.agent)
    return spec.wave if spec is not None and prefix in spec.namespaces else ns.wave

def _minted_at(wave:str)->tuple[str,...]:
    return tuple(p for p in canon.NAMESPACES if _execution_wave(p)==wave)

WAVE_1_PREFIXES=_minted_at("1")
# Body declarations are minted at 2.2, not 2. Including that namespace in
# the entity segment exposes it after 2.2; _available still excludes a
# producer's own wave, so the body roster cannot read its own new output.
WAVE_2_PREFIXES=_minted_at("2")+_minted_at("2.2")
# Downstream of wave 2.5 consumes mechanical `spk_` tags (and later `dlgx_`).
# Parent `dlg_` stays store provenance and is not dumped into later payloads.
DIALOGUE_PREFIXES=("spk_",)+("dlgx_",)
# Both independent 2.7 readings live here. _available keeps each invisible to
# itself while making both available to Chrono at 3.
PRE_INDEX_PREFIXES=_minted_at("2.7")
WAVE_3_PREFIXES=_minted_at("3")
WAVE_3_4_PREFIXES=_minted_at("3.4")
WAVE_3_5_PREFIXES=_minted_at("3.5")
CUT_PREFIXES=_minted_at("4")+_minted_at("5")

@dataclass(frozen=True)
class _RegistrySegment:
    index:float; name:str; title:str; after:str; prefixes:tuple[str,...]

_SEGMENTS=(
 _RegistrySegment(SEG_WAVE1,"wave-1 registries","WAVE-1 REGISTRIES — the ground","1",WAVE_1_PREFIXES),
 _RegistrySegment(SEG_WAVE2,"wave-2 registries","WAVE-2 REGISTRIES — the entities","2",WAVE_2_PREFIXES),
 _RegistrySegment(SEG_DIALOGUE,"upstream registries",
   "UPSTREAM — canonical dialogue plus independent pre-index semantic and story-space maps",
   "2.5",DIALOGUE_PREFIXES+PRE_INDEX_PREFIXES),
 _RegistrySegment(SEG_LENSES,"post-index registries","POST-INDEX — event, Arc and performance readings",
   "3",WAVE_3_PREFIXES+WAVE_3_4_PREFIXES+WAVE_3_5_PREFIXES),
 _RegistrySegment(SEG_CUT,"the cut so far","THE CUT SO FAR","4",CUT_PREFIXES),
)
_COMPLETE_NOTE="These registries are complete. Nothing has been summarised, ranked, shortened or left out — if an entity is not here, no agent declared it."

def wave_registries(store:Store,wave:str,*,scope:str|None)->list[Segment]:
    now=wave_number(wave); out=[]
    for spec in _SEGMENTS:
        if now<=wave_number(spec.after):continue
        prefixes=_available(spec.prefixes,now)
        if not prefixes:continue
        out.append(Segment(index=spec.index,name=spec.name,
            text=f"# {spec.title}\n{_COMPLETE_NOTE}\n\n{serialize(store,prefixes,scope=scope)}",
            varies_by="wave"))
    return out

def _available(prefixes:Sequence[str],now:float)->tuple[str,...]:
    kept=[]
    for p in prefixes:
        minted=_execution_wave(p)
        if minted is None or wave_number(minted)<now:kept.append(p)
    return tuple(kept)

def serialize(store:Store,prefixes:Sequence[str],*,scope:str|None)->str:
    return "\n\n".join(_block(store,p,scope=scope) for p in prefixes)

def _block(store:Store,prefix:str,*,scope:str|None)->str:
    nodes=registry(store,prefix,scope=scope); lines=[_heading(prefix,len(nodes))]
    if not nodes:
        lines.append("  (nothing declared in this namespace)"); return "\n".join(lines)
    withheld=tuple(sorted({str(k) for n in nodes for k in n.fields if canon.is_audit_field(str(k))}))
    if withheld:lines.append(f"  (withheld from this payload: {', '.join(withheld)} — audit fields only)")
    for n in nodes:lines.extend(_node_lines(n, store))
    return "\n".join(lines)

def _heading(prefix,count):
    ns=canon.NAMESPACES.get(prefix)
    if not ns:return f"## {prefix} — {count} declared — unknown namespace"
    wave=_execution_wave(prefix) or ns.wave or "unassigned"
    return f"## {prefix} — {ns.agent}, execution wave {wave} — {count} declared"

def _node_lines(node:Node, store:Store|None=None)->list[str]:
    lines=[node.cid]
    if node.cid_history:lines.append(f"  cid_history: {_json(node.cid_history)}")
    if node.stale:lines.append(f"  stale: {node.stale_reason or 'an upstream node changed'}")
    for key,value in node.fields.items():
        if canon.is_audit_field(str(key)):continue
        lines.extend(_field_lines(str(key),value))
    if node.body:lines.extend(_field_lines("body",node.body))
    if store is not None:
        for edge in store.edges_from(node.cid):
            lines.append(f"  edge {edge.type} -> {edge.to_cid}")
    return lines

def _field_lines(key:str,value:Any)->list[str]:
    if isinstance(value,str):
        if "\n" in value:return [f"  {key}: |-"]+["    "+line for line in value.split("\n")]
        return [f"  {key}: {value}"]
    return [f"  {key}: {_json(value)}"]

def _json(value:Any)->str:return json.dumps(value,ensure_ascii=False,sort_keys=False,default=str)
