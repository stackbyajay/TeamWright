"""Trace the approved public example in the inspected assembly only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aura import row87, feedback85, providers, label84
from aura.engineering import digest, require


def collect(source):
    env={}
    pinned=feedback85.baseline()
    for name in ('ink_bits.py','pack_byte.py'):
        exec(pinned[name],env)
    threshold,packer=env['ink_bits'],env['pack_byte']
    inks,calls,returns=[],[],[]
    def ink(row,cutoff):
        inks.append([row[:],cutoff])
        return threshold(row,cutoff)
    def pack(bits):
        require(type(bits) is list,'packer needs a list')
        calls.append(bits[:])
        result=packer(bits)
        returns.append(result)
        return result
    env.update(ink_bits=ink,pack_byte=pack)
    exec(row87.assemble(source),env)
    rows=[r[:] for r in row87.PUBLIC]
    out=env['encode_rows'](rows,row87.CUTOFF)
    return dict(ink_calls=inks,calls=calls,returns=returns,output=out,
                unchanged=digest(rows)==digest(row87.PUBLIC))

if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site
    obj=providers._decode(sys.stdin.buffer.read())
    print(label84.compact(collect(obj[row87.ROW])))
