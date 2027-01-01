"""Dark Earth CAN channels converted to editable Blender actions.
Header time stamps are milliseconds. Angles are signed 16-bit turns.
Pivot names, angle order and easing follow the local game's CAN player.
"""
import bpy, json, struct, zlib, math
from pathlib import Path
from mathutils import Euler, Matrix, Vector
HERE=None
CLIPS=[]
# Channel order is independent of the order of nodes in each OME.
# Read the pivot IDs carried by the rig. The two shoulders occur in the
# opposite order to the elbows and wrists in both game slot tables.
SLOTS="tree basdos hangau handro gendro piedro gengau piegau mildos haudos bascou epagau epadro coudro poidro cougau poigau tete talgau taldro ddpgau ddpdro acces0 acces1 acces2 acces3 acces4 pacdro pacgau hacdro hacgau arme armea armem".split()
CHANNELS={name:i for i,name in enumerate(SLOTS)}
TIMING=b''
TIMING_INDEX={}

def select_library(path):
    global HERE,CLIPS,TIMING,TIMING_INDEX
    clips=json.loads((path/'clips.json').read_text('utf8'))
    timing=zlib.decompress((path/'timing.bin').read_bytes())
    if not clips or len(timing)!=38*len(clips):
        raise ValueError('Dark Earth motion timing index is incomplete')
    HERE,CLIPS,TIMING=path,clips,timing
    TIMING_INDEX={(row[0],row[1]):i*38 for i,row in enumerate(clips)}

FAMILIES={'mar':'Walk','arr':'Idle','dia':'Dialogue','cad':'Fallen','ata':'Attack',
          'gar':'Guard','imp':'Impact','act':'Action','vic':'Victory','cri':'Cry',
          'lev':'Rise','ouv':'Open','pre':'Take','mor':'Death','don':'Give'}
# CAN stores a short ID, not a second title field. Treat expansions as
# hints and keep ambiguous tags intact instead of assigning story names.
EXACT={'cours':'Run','mort':'Death','test':'Test','essai':'Test','trans':'Transform'}
FAMILIES.update({'noy':'Drown','fat':'Fatigue','sif':'Whistle','lir':'Read','tst':'Test'})

def family(code):
    tag=code[3:].lower() if len(code)>4 else code.lower()
    return EXACT.get(tag) or FAMILIES.get(tag[:3]) or tag[:3].upper()

def clip_label(code):
    tag=code[3:].lower() if len(code)>4 else code.lower()
    if tag in EXACT:return EXACT[tag]
    if tag[:3] not in FAMILIES:return tag.upper()
    suffix=tag[3:].upper()
    if tag.startswith('fati'):suffix=tag[4:]
    return (family(code)+' '+suffix).strip()

def owner(rig):
    k=rig.get('Asset ID','')
    # Earlier add-on versions could save a duplicate Kalhi rig in a scene.
    return 'P12' if k=='P12BAK' else k
def read_clip(row):
    actor,name,n,ms,offset,size=row
    with open(HERE/'motion.bin','rb') as f:
        f.seek(offset)
        b=zlib.decompress(f.read(size))
    if len(b)!=n*208:raise ValueError('Damaged clip '+name)
    times=struct.unpack_from('<%dH'%n,b)
    # P86 MAR50 has a 96 ms key followed by 94 ms. Preserve pose order.
    previous=-1
    for i,time in enumerate(times):
        previous=max(previous+1,time-times[0])
        yield previous,struct.unpack_from('<103h',b,2*n+206*i)
def ease(t,entry,exit):
    """Fixed-point game interpolation, 0 to 1024, for one CAN interval."""
    x=max(0,min(1024,int(t*1024)))
    if not x or x==1024:return x
    a=entry*2
    b=512+exit*2
    theta=math.pi*x/1024
    sine=round(16384*math.sin(theta))
    half_cos=int(round(16384*math.cos(theta))/2)
    mid=(8192-half_cos)*(b-a)
    if x<512:
        return (mid+sine*a+8192)>>14
    return a+((mid+(16384-sine)*(1024-b)+8192)>>14)

def interpolate(first,last,factor):
    # Subtract with signed 16-bit wrapping before blending. Interpolation
    # in quaternion space alone loses the authored spin on fast attacks.
    if factor==0:return first
    if factor==1024:return last
    return tuple(x+((((y-x+32768)%65536-32768)*factor)>>10)
                 for x,y in zip(first,last))

