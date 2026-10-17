#!/usr/bin/env python3
"""Pinned Laya tokenizer only, no model weights, inference, credentials or OCR.
Usage: python scripts/storyatom-v2-tokenize.py SOURCE.txt INDEX.json [--tokenizer PATH]
The output owns source coordinates. Never swap a tokenizer within one revision.
"""
import argparse, hashlib, json, urllib.request
from pathlib import Path

REVISION = '7b928d828b7b0e022f929d9bd2e44165aa270148'
MODEL = 'convaiinnovations/laya'
EXPECTED_SHA256 = '6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30'
URL = f'https://huggingface.co/{MODEL}/resolve/{REVISION}/tokenizer/tokenizer.json'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path);parser.add_argument('output',type=Path)
    parser.add_argument('--tokenizer',type=Path,default=Path.home()/'.cache/storyatom/laya-tokenizer.json')
    a=parser.parse_args()
    from tokenizers import Tokenizer
    if not a.tokenizer.exists():
        a.tokenizer.parent.mkdir(parents=True,exist_ok=True)
        with urllib.request.urlopen(URL,timeout=45) as response: data=response.read()
        json.loads(data)
        a.tokenizer.write_bytes(data)
    if hashlib.sha256(a.tokenizer.read_bytes()).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Pinned tokenizer checksum mismatch; do not reuse or relabel this cache')
    tokenizer=Tokenizer.from_file(str(a.tokenizer))
    tokenizer.no_truncation(); tokenizer.no_padding()
    # Preserve CRLF and all original UTF-8 bytes; universal-newline reads drift JS offsets.
    text=a.source.read_bytes().decode('utf8')
    encoding=tokenizer.encode(text,add_special_tokens=False)
    offsets=encoding.offsets
    utf16=[0]
    for char in text: utf16.append(utf16[-1]+len(char.encode('utf-16-le'))//2)
    tokens=[dict(id=i,start=utf16[b],end=utf16[e]) for i,(b,e) in zip(encoding.ids,offsets)]
    costs=[]
    for start in range(0,len(tokens),25):
        end=min(len(tokens),start+25)
        raw=text[offsets[start][0]:offsets[end-1][1]]
        costs.append(len(tokenizer.encode(raw,add_special_tokens=False).ids))
    result=dict(source_sha256=hashlib.sha256(text.encode()).hexdigest(),tokenizer_id=MODEL,
        tokenizer_revision=REVISION,tokenizer_sha256=hashlib.sha256(a.tokenizer.read_bytes()).hexdigest(),
        coordinate_unit='utf16_code_units',tokens=tokens,slice_token_costs=costs)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,separators=(',',':')),encoding='utf8')
    print(json.dumps({k:result[k] for k in ('source_sha256','tokenizer_revision','tokenizer_sha256')}|dict(tokens=len(tokens),slices=len(costs),output=str(a.output))))
if __name__=='__main__': main()
