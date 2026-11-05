#!/usr/bin/env python3
"""Verify actual live observations, diagnostics, backing and privacy."""
import base64,collections,gzip,hashlib,json,lzma,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parent
for line in (ROOT/'SHA256SUMS').read_text().splitlines():
 digest,name=line.split('  ',1)
 assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
read=lambda n:json.loads((ROOT/n).read_text())
r=read('results.json');old=read('previous-summary.json');new=read('summary.json');fund=read('settlement-state.json')
rows=[json.loads(x)for x in lzma.decompress((ROOT/'observations.jsonl.xz').read_bytes()).splitlines()]
assert [x['height']for x in rows]==list(range(r['previous_scan_height']+1,r['observed_through_height']+1))
assert len(rows)==r['new_blocks']==12406
assert all(not x['lots']and not x['native_legs']and not x['receipts']for x in rows)
A='thor1g7cqgq389q738jrwnxhuah0u86t2pwnruvsdq70l7yt6egj6q9jq4kfeqf';F=fund['state']['arb_config']['markets'][0]
assert sum(c['contract']==F and 'arb'in c['msg']for x in rows for c in x['calls'])==2288
assert sum(len(x['schedule_adds'])for x in rows)==11415
cohorts=collections.Counter((sum(j['sender']==A for j in x['successful_jobs']),sum(j['sender']==F for j in x['successful_jobs']))for x in rows if x['schedule_adds'])
assert dict(cohorts)=={(0,1):2118,(4,0):30,(4,1):135}
assert sum(cohorts.values())==2283
for k,v in r['delta'].items():assert new[k]-old[k]==v,k
errors=json.loads(gzip.decompress((ROOT/'scheduler-diagnostics.json.gz').read_bytes()))
counts=collections.Counter((x['actor'],x['category'])for x in errors)
assert counts==collections.Counter({(x['actor'],x['category']):x['count']for x in r['diagnostic_counts']})
assert counts[('arb','pool_bound')]==1250 and counts[('arb','gas_exhaustion')]==850 and counts[('fin','gas_exhaustion')]==30
assert counts[('arb','noncanonical_envelope_asset')]==counts[('arb','unbounded_native_discovery_settlement')]==9
assert counts[('arb','consequential_cohort_mismatch')]==3*2118
assert fund['height']==r['observed_through_height']==28544072
assert not fund['actor_owned_queue_entries']
assert all(x['tx_id']not in fund['queue_tx_ids']for x in fund['state']['arb_hedges'])
assert all(fund['actor_bank'].get(x['denom'],0)>=int(x['amount'])for x in fund['state']['arb_maturity'])
assert fund['actor_bank']['btc-btc']==1000003
for raw in lzma.decompress((ROOT/'representative-blocks.jsonl.xz').read_bytes()).splitlines():
 block=json.loads(raw);assert int(block['block']['block']['header']['height'])==block['height']
 assert any(x['height']==block['height']and x['time']==block['block']['block']['header']['time']for x in rows)

def privacy(data,depth=0):
 assert not re.search(rb'/(?:Users|home)/[^/\s"\\]+',data),'local home path'
 assert depth<=24,'encoded nesting exceeds privacy check'
 if data[:2]==b'\x1f\x8b':privacy(gzip.decompress(data),depth+1);return
 if data[:6]==b'\xfd7zXZ\x00':privacy(lzma.decompress(data),depth+1);return
 try:value=json.loads(data)
 except (ValueError,UnicodeDecodeError):
  if data.startswith(b'{')and b'\n'in data:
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
print('Verified 12406 committed block observations, cohort/error counts, backing, integrity and encoded privacy.')
