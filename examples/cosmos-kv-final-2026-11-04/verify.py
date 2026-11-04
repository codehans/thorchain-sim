#!/usr/bin/env python3
"""Verify artifacts, deterministic replays, economic parity and privacy."""
import base64,gzip,hashlib,json,lzma,re
from pathlib import Path

ROOT=Path(__file__).resolve().parent
r=json.loads((ROOT/'results.json').read_text())
for line in (ROOT/'SHA256SUMS').read_text().splitlines():
 digest,name=line.split(maxsplit=1);assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
for label,digest in r['artifact_sha256'].items():
 assert hashlib.sha256(gzip.decompress((ROOT/(label+'.wasm.gz')).read_bytes())).hexdigest()==digest
with lzma.open(ROOT/'replays.jsonl.xz','rt') as f: rows=[json.loads(line) for line in f]
assert len(rows)==136==r['scenarios']
def stable(v):
 if isinstance(v,list):return [stable(x) for x in v]
 if isinstance(v,dict):return {k:stable(x) for k,x in v.items() if k not in {'diagnostics','prepare_nanos','execution_nanos'}}
 return v
cases={}
for row in rows:
 s=row['summary'];assert row['parent_before']==row['parent_after']
 key=(row['candidate'],s['height'],s['objective']);cases.setdefault(key,[]).append(row)
 assert s['wasm_sha256']==r['artifact_sha256'][row['candidate']]
 if row['candidate']=='final':
  assert not s['errors'] and all(n<2_000_000 for n in s['job_gas'])
  assert s['remaining_ledger_hedges']==s['remaining_native_hedges']==0
  assert all(n>=0 for n in s['actor_delta'].values())
 for step in row['result']['steps']:assert step['overrides'][0]['checksum']==s['wasm_sha256']
for values in cases.values():
 assert len(values)==2 and stable(values[0]['result'])==stable(values[1]['result'])
for (candidate,h,obj),values in cases.items():
 if candidate!='deployed' or values[0]['summary']['errors']:continue
 old=values[0];new=cases['final',h,obj][0]
 for key in ['lots','native_receipts','actor_delta']:assert old['summary'][key]==new['summary'][key]
 for a,b in zip(old['result']['steps'],new['result']['steps']):
  for key in ['balances','queue_after','query_results']:assert a[key]==b[key]
probes=json.loads(gzip.decompress((ROOT/'storage-parity.json.gz').read_bytes()))
assert len(probes)==40
for a,b in zip(probes[::2],probes[1::2]):assert a['result']['data']==b['result']['data']
# Hashes refer to the exact source tree. Verify where the matching sources exist.
repo=ROOT.parents[1]
for name,digest in r['sources'].items():
 prefix,relative=name.split('/',1);path=(repo if prefix=='sim' else repo.parent/'rujira')/relative
 assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,name

def privacy(data,depth=0):
 assert not re.search(rb'/(?:Users|home)/[^/\s"\\]+',data), 'local home path in evidence'
 if depth>6:return
 if data[:2]==b'\x1f\x8b':privacy(gzip.decompress(data),depth+1);return
 if data[:6]==b'\xfd7zXZ\x00':privacy(lzma.decompress(data),depth+1);return
 try:value=json.loads(data)
 except (ValueError,UnicodeDecodeError):
  # The replay stream is JSON Lines.
  if data.startswith(b'{') and b'\n' in data:
   for line in data.splitlines():
    if line:privacy(line,depth+1)
  return
 def strings(v):
  if isinstance(v,str):
   privacy(v.encode(),depth+1)
   if len(v)>=8 and len(v)%4==0 and re.fullmatch(r'[A-Za-z0-9+/]*={0,2}',v):
    try:decoded=base64.b64decode(v,validate=True)
    except ValueError:return
    privacy(decoded,depth+1)
  elif isinstance(v,dict):
   for k,x in v.items():strings(k);strings(x)
  elif isinstance(v,list):
   for x in v:strings(x)
 strings(value)
for file in ROOT.iterdir():
 if file.is_file():privacy(file.read_bytes())
print('Verified 136 deterministic full-state replays, 40 storage probes, artifacts, source hashes and encoded privacy.')
