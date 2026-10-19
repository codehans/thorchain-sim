#!/usr/bin/env python3
"""Run one JSON request against the private discarded-state simulation endpoint."""
import argparse
import base64
import json
from pathlib import Path
import urllib.parse
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', type=Path)
    parser.add_argument('--height', type=int, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--endblock', action='store_true')
    modes.add_argument('--sequence', action='store_true')
    parser.add_argument('--rpc', default='http://127.0.0.1:26657')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args()
    request = json.loads(args.request.read_text())
    endpoint = '/rujira.sim/v1/sequence' if args.sequence else ('/rujira.sim/v1/endblock' if args.endblock else '/rujira.sim/v1/query')
    params = urllib.parse.urlencode({'path': json.dumps(endpoint),
                                    'data': '0x' + json.dumps(request, separators=(',', ':')).encode().hex(),
                                    'height': str(args.height)})
    with urllib.request.urlopen(args.rpc.rstrip('/') + '/abci_query?' + params, timeout=args.timeout) as response:
        payload = json.load(response)
    if 'error' in payload:
        raise SystemExit(json.dumps(payload['error']))
    result = payload['result']['response']
    if result.get('code', 0):
        raise SystemExit(result.get('log', json.dumps(result)))
    encoded = json.dumps(json.loads(base64.b64decode(result['value'])), indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    else:
        print(encoded, end='')


if __name__ == '__main__':
    main()
