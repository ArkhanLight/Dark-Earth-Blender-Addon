"""Read the PC 1.1 art, mesh and animation formats without third-party codecs."""
from pathlib import Path
import struct
import zlib
import re
import json
import numpy as np

def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag+data))

def png(pixels, palette=None):
    """Write top-down 8 bit indexed, RGB or RGBA rows."""
    h,w=pixels.shape[:2]
    kind=3 if palette is not None else (6 if pixels.shape[2]==4 else 2)
    rows=np.zeros((h,1+pixels.size//h),dtype=np.uint8)
    rows[:,1:]=pixels.reshape(h,-1)
    hdr=struct.pack('>IIBBBBB',w,h,8,kind,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',hdr)
            +(chunk(b'PLTE',palette) if palette is not None else b'')
            +chunk(b'IDAT',zlib.compress(rows.tobytes(),2))+chunk(b'IEND',b''))

def lzw(data, size):
    # CIF stores a continuous GIF stream with a 256-entry palette.
    table=[bytes([i]) for i in range(256)]+[b'',b'']
    start=table.copy()
    result=bytearray()
    last=b''
    bit=0
    data=data+b'\0\0\0'
    width,mask=9,511
    while len(result)<size:
        p=bit>>3
        code=((data[p]|data[p+1]<<8|data[p+2]<<16)>>(bit&7))&mask
        bit+=width
        if code==256:
            table=start.copy()
            last=b''
            width,mask=9,511
            continue
        if code==257:
            break
        if code==len(table) and last:
            entry=last+last[:1]
        else:
            entry=table[code]
        result.extend(entry)
        if last and len(table)<4096:
            table.append(last+entry[:1])
            if len(table)>mask and width<12:
                mask=2*mask+1
                width+=1
        last=entry
    if len(result)!=size:
        raise ValueError('Incomplete indexed image')
    return np.frombuffer(result,dtype=np.uint8)

def image(data):
    if data.startswith(b'\1\0\0\0'):
        w,h=struct.unpack_from('<II',data,8)
        palette,packed=data[16:784],data[784:]
    elif data.startswith(b'GIF8'):
        w,h=struct.unpack_from('<HH',data,6)
        if data[781]!=44 or data[791]!=8:
            raise ValueError('Unexpected GIF layout')
        palette=data[13:781]
        packed=bytearray()
        p=792
        while data[p]:
            n=data[p]
            packed.extend(data[p+1:p+1+n])
            p+=1+n
    else:
        return tga(data)
    if not (0<w<=4096 and 0<h<=4096):
        raise ValueError('Invalid CIF dimensions')
    return lzw(packed,w*h).reshape(h,w),palette

def tga(data):
    # OVER.CIF uses RLE true color. FLAM.TGA uses a BGR palette.
    w,h=struct.unpack_from('<HH',data,12)
    if not (0<w<=4096 and 0<h<=4096):
        raise ValueError('Invalid TGA dimensions')
    if data[2]==1 and data[16]==8:
        palette=np.frombuffer(data[18:786],np.uint8).reshape(-1,3)[:,::-1].tobytes()
        return np.frombuffer(data,np.uint8,w*h,786).reshape(h,w)[::-1],palette
    if data[2]!=10 or data[16]!=16:
        raise ValueError('Unexpected TGA type')
    p=18
    raw=bytearray()
    while len(raw)<2*w*h:
        head=data[p]
        n=1+(head&127)
        p+=1
        if head&128:
            raw.extend(data[p:p+2]*n)
            p+=2
        else:
            raw.extend(data[p:p+2*n])
            p+=2*n
    values=np.frombuffer(raw,'<u2').reshape(h,w)[::-1]
    rgb=np.stack([((values>>s)&31)*255//31 for s in (10,5,0)],axis=-1)
    return rgb.astype(np.uint8),None

def integer(data,offset):
    return struct.unpack_from('<i',data,offset)[0]

def layout(data):
    base=data.index(b'3DITOR v1.3 MATR')
    textures=integer(data,base+364)
    mats=base+384+276*textures
    pixels=mats+72*integer(data,base+360)
    return mats,pixels,data.find(b'3DITOR v2.0 OBJC'),data[base+384:base+660].split(b'\0')[0].lower().endswith(b'objets.gif')

def sheet(data):
    _,pixels,node,_=layout(data)
    return image(data[pixels:node-8 if node>=0 else None])

def vector(data,p):
    x,y,z=struct.unpack_from('<iii',data,p)
    return np.array([z,-y,x],dtype=float)/65536

def model_nodes(data,tree):
    if tree<0:
        raise ValueError('No OME mesh')
    count=integer(data,tree+16)
    if not 0<count<=(len(data)-tree-48)//180:
        raise ValueError('Invalid OME node count')
    nodes=[None]*count
    todo=[(0,np.zeros(3))]
    while todo:
        i,parent=todo.pop()
        if i<0:
            continue
        if i>=count or nodes[i] is not None:
            raise ValueError('Invalid OME hierarchy')
        p=tree+48+180*i
        origin=parent+vector(data,p+60)
        name=data[p+4:p+32].split(b'\0',1)[0].lower()
        nodes[i]=origin,integer(data,p+32),name
        todo.extend([(integer(data,p+132),parent),(integer(data,p+124),origin)])
    if None in nodes:
        raise ValueError('Incomplete OME hierarchy')
    return nodes

def item_grip(data,recipe):
    """Keep the original hand pivot in the same local space as the imported mesh."""
    nodes=model_nodes(data,data.find(b'3DITOR v2.0 OBJC'))
    positions={name:origin for origin,_,name in nodes}
    origin=positions.get(b'armem',positions.get(b'arme',nodes[0][0]))
    return (origin+recipe['offset']).tolist()

def geometry(data,key,recipe,sizes):
    """Rebuild the mesh from OME parts. Apply rig-specific seams and winding."""
    materials,_,tree,shared=layout(data)
    parts=[m.start() for m in re.finditer(b'3DITOR v2.0 ATOM',data)]
    nodes=model_nodes(data,tree)
    vertices,faces=[],[]
    for origin,part,_ in nodes:
        if part<0:
            continue
        block=parts[part]
        nv=integer(data,block+76)
        start=len(vertices)
        for i in range(nv):
            vertices.append(origin+vector(data,block+112+32*i)+recipe['offset'])
        for i in range(integer(data,block+84)):
            p=block+112+32*nv+100*i
            n=integer(data,p+4)
            if n not in (3,4):
                raise ValueError('Invalid OME face')
            ids=[start+a for a in struct.unpack_from('<%di'%n,data,p+8)]
            if len(set(ids))!=n:
                continue
            slot=integer(data,p+36)
            if slot<0:
                material=integer(data,p+92)&0xffffff
                uv=[(0.,0.)]*n
            else:
                q=materials+72*slot
                u,v=struct.unpack_from('<ii',data,q+48)
                material='OBJETS' if shared and integer(data,q+68)==0 else key
                w,h=sizes[material]
                uv=[]
                for corner in range(n):
                    a,b=struct.unpack_from('<ii',data,p+60+8*corner)
                    uv.append(((u+.5+a/65536)/w,1-(v+.5+b/65536)/h))
            faces.append((ids,material,uv))
    used=sorted({i for face,_,_ in faces for i in face})
    mapping=dict(zip(used,recipe['merge'] or range(len(used)),strict=True))
    points=[None]*(max(mapping.values())+1)
    for i,j in mapping.items():
        points[j]=vertices[i]
    # Duplicate faces may include both a flat color and a textured face.
    unique={}
    for i,(face,material,uv) in enumerate(faces):
        signature=tuple(sorted({mapping[a] for a in face}))
        if signature not in unique or isinstance(material,str) and isinstance(faces[unique[signature]][1],int):
            unique[signature]=i
    polys=[]
    for i in recipe['order'] or unique.values():
        face,material,uv=faces[i]
        winding=recipe['reverse'].get(str(i),range(len(face)))
        polys.append(([mapping[face[j]] for j in winding],material,[uv[j] for j in winding]))
    return points,polys

def motions(files,folder):
    rows=[]
    timing=bytearray()
    with (folder/'motion.bin').open('wb') as stream:
        for actor,path in sorted(files.items()):
            data=path.read_bytes()
            for _,p in struct.iter_unpack('<II',data[:5120]):
                if not 5120<=p<len(data):
                    continue
                count=data[p+10]
                if not count:
                    continue
                name=data[p:p+9].split(b'\0')[0].decode('ascii')
                if count>20 or p+272+count*206>len(data):
                    raise ValueError('Invalid motion '+name)
                times=data[p+172:p+172+2*count]
                timing.extend(data[p+212:p+250])
                poses=data[p+272:p+272+206*count]
                chunk=zlib.compress(times+poses,4)
                rows.append([actor,name,count,int.from_bytes(times[-2:],'little'),stream.tell(),len(chunk)])
                stream.write(chunk)
    (folder/'timing.bin').write_bytes(zlib.compress(timing))
    (folder/'clips.json').write_text(json.dumps(rows),'utf8')
    return len(rows)
