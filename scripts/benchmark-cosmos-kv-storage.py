#!/usr/bin/env python3
"""Compare exact native storage views and gas using a kv-profile arb build.

Queries run only in discarded simulator state at retained committed heights.
No funding, native policy, queues or pool state is changed.
"""
import argparse
import json,base64,urllib.request,urllib.parse,pathlib,importlib.util,gzip

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--wasm',type=pathlib.Path,required=True)
parser.add_argument('--heights',required=True,help='comma-separated retained committed heights')
parser.add_argument('--output',type=pathlib.Path,required=True)
parser.add_argument('--rpc',default='http://127.0.0.1:26657')
args=parser.parse_args()
ROOT=pathlib.Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('w',ROOT/'scripts/replay-live-arb-history.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
root=args.output;root.mkdir(parents=True,exist_ok=True);wasm=args.wasm.resolve()
rows=[]
for h in map(int,args.heights.split(',')):
 for name,params in [('queue',{'queue':True}),('mimir',{'mimirs':['EnableAdvSwapQueue','HaltTrading','NoSuchFlag','AdvSwapQueueRapidSwapMax']}),('backing',{'backing':['btc-btc','eth-eth','eth-usdc-0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48']}),('bank',{'addresses':[w.ARB,w.FIN,w.SWAP,w.CALLER]}),('aggregate',{'aggregate':True})]:
  prior=None
  for raw in [False,True]:
   p={'raw':raw,'queue':False,'mimirs':[],'backing':[],'addresses':[],'aggregate':False};p.update(params)
   req={'contract':w.ARB,'overrides':[w.ARB+':'+str(wasm)],'gas_limit':1_000_000_000,'msg':{'sim_native_load':p}}
   a={'path':json.dumps('/rujira.sim/v1/query'),'data':'0x'+json.dumps(req).encode().hex(),'height':h}
   v=json.load(urllib.request.urlopen(args.rpc.rstrip('/')+'/abci_query?'+urllib.parse.urlencode(a),timeout=180))['result']['response'];assert not v.get('code'),v;assert int(v['height'])==h
   r=json.loads(base64.b64decode(v['value']));assert not r.get('error'),r.get('error')
   data=r['data'];assert prior is None or data==prior, (h,name,prior,data);prior=data
   out={'height':h,'probe':name,'raw':raw,'request':req,'result':r};text=json.dumps(out,separators=(',',':')).replace(str(wasm),'@FINAL_WASM@');rows.append(json.loads(text))
   print(h,name,raw,[c['gas_used'] for c in r['wasm_calls'] if c['depth']==0],flush=True)
(root/'storage-parity.json.gz').write_bytes(gzip.compress(json.dumps(rows,separators=(',',':')).encode(),mtime=0))
