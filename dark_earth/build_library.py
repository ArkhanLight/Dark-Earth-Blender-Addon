"""Run in a separate factory-startup Blender, never in the user's open file."""
import json
import math
from pathlib import Path
import sys
import traceback
import bpy
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import formats
import thumbnails
import guardians
import item_frames

def metadata(name):
    return json.loads((HERE/(name+'.json')).read_text('utf8'))

CATALOG=metadata('catalog')
BIND=metadata('bindings')
GROUPS=metadata('groups')
BOOT=metadata('boot')
B=bpy.data

def locate(root):
    # Some installs have both discs merged, others have Disk 2/datas.
    if not root.is_dir():
        raise ValueError('Choose the main Dark Earth game folder.')
    def children(p):
        return {f.name.casefold():f for f in p.iterdir()} if p.is_dir() else {}
    first=children(root)
    if not {'persos','objets','anm','datas'}<=first.keys():
        raise ValueError('Choose the folder containing persos, objets, anm and datas.')
    dirs={root:first}
    roots=[root]+[p for n,p in first.items() if n.replace(' ','') in ('disk2','disc2','cd2') and p.is_dir()]
    def find(path):
        for folder in roots:
            p=folder
            for name in path.split('/'):
                if p not in dirs:
                    dirs[p]=children(p)
                p=dirs[p].get(name.casefold())
                if p is None:
                    break
            if p is not None and p.is_file():
                return p
        return None
    paths={info['path'] if isinstance(info,dict) else info[0] for info in BIND.values()}
    paths.update('anm/P%02d.CAN'%i for i in range(97) if i!=70)
    found={name:find(name) for name in sorted(paths)}
    missing=[name for name,path in found.items() if path is None]
    if missing:
        raise ValueError(f'{len(missing)} files missing, including {missing[0]}. Check the English PC 1.1 install and Disk 2.')
    return found

def color(rgb):
    def linear(channel):
        v=channel/255
        return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
    return tuple(linear((rgb>>i)&255) for i in (16,8,0))+(1.,)

def material(key,raw=None,unlit=False):
    textured=isinstance(key,str)
    name=(('Print · ' if unlit else 'Skin · ')+key) if textured else 'Pigment %06X'%key
    if name in B.materials:
        return B.materials[name]
    mat=B.materials.new(name)
    mat.use_nodes=True
    mat.roughness=1.
    mat.diffuse_color=color(0xffffff if textured else key)
    tree=mat.node_tree
    p=tree.nodes.get('Principled BSDF')
    p.inputs['Roughness'].default_value=1.
    p.inputs['Base Color'].default_value=mat.diffuse_color
    p.inputs['Emission Color'].default_value=mat.diffuse_color
    p.inputs['Emission Strength'].default_value=.18
    p.inputs['Specular IOR Level'].default_value=.065 if textured else .22
    if textured:
        pixels,palette=raw
        h,w=pixels.shape[:2]
        im=B.images.new(key+'.png',width=w,height=h,alpha=False)
        im.source='FILE'
        im.filepath_raw='//Textures/'+key+'.png'
        encoded=formats.png(pixels,palette)
        im.pack(data=encoded,data_len=len(encoded))
        node=tree.nodes.new('ShaderNodeTexImage')
        node.location=(-490,240)
        node.image=im
        node.interpolation='Closest'
        node.extension='EXTEND'
        if unlit:
            tree.nodes.remove(p)
            emit=tree.nodes.new('ShaderNodeEmission')
            tree.links.new(node.outputs[0],emit.inputs[0])
            tree.links.new(emit.outputs[0],tree.nodes.get('Material Output').inputs[0])
        else:
            tree.links.new(node.outputs[0],p.inputs['Base Color'])
            tree.links.new(node.outputs[0],p.inputs['Emission Color'])
        tree.nodes.active=node
    return mat