def samples(row,fps):
    """Retain source keys at their exact subframes. Evaluate intervening
    playback frames using per-interval CAN easing and wrapped axes."""
    keys=list(read_clip(row))
    if not keys:return
    offset=TIMING_INDEX[tuple(row[:2])]
    yield 0.,keys[0][1]
    for j,((ms0,a),(ms1,b)) in enumerate(zip(keys,keys[1:])):
        start=ms0*fps/1000.
        end=ms1*fps/1000.
        # Avoid collisions with Blender's subframe key insertion threshold.
        for f in range(math.floor(start+.011)+1,math.ceil(end-.011)):
            weight=ease((f-start)/(end-start),TIMING[offset+j],TIMING[offset+19+j])
            yield float(f),interpolate(a,b,weight)
        yield end,b

def rotation(frame,i):
    a,b,c=frame[1+i*3:4+i*3]
    scale=math.tau/65536
    # The game's Y/-Z/-X row-vector convention in Blender's Z,-Y,X basis.
    return Euler((c*scale,b*scale,a*scale),'YXZ').to_quaternion()
def mapping(r):
    bones=r.pose.bones
    if 'Pelvis' in bones:
        return {p.name:CHANNELS[p.bone['Game pivot']] for p in bones
                if p.bone.get('Game pivot') in CHANNELS}
    # Small animals have custom animator rigs and no CAN of their own.
    return {n:i for n,i in {'Body':1,'Head':17,'Wing.L':11,'Wing.R':12,
                             'Tail':3,'Fin.L':11,'Fin.R':12}.items() if n in bones}
def posed(r):
    return [p for p in r.pose.bones if not p.name.startswith('REF.') and p.name!='Root']
def save_session(r,sc):
    if 'DE before' in r:return
    ad=r.animation_data_create()
    info={'pose':{p.name:[p.rotation_mode,list(p.location),list(p.scale),list(p.rotation_quaternion),list(p.rotation_euler),list(p.rotation_axis_angle)]for p in posed(r)},
          'blend':{k:v for k,v in r.pose.bones['Root'].items() if k.startswith('IK ')},
          'range':[sc.frame_start,sc.frame_end,sc.frame_current]}
    if ad.action:
        r['DE before action']=ad.action
        if ad.action_slot:info['slot']=ad.action_slot.identifier
    r['DE before']=json.dumps(info,separators=(',',':'))
def restore(r,sc):
    if 'DE before' not in r:return
    old=json.loads(r['DE before'])
    ad=r.animation_data_create()
    ad.action=None
    for p in posed(r):
        if p.name not in old['pose']:continue
        mode,loc,scale,quat,eul,axis=old['pose'][p.name]
        p.rotation_mode=mode;p.location=loc;p.scale=scale
        p.rotation_quaternion=quat;p.rotation_euler=eul;p.rotation_axis_angle=axis
    for k,v in old['blend'].items():r.pose.bones['Root'][k]=v
    if r.get('DE before action'):
        ad.action=r['DE before action']
        for slot in ad.action.slots:
            if slot.identifier==old.get('slot'):ad.action_slot=slot;break
    for k in ('DE before','DE before action','DE clip'):
        if k in r:del r[k]
    r.update_tag()
    if 'DE fitted range' in r:
        if [sc.frame_start,sc.frame_end]==list(r['DE fitted range']):
            sc.frame_start,sc.frame_end,frame=old['range'];sc.frame_set(frame)
        del r['DE fitted range']
    sc.frame_set(sc.frame_current)
def _local_rotation(q, bind, previous):
    local = bind.inverted() @ q @ bind
    if previous is not None and local.dot(previous) < 0:
        local.negate()
    return local


