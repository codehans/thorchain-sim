#!/usr/bin/env python3
"""Check saved artifact hashes, gas figures, outcome parity, and path hygiene."""
import base64
import gzip
import hashlib
import json
import lzma
from pathlib import Path

root = Path(__file__).resolve().parent
report = json.loads((root / 'results.json').read_text())


def inspect(data, depth=0):
    assert b'/'.join([b'', b'Users', b'']) not in data, 'local user path in shared evidence'
    if depth > 5:
        return
    if data.startswith(b'\x1f\x8b'):
        inspect(gzip.decompress(data), depth + 1)
    elif data.startswith(b'\xfd7zXZ\x00'):
        inspect(lzma.decompress(data), depth + 1)
    else:
        try:
            value = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            return

        def visit(value):
            if isinstance(value, dict):
                for item in value.values():
                    visit(item)
            elif isinstance(value, list):
                for item in value:
                    visit(item)
            elif isinstance(value, str) and len(value) >= 24:
                try:
                    decoded = base64.b64decode(value, validate=True)
                except ValueError:
                    return
                inspect(decoded, depth + 1)
        visit(value)


for line in (root / 'SHA256SUMS').read_text().splitlines():
    expected, name = line.split('  ', 1)
    data = (root / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected, name
    inspect(data)

for name, record in report['contract']['artifacts'].items():
    data = gzip.decompress((root / (name + '.gz')).read_bytes())
    assert hashlib.sha256(data).hexdigest() == record['sha256']
    assert len(data) == record['bytes']

probes = json.loads(lzma.decompress((root / 'retained-profile.direct-kv-storage.json.xz').read_bytes()))
assert probes['parent_unchanged'] and probes['synthetic_fixture']
for row in probes['probes']:
    column = 'direct' if row['raw'] else 'native'
    assert row['result']['wasm_calls'][0]['gas_used'] == report['measurement']['probes'][row['probe']][column]

for case in report['measurement']['scenarios']:
    def load(kind):
        return json.loads(lzma.decompress((root / ('matched-' + kind + '.' + case['case'] + '.json.xz')).read_bytes()))
    control, direct = load('control'), load('retained')
    assert len(control) == len(direct) == 2
    for a, b in zip(control, direct):
        assert a['events'] == b['events']
        assert a['balances'] == b['balances']
    for label, blocks in [('control', control), ('direct', direct)]:
        jobs = [j for b in blocks for j in b.get('scheduled', [])]
        assert all(not j.get('error') for j in jobs)
        assert [j['gas_used'] for j in jobs] == case[label + '_jobs']
    assert case['direct_peak'] < 2_000_000
print('Evidence hashes, query gas, matched settlement outcomes, and path hygiene pass.')
