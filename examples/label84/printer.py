"""Read a bounded grayscale P5 file, print a raw P4 label on standard output."""
from pathlib import Path
import re
import sys
import ink_bits
import pack_byte
import encode_rows

MAX=1<<20

def convert(raw):
    m=re.match(rb'P5\n([1-9][0-9]{0,3}) ([1-9][0-9]{0,3})\n255\n',raw)
    if not m: raise ValueError('expected canonical P5 header')
    width,height=map(int,m.groups())
    pixels=raw[m.end():]
    if max(width,height)>4096 or width*height>MAX or len(pixels)!=width*height:
        raise ValueError('dimension or pixel count')
    rows=[list(pixels[i:i+width]) for i in range(0,len(pixels),width)]
    encode_rows.ink_bits=ink_bits.ink_bits
    encode_rows.pack_byte=pack_byte.pack_byte
    data=encode_rows.encode_rows(rows,128)
    step=(width+7)//8
    if type(data) is not list or len(data)!=step*height or any(type(x) is not int or not 0<=x<=255 for x in data):
        raise ValueError('invalid encoded raster')
    if any(v & ((1<<(-width%8))-1) for v in data[step-1::step]):
        raise ValueError('nonzero padding')
    return f'P4\n{width} {height}\n'.encode()+bytes(data)

if __name__=='__main__':
    try:
        if len(sys.argv)!=2 or not Path(sys.argv[1]).is_file():
            raise ValueError('expected one regular P5 file')
        with Path(sys.argv[1]).open('rb') as src: raw=src.read(MAX+64)
        result=convert(raw)
    except (OSError,ValueError) as e:
        print('Label error',str(e),file=sys.stderr)
        sys.exit(2)
    sys.stdout.buffer.write(result)