def mesh(name,verts,polys,sheets,flat=False):
    geometry=B.meshes.new(name)
    geometry.from_pydata([tuple(p) for p in verts],[],[ids for ids,k,uv in polys])
    slots={}
    ids=[]
    for _,key,_ in polys:
        if key not in slots:
            slots[key]=len(slots)
            geometry.materials.append(material(key,sheets.get(key),flat))
        ids.append(slots[key])
    geometry.polygons.foreach_set('material_index',ids)
    layer=geometry.uv_layers.new(name='Atlas')
    layer.data.foreach_set('uv',[x for _,_,uv in polys for pair in uv for x in pair])
    geometry.update()
    return B.objects.new(name,geometry)

def item_preview(key,points,faces,colors):
    return thumbnails.model(points,faces,colors,item_frames.drop_rotation(key),
                            False,item_frames.FITS[key].get('view'))


def refresh_items(folder):
    """Upgrade thumbnails from the packed item library, even without the game."""
    import tempfile
    target=folder/'previews'
    names={name:key for cat,key,name,title in CATALOG if cat=='I'}
    with B.libraries.load(str(folder/'library'/'I.blend'),link=False) as (_,dst):
        dst.objects=list(names)
    colors={}
    with tempfile.TemporaryDirectory(dir=target) as stage:
        stage=Path(stage)
        for obj in dst.objects:
            key=obj['DE asset']
            mesh=obj.data
            slots=[]
            for mat in mesh.materials:
                image=next((n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE'),None)
                if image is None:
                    slots.append(int(mat.name.split()[1][:6],16))
                    continue
                slots.append(image.name)
                if image.name in colors:
                    continue
                w,h=image.size
                pixels=np.empty(len(image.pixels),np.float32)
                image.pixels.foreach_get(pixels)
                # Packed indexed PNGs are byte images. Blender exposes their
                # original sRGB byte values normalized to the range 0..1.
                rgb=pixels.reshape(h,w,4)[::-1,:,:3]
                colors[image.name]=np.rint(rgb*255).astype(np.uint8)
            uv=mesh.uv_layers['Atlas'].data
            faces=[(list(f.vertices),slots[f.material_index],
                    np.array([uv[i].uv for i in f.loop_indices])) for f in mesh.polygons]
            preview=item_preview(key,[v.co for v in mesh.vertices],faces,colors)
            (stage/(key+'.png')).write_bytes(preview)
        for key in names.values():
            file=stage/(key+'.png')
            file.replace(target/file.name)
        (target/item_frames.PREVIEW_MARKER).touch()


def build_model(name,key,recipe,rig,points,faces,sheets):
    if key=='P45':
        for i,_,_,slot,fixed in BOOT:
            faces[i]=(faces[i][0],key if slot==0 else 0x5C381C,fixed)
    ob=mesh(key+'  ·  Skin' if rig else name,points,faces,sheets)
    ob['Asset ID']=key
    ob['Source']=recipe['path']
    ob['Catalog name']=name.split('·',1)[-1].strip()
    ob['Original units per metre']=65536
    if key=='P45':
        ob['DE mirrored boot']=True
    if not rig:
        ob.rotation_euler=recipe['rot']
        return ob
    ob.parent=rig
    for bone,weights in recipe['groups'].items():
        group=ob.vertex_groups.new(name=bone)
        for weight,spans in weights:
            group.add([i for a,b in spans for i in range(a,b)],weight,'REPLACE')
    mod=ob.modifiers.new('Original joints','ARMATURE')
    mod.object=rig
    mod.use_bone_envelopes=False
    rig['DE skin']=ob
    return rig

def plane(name,recipe,raw):
    path,key,width,height=recipe
    u,v=width/2,height/2
    ob=mesh(name,[(-u,-v,0),(u,-v,0),(u,v,0),(-u,v,0)],
            [([0,1,2,3],key,[(0,0),(1,0),(1,1),(0,1)])],{key:raw},True)
    ob.rotation_euler.x=math.pi/2
    ob['Pixel width']=raw[0].shape[1]
    ob['Pixel height']=raw[0].shape[0]
    ob['Sheet']=key
    ob['Asset path']=path
    return ob

def notify(path,message,progress):
    data=json.dumps([message,progress])
    temp=path.with_suffix('.tmp')
    temp.write_text(data,'utf8')
    temp.replace(path)
    print(message,progress,flush=True)

def build(root,folder):
    if not bpy.app.background:
        raise RuntimeError('Run the library builder in background mode.')
    status=folder/'progress.json'
    notify(status,'Checking game files',0)
    files=locate(root)
    lib=folder/'library'
    thumbs=folder/'previews'
    lib.mkdir(exist_ok=True)
    thumbs.mkdir(exist_ok=True)
    count=formats.motions({Path(k).stem:p for k,p in files.items() if k.endswith('.CAN')},folder)
    if count!=5855:
        raise ValueError(f'Found {count} clips. Use the English PC 1.1 animation files.')
    sheets={}
    sizes={}
    colors={}
    done=0
    for section,label in [('T','Model sheets'),('C','Characters'),('I','Items'),('B','Backgrounds'),('A','Textures')]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if section=='C':
            with B.libraries.load(str(HERE/'controls.blend'),link=False) as (src,dst):
                dst.objects=src.objects
            rigs={o['DE asset']:o for o in dst.objects if o.type=='ARMATURE'}
        objects=set()
        rows=[row for row in CATALOG if ('A' if row[0]=='T' and row[1].startswith('art_') else row[0])==section]
        if section=='C':
            # Build the reference before the other Guardians, regardless of sorting.
            rows.sort(key=lambda row: row[1]!='P50')
        for j,(cat,key,name,title) in enumerate(rows):
            if j%20==0:
                notify(status,f'{label}   {j} / {len(rows)}',.03+.94*done/len(CATALOG))
            recipe=BIND[key]
            if section in 'TBA':
                path,sheet,*_=recipe
                data=files[path].read_bytes()
                raw=(formats.sheet if path.lower().endswith('.ome') else formats.image)(data)
                ob=plane(name,recipe,raw)
                preview=thumbnails.small(*raw)
                if section=='T':
                    sheets[sheet]=raw
                    pixels,pal=raw
                    sizes[sheet]=pixels.shape[1],pixels.shape[0]
                    colors[sheet]=np.frombuffer(pal,np.uint8).reshape(-1,3)[pixels]
            else:
                data=files[recipe['path']].read_bytes()
                points,faces=formats.geometry(data,key,recipe,sizes)
                rig=rigs[key] if section=='C' else None
                ob=build_model(name,key,recipe,rig,points,faces,sheets)
                if section=='I':
                    ob['DE game pivot']=formats.item_grip(data,recipe)
                if key=='P50':
                    boot_faces=faces
                if key in guardians.GUARDS:
                    skin=ob['DE skin']
                    guardians.prepare(skin.data,rigs['P50']['DE skin'].data)
                    guardians.set_shins(skin,True)
                    for i in guardians.SHINS:
                        faces[i]=boot_faces[i]
                if section=='I':
                    preview=item_preview(key,points,faces,colors)
                else:
                    preview=thumbnails.model(points,faces,colors,ob.rotation_euler.to_matrix(),True)
            if ob.name!=name:
                raise ValueError('Unexpected object name for '+key)
            ob['DE asset']=key
            ob['DE group']=cat
            ob['DE category']=GROUPS[key]
            objects.add(ob)
            (thumbs/(key+'.png')).write_bytes(preview)
            done+=1
        B.libraries.write(str(lib/(section+'.blend')),objects,compress=True)
    if done!=len(CATALOG):
        raise ValueError('The asset index is incomplete.')
    (thumbs/item_frames.PREVIEW_MARKER).touch()
    notify(status,'Library ready',1.)

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:]
    if args[0]=='--item-previews':
        refresh_items(Path(args[1]))
    else:
        root,folder=map(Path,args)
        try:
            build(root,folder)
        except Exception as exc:
            traceback.print_exc()
            notify(folder/'progress.json',str(exc) or 'Library setup failed',-1)
            raise
