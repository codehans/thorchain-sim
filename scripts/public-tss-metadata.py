#!/usr/bin/env python3
"""Reproduce or verify node-only public helpers without private signing imports."""
from pathlib import Path
import argparse
check=argparse.ArgumentParser();check.add_argument('--check',action='store_true');check.add_argument('--profile',choices=['develop','mainnet'],default='develop');args=check.parse_args()
root=Path(__file__).resolve().parent.parent
root=root/('mainnet/thornode' if args.profile=='mainnet' else 'thornode')

def function(source,name):
    start=source.index(f'func {name}(')
    brace=source.index('{',start)
    depth=1
    end=brace+1
    while depth:
        depth += (source[end]=='{')-(source[end]=='}')
        end+=1
    return source[start:end]

rounds=(root/'bifrost/p2p/messages/TssPhaseMessages.go').read_text().replace('package messages','package tssmeta',1)
rounds='// Public TSS metadata copied unchanged from the pinned upstream source.\n'+rounds
peer=function((root/'bifrost/p2p/conversion/key_provider.go').read_text(),'GetPeerIDFromPubKey')
threshold=function((root/'bifrost/p2p/conversion/conversion.go').read_text(),'GetThreshold')
helpers='''package tssmeta

import (
	"errors"
	"fmt"
	"math"

	sdk "github.com/cosmos/cosmos-sdk/types/bech32/legacybech32"
	"github.com/libp2p/go-libp2p-core/crypto"
	"github.com/libp2p/go-libp2p-core/peer"
)

'''+peer+'\n\n'+threshold+'\n'
for filename,text in [('rounds.go',rounds),('helpers.go',helpers)]:
    path=root/'common/tssmeta'/filename
    if args.check:
        if path.read_text()!=text:raise SystemExit(f'{path}: public metadata differs from upstream; run this script then gofmt')
    else:
        path.write_text(text)
print('Public TSS metadata matches pinned source.' if args.check else 'Public TSS metadata regenerated.')
