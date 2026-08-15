"""Deterministic graph registries exposed to Story Atom agents.

A registry carries only namespaces minted strictly before the current wave.
Nothing here ranks, summarizes, or interprets authored graph truth.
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

__all__=["CUT_PREFIXES","DIALOGUE_PREFIXES","PRE_INDEX_PREFIXES","WAVE_1_PREFIXES","WAVE_2_PREFIXES","WAVE_3_PREFIXES","WAVE_3_5_PREFIXES","serialize","wave_registries"]

def _minted_at(wave:str)->tuple[str,...]:
    return tuple(p for p,ns in canon.NAMESPACES.items() if ns.wave==wave)

WAVE_1_PREFIXES=_minted_at("1")
WAVE_2_PREFIXES=_minted_at("2")
DIALOGUE_PREFIXES=_minted_at("2.5")+("dlgx_",)
# The merged Thematic pass is authored after dialogue and before Chrono.
# It rides in the same upstream registry segment; _available keeps it invisible
# to its own wave and exposes it to Chrono at wave 3.
PRE_INDEX_PREFIXES=_minted_at("2.7")
WAVE_3_PREFIXES=_minted_at("3")
WAVE_3_5_PREFIXES=_minted_at("3.5")
CUT_PREFIXES=_minted_at("4")+_minted_at("5")

@dataclass(frozen=True)
class _RegistrySegment:
    index:float; name:str; title:str; after:str; prefixes:tuple[str,...]

_SEGMENTS=(
 _RegistrySegment(SEG_WAVE1,"wave-1 registries","WAVE-1 REGISTRIES — the ground","1",WAVE_1_PREFIXES),
 _RegistrySegment(SEG_WAVE2,"wave-2 registries","WAVE-2 REGISTRIES — the entities","2",WAVE_2_PREFIXES),
 _RegistrySegment(SEG_DIALOGUE,"upstream registries","UPSTREAM — canonical dialogue plus the pre-index semantic map","2.5",DIALOGUE_PREFIXES+PRE_INDEX_PREFIXES),
 _RegistrySegment(SEG_LENSES,"wave-3 registries","LENS REGISTRIES — post-index readings","3",WAVE_3_PREFIXES+WAVE_3_5_PREFIXES),
 _RegistrySegment(SEG_CUT,"the cut so far","THE CUT SO FAR","4",CUT_PREFIXES),
)
_COMPLETE_NOTE="These registries are complete. Nothing has been summarised, ranked, shortened or left out — if an entity is not here, no agent declared it."

def wave_registries(store:Store,wave:str,*,scope:str|None)->list[Segment]:
    now=wave_number(wave); out=[]
    for spec in _SEGMENTS:
        if now<=wave_number(spec.after):continue
        prefixes=_available(spec.prefixes,now)
        if not prefixes:continue
        out.append(Segment(index=spec.index,name=spec.name,text=f"# {spec.title}\n{_COMPLETE_NOTE}\n\n{serialize(store,prefixes,scope=scope)}",varies_by="wave"))
    return out

def _available(prefixes:Sequence[str],now:float)->tuple[str,...]:
    kept=[]
    for p in prefixes:
        ns=canon.NAMESPACES.get(p)
        if ns is None or not ns.wave or wave_number(ns.wave)<now:kept.append(p)
    return tuple(kept)

def serialize(store:Store,prefixes:Sequence[str],*,scope:str|None)->str:
    return "\n\n".join(_block(store,p,scope=scope) for p in prefixes)

def _block(store:Store,prefix:str,*,scope:str|None)->str:
    nodes=registry(store,prefix,scope=scope); lines=[_heading(prefix,len(nodes))]
    if not nodes:
        lines.append("  (nothing declared in this namespace)"); return "\n".join(lines)
    withheld=tuple(sorted({str(k) for n in nodes for k in n.fields if canon.is_audit_field(str(k))}))
    if withheld:lines.append(f"  (withheld from this payload: {', '.join(withheld)} — audit fields only)")
    for n in nodes:lines.extend(_node_lines(n))
    return "\n".join(lines)
def _heading(prefix,count):
    ns=canon.NAMESPACES.get(prefix)
    return f"## {prefix} — {ns.agent}, wave {ns.wave or 'unassigned'} — {count} declared" if ns else f"## {prefix} — {count} declared — unknown namespace"
def _node_lines(node:Node)->list[str]:
    lines=[node.cid]
    if node.cid_history:lines.append(f"  cid_history: {_json(node.cid_history)}")
    if node.stale:lines.append(f"  stale: {node.stale_reason or 'an upstream node changed'}")
    for key,value in node.fields.items():
        if canon.is_audit_field(str(key)):continue
        lines.extend(_field_lines(str(key),value))
    if node.body:lines.extend(_field_lines("body",node.body))
    return lines
def _field_lines(key:str,value:Any)->list[str]:
    if isinstance(value,str):
        if "\n" in value:return [f"  {key}: |-"]+["    "+line for line in value.split("\n")]
        return [f"  {key}: {value}"]
    return [f"  {key}: {_json(value)}"]
def _json(value:Any)->str:return json.dumps(value,ensure_ascii=False,sort_keys=False,default=str)
