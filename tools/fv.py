"""Read and make firmware files, volumes and LZMA data."""
import lzma, struct, uuid, zlib
LZMA_GUID=uuid.UUID('ee4e5898-3914-4259-9d6e-dc7bd79403cf')
sec=lambda t,x:(len(x)+4).to_bytes(3,'little')+bytes([t])+x

def ffs(guid,ftype,body):
    n=24+len(body); assert n<0xffffff
    hd=bytearray(guid.bytes_le+b'\0\xaa'+bytes([ftype,0])+n.to_bytes(3,'little')+b'\xf8'); hd[16]=(-sum(hd[:16])-sum(hd[18:23]))&255
    return bytes(hd)+body

def volume(mods,vol_name=None):
    # vol_name: GUID of the volume, for device paths that stay the same
    ext=vol_name.bytes_le+struct.pack('<I',20)+b'\xff'*4 if vol_name else b''
    body=ext+b''.join(r+b'\xff'*(-len(r)%8) for r in mods)
    L=(72+len(body)+0xfff)&~0xfff
    h=bytearray(bytes(16)+bytes.fromhex('78e58c8c3d8a1c4f9935896185c32dd3')+struct.pack('<Q',L)+b'_FVH'+struct.pack('<IHHHBBIIII',0x4feff,72,0,72 if vol_name else 0,0,2,L//4096,4096,0,0))
    struct.pack_into('<H',h,50,-sum(struct.unpack('<36H',h))&0xffff)
    return bytes(h)+body+b'\xff'*(L-72-len(body))

def unlzma(z):
    # Python always writes an end mark, which its .lzma reader refuses next to a size. edk2 takes both.
    p=z[0]; d,n=struct.unpack_from('<IQ',z,1); f={'id':lzma.FILTER_LZMA1,'dict_size':d,'lc':p%9,'lp':p//9%5,'pb':p//45}
    r=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[f]).decompress(z[13:],n); assert len(r)==n; return r

def lzma_best(v):
    best=None
    for lc,lp,pb in ((3,0,2),(3,0,0),(2,2,2),(0,2,2),(1,2,2)):
        f={'id':lzma.FILTER_LZMA1,'preset':9|lzma.PRESET_EXTREME,'lc':lc,'lp':lp,'pb':pb,'dict_size':1<<21,'nice_len':273}
        z=bytes([(pb*5+lp)*9+lc])+struct.pack('<IQ',1<<21,len(v))+lzma.compress(v,format=lzma.FORMAT_RAW,filters=[f])
        assert unlzma(z)==v
        if best is None or len(z)<len(best): best=z
    return best

def files(d):
    """All files in the first firmware volume of d and in the volumes inside it."""
    r=[]
    def sec(b,f):
        p=0
        while p+4<=len(b):
            sz=int.from_bytes(b[p:p+3],'little'); t=b[p+3]; h=4
            if sz==0xffffff: sz=struct.unpack_from('<I',b,p+4)[0]; h=8
            if sz<h or p+sz>len(b): break
            if t==2:
                g=uuid.UUID(bytes_le=b[p+h:p+h+16]); o=struct.unpack_from('<H',b,p+h+16)[0]; x=b[p+o:p+sz]
                x=zlib.decompressobj(31).decompress(x) if str(g).startswith('1d30') else unlzma(x)
                sec(x,f)
            elif t==0x17: walk(b[p+h:p+sz])
            else: f['s'].append((t,b[p+h:p+sz]))
            p=(p+sz+3)&~3
    def walk(b):
        i=b.find(b'_FVH'); b=b[i-0x28:]; L=struct.unpack_from('<Q',b,0x20)[0]; e=struct.unpack_from('<H',b,0x34)[0]; p=struct.unpack_from('<H',b,0x30)[0]
        if e: p=(e+struct.unpack_from('<I',b,e+16)[0]+7)&~7
        while p+24<=min(L,len(b)):
            sz=int.from_bytes(b[p+20:p+23],'little')
            if sz<24 or sz==0xffffff: break
            f={'g':uuid.UUID(bytes_le=b[p:p+16]),'t':b[p+18],'s':[],'raw':b[p:p+sz],'a':b[p+19],'state':b[p+23]}
            if b[p+18] not in(1,0xf0): sec(b[p+24:p+sz],f)
            r.append(f); p=(p+sz+7)&~7
    walk(d); return r
def name(f): return next((x.decode('utf-16le').rstrip('\0') for t,x in f['s'] if t==0x15),str(f['g']))
