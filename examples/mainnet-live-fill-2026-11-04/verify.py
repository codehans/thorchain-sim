#!/usr/bin/env python3
"""Verify the committed live-fill evidence, scan totals and encoded privacy."""
import base64,collections,gzip,hashlib,json,lzma,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parent
for line in (ROOT/'SHA256SUMS').read_text().splitlines():
 digest,name=line.split('  ',1)
 assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
read=lambda name:json.loads((ROOT/name).read_text())
r=read('results.json');fill=read('live-fill.json');fund=read('settlement-state.json');old=read('previous-summary.json');new=read('summary.json')
rows=[json.loads(line)for line in lzma.decompress((ROOT/'new-observations.jsonl.xz').read_bytes()).splitlines()]
assert len(rows)==r['observed_through_height']-r['previous_scan_height']==1700
assert [x['height']for x in rows]==list(range(r['previous_scan_height']+1,r['observed_through_height']+1))
assert sum(c['contract']==fill['calls'][0]['contract'] and 'arb'in c['msg']for x in rows for c in x['calls'])==r['delta']['public_fin_arb_calls']==395
assert sum(len(x['lots'])for x in rows)==1
assert sum(len(x['receipts'])for x in rows)==1
assert sum(len(x['native_legs'])for x in rows)==2
assert sum(len(x['schedule_adds'])for x in rows)==1960
assert sum(len(x['successful_jobs'])for x in rows)==396
for k,v in r['delta'].items():assert new[k]-old.get(k,0)==v,k
assert len(fill['successful_jobs'])==5 and len(fill['lots'])==1
lot=fill['lots'][0];receipt=fill['receipts'][0]['native_tx_id'];actor=fill['receipts'][0]['_contract_address']
assert lot['provider']==actor and lot['ask']=='4903btc-btc'
assert len(fill['native_legs'])==2 and all(x['id']==receipt and x['from']==actor for x in fill['native_legs'])
assert fill['native_legs'][1]['emit_asset']=='4906 BTC-BTC'
block=json.loads(gzip.decompress((ROOT/'block-28531109.json.gz').read_bytes()))
assert block['block']['block']['header']['time']==fill['time']
hashes=[hashlib.sha256(base64.b64decode(raw)).hexdigest().upper()for raw in block['block']['block']['data']['txs']]
assert fill['calls'][0]['tx_hash']in hashes
native_events=block['results']['finalize_block_events']
def attrs(e):return {a['key']:a['value']for a in e.get('attributes',[])}
assert sum(e['type']=='swap'and attrs(e).get('id')==receipt for e in native_events)==2
assert any(e['type']=='wasm-rujira-fin/arb_lot'and attrs(e)==lot for e in native_events)
assert fund['actor_bank_at_fill']['28531108']['btc-btc']==1000000
assert fund['actor_bank_at_fill']['28531109']['btc-btc']==1000003
assert fund['actor_bank']['btc-btc']==1000003
assert fund['actor_owned_queue_entries']==[]
assert receipt not in fund['queue_tx_ids']
assert all(fund['actor_bank'].get(x['denom'],0)>=int(x['amount'])for x in fund['state']['arb_maturity'])
assert len(fund['state']['arb_hedges'])==1 and fund['state']['arb_hedges'][0]['tx_id']==receipt
counts=collections.Counter(x['reason']for x in read('scheduler-diagnostics.json'))
assert dict(counts)==r['scheduler_diagnostic_counts']
assert counts['{Wasm engine function execution}']+counts['{wasm contract}']==65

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
print('Verified live receipt, both native legs, retained balances, 1700-block scan, diagnostic counts, checksums and encoded privacy.')
