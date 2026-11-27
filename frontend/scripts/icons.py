import math,struct,zlib
from pathlib import Path
def png(n):
    rows=[]
    for y in range(n):
        row=bytearray()
        for x in range(n):
            a,b=abs(x-n/2)/(n*.34),abs(y-n/2)/(n*.34)
            star=a**.55+b**.55<1
            row.extend((255,255,255) if star else (int(105+55*x/n),int(55+45*y/n),int(205+35*y/n)))
        rows.append(b'\0'+row)
    def chunk(t,d):return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',n,n,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b'')
for n in (192,512):Path(f'public/icon-{n}.png').write_bytes(png(n))