def apply(r,sc,row,fit=True,floor=True):
    # Swimming has no floor contact. Never bake fin or tail travel into
    # the pelvis, even when retargeting from a different archive.
    if owner(r)=='P92':floor=False
    actor,code=row[:2]
    fps=sc.render.fps/sc.render.fps_base
    frames=list(samples(row,fps))
    use=mapping(r)
    if not use:raise ValueError('No matching bones')
    ad=r.animation_data_create()
    if ad.use_tweak_mode:raise ValueError('Exit NLA tweak mode first')
    save_session(r,sc)
    action=bpy.data.actions.new('DE  ·  '+code+'  ·  '+clip_label(code)+'  /  '+r.get('Asset ID',''))
    ad.action=action
    action['CAN source']=actor+'.CAN'
    action['Clip']=code
    action['Motion label']=clip_label(code)
    action['Duration ms']=row[3]
    action['Source keys']=row[2]
    action['CAN sampler']=2
    action['Ground contact']=bool(floor)
    r['DE clip']=code
    root=r.pose.bones['Root']
    for k in root.keys():
        if k.startswith('IK '):root[k]=0.
    for p in posed(r):
        p.matrix_basis=Matrix.Identity(4)
    start=1 if fit else sc.frame_current
    action['CAN start']=start
    action['CAN fps']=fps
    bind={}
    for n in use:
        p=r.pose.bones[n];p.rotation_mode='QUATERNION'
        bind[n]=p.bone.matrix_local.to_quaternion()
    contact='Pelvis' if 'Pelvis' in use else 'Body'
    base=r.pose.bones[contact]
    up=bind[contact].inverted()@Vector((0,0,1))
    mesh=r.get('DE skin') or next((o for o in r.children if o.type=='MESH'),None)
    if floor and mesh:
        # Project each vertex through the matching rigid joint transform.
        # No world-space motion is added to the object or root control.
        owners={v.index:v.name for v in mesh.vertex_groups}
        points={}
        for v in mesh.data.vertices:
            if not v.groups:continue
            n=owners.get(max(v.groups,key=lambda x:x.weight).group)
            if n in r.data.bones:points.setdefault(n,[]).append(v.co.copy())
        floor_z=min((v.z for vs in points.values()for v in vs),default=0.)
    prev={}
    for offset,sample in frames:
        f=start+offset
        world={}
        for n,i in use.items():
            p=r.pose.bones[n]
            q=rotation(sample,i)
            local=_local_rotation(q, bind[n], prev.get(n))
            prev[n]=local
            p.rotation_quaternion=local
            p.keyframe_insert(data_path='rotation_quaternion',frame=f,group=n)
            if floor and mesh:
                pivot=p.bone.head_local
                world[n]=Matrix.Translation(pivot)@q.to_matrix().to_4x4()@Matrix.Translation(-pivot)
        if floor and mesh:
            cache={}
            def transform(n):
                if not n or n=='Root':return Matrix.Identity(4)
                if n not in cache:
                    par=r.data.bones[n].parent
                    cache[n]=transform(par.name if par else None)@world.get(n,Matrix.Identity(4))
                return cache[n]
            z=min(((transform(n)@pt).z for n,pts in points.items()for pt in pts),default=floor_z)
            base.location=up*(floor_z-z)
            base.keyframe_insert(data_path='location',frame=f,group=contact)
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    for kp in fc.keyframe_points:kp.interpolation='LINEAR'
    end=max(start+1,math.ceil(f-1e-6))
    if fit:
        sc.frame_start=start;sc.frame_end=end
        r['DE fitted range']=[start,end]
    r.update_tag();sc.frame_set(start)
    return action


def original_rotations(rig, bones, scene):
    """Reconstruct only the imported tracks to distinguish them from edits."""
    ad = rig.animation_data
    action = ad.action
    source = (action['CAN source'][:-4], action['Clip'])
    row = next(r for r in CLIPS if tuple(r[:2]) == source)
    fps = action.get('CAN fps', scene.render.fps / scene.render.fps_base)
    start = action.get('CAN start')
    if start is None:  # Older actions store no playback settings.
        bag = action.layers[0].strips[0].channelbag(ad.action_slot)
        base = bag.fcurves.find(rig.pose.bones['Pelvis'].path_from_id('rotation_quaternion'))
        if not base or not base.keyframe_points:
            return {}
        start = base.keyframe_points[0].co.x
    channels = mapping(rig)
    frames = list(samples(row, fps))
    result = {}
    for bone in bones:
        if bone.name not in channels:
            continue
        bind = bone.bone.matrix_local.to_quaternion()
        track = {}
        prev = None
        for offset, sample in frames:
            local = _local_rotation(rotation(sample, channels[bone.name]), bind, prev)
            # Blender stores key coordinates in single precision.
            frame = struct.unpack('f', struct.pack('f', start + offset))[0]
            track[frame] = prev = local
        result[bone.path_from_id('rotation_quaternion')] = track
    return result
