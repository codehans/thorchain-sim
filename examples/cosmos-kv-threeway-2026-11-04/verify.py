#!/usr/bin/env python3
"""Verify three matched benchmarks, economics, determinism and privacy."""
import base64,gzip,hashlib,json,lzma,re,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parent
r=json.loads((ROOT/'results.json').read_text())
for line in (ROOT/'SHA256SUMS').read_text().splitlines():
 digest,name=line.split(maxsplit=1);assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
for label,digest in r['artifact_sha256'].items():assert hashlib.sha256(gzip.decompress((ROOT/(label+'.wasm.gz')).read_bytes())).hexdigest()==digest
with lzma.open(ROOT/'replays.jsonl.xz','rt') as f:rows=[json.loads(line) for line in f]
assert len(rows)==204==r['sequence_count']
def stable(v):
 if isinstance(v,list):return [stable(x) for x in v]
 if isinstance(v,dict):return {k:stable(x) for k,x in v.items() if k not in {'diagnostics','prepare_nanos','execution_nanos'}}
 return v
cases={}
for row in rows:
 s=row['summary'];assert row['parent_before']==row['parent_after'];assert s['wasm_sha256']==r['artifact_sha256'][row['candidate']]
 cases.setdefault((row['candidate'],s['height'],s['objective']),[]).append(row)
 assert all(g<2_000_000 for g in s['job_gas'])
 assert s['remaining_ledger_hedges']==s['remaining_native_hedges']==0
 assert all(v>=0 for v in s['actor_delta'].values())
 if row['candidate']=='direct-unlimited':assert not s['errors']
 for step in row['result']['steps']:assert step['overrides'][0]['checksum']==s['wasm_sha256']
for repeats in cases.values():assert len(repeats)==2 and stable(repeats[0]['result'])==stable(repeats[1]['result'])
for (candidate,h,obj),repeats in cases.items():
 if candidate=='direct-unlimited' or repeats[0]['summary']['errors']:continue
 a=repeats[0];b=cases['direct-unlimited',h,obj][0]
 for k in ['lots','native_receipts','actor_delta']:assert a['summary'][k]==b['summary'][k]
 for x,y in zip(a['result']['steps'],b['result']['steps']):
  for k in ['balances','queue_after','query_results']:assert x[k]==y[k]
key=lambda s:(s['height'],s['objective'],s['repeat'])
common=set.intersection(*[{key(s) for s in values if not s['errors']} for values in r['summaries'].values()]);assert len(common)==52
for label,values in r['summaries'].items():
 assert len(values)==68
 for sample in ['all_samples','common_completed_samples']:
  selected=values if sample=='all_samples' else [s for s in values if key(s) in common]
  jobs=[g for s in selected for g in s['job_gas']];totals=[sum(s['job_gas']) for s in selected];expected=r['statistics'][label][sample]
  assert expected['mean_job_gas']==statistics.mean(jobs) and expected['max_job_gas']==max(jobs)
  assert expected['mean_cohort_gas']==statistics.mean(totals) and expected['max_cohort_gas']==max(totals)
repo=ROOT.parents[1]
for name,digest in r['sources'].items():
 prefix,relative=name.split('/',1);p=(repo if prefix=='sim' else repo.parent/'rujira')/relative
 assert hashlib.sha256(p.read_bytes()).hexdigest()==digest,name

def privacy(data,depth=0):
 assert not re.search(rb'/(?:Users|home)/[^/\s"\\]+',data),'local home path in evidence'
 if depth>6:return
 if data[:2]==b'\x1f\x8b':privacy(gzip.decompress(data),depth+1);return
 if data[:6]==b'\xfd7zXZ\x00':privacy(lzma.decompress(data),depth+1);return
 try:value=json.loads(data)
 except (ValueError,UnicodeDecodeError):
  if data.startswith(b'{') and b'\n' in data:
   for line in data.splitlines():
    if line:privacy(line,depth+1)
  return
 def visit(v):
  if isinstance(v,str):
   privacy(v.encode(),depth+1)
   if len(v)>=8 and len(v)%4==0 and re.fullmatch(r'[A-Za-z0-9+/]*={0,2}',v):
    try:b=base64.b64decode(v,validate=True)
    except ValueError:return
    privacy(b,depth+1)
  elif isinstance(v,dict):
   for k,x in v.items():visit(k);visit(x)
  elif isinstance(v,list):
   for x in v:visit(x)
 visit(value)
for p in ROOT.iterdir():
 if p.is_file():privacy(p.read_bytes())
print('Verified 204 matched deterministic sequences, all gas statistics, economic parity, artifacts, sources and encoded privacy.')
