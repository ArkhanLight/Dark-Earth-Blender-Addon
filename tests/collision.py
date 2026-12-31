"""Run in a disposable Blender with a built library, like verify.py."""
from pathlib import Path
import sys
import tempfile
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

assert bpy.app.background
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import contact, follow

de.register()
c = bpy.context


def mesh(skin):
    c.view_layer.update()
    obj = skin.evaluated_get(c.evaluated_depsgraph_get())
    assert len(obj.data.polygons) == len(skin.data.polygons)
    assert len(obj.data.vertices) == len(skin.data.vertices)
    for m in obj.modifiers:
        if m.type == 'NODES':
            assert not m.node_warnings, list(m.node_warnings)
    return [v.co.copy() for v in obj.data.vertices]


def indices(skin, names):
    groups = {g.index for g in skin.vertex_groups if g.name in names}
    return {v.index for v in skin.data.vertices
            if any(g.group in groups and g.weight > 0 for g in v.groups)}


def distance(a, b, ids=None):
    if ids is None:
        ids = range(len(a))
    return max((a[i]-b[i]).length for i in ids)


def intersections(skin, points, cloth):
    def tree(ids):
        faces = [tuple(f.vertices) for f in skin.data.polygons if set(f.vertices) <= ids]
        return BVHTree.FromPolygons(points, faces)
    body = indices(skin, contact.LOWER if cloth else contact.UPPER)
    pieces = indices(skin, [p.name for p in follow.parts(skin.parent, cloth)])
    return len(tree(body).overlap(tree(pieces)))


# Deliberately drive each free panel toward the body. The visible geometry
# may pivot, but neither a strand's edge lengths nor any body vertex may change.
for cloth, catalog in ((False,follow.HAIR), (True,follow.CLOTHING)):
    option = 'de_clothing_collision' if cloth else 'de_hair_collision'
    strength = 'de_clothing_strength' if cloth else 'de_follow_strength'
    for key in catalog:
        rig = de.append_asset(c,key,(1.5,2,0))
        skin = rig['DE skin']
        assert not getattr(rig,option)
        setattr(rig,strength,50.)
        c.view_layer.update()
        bones = follow.parts(rig,cloth)
        panels = []
        for root, group in contact._strips(bones):
            panels.append(indices(skin,group))
            axis = Vector((0,0,-1)).cross(Vector(contact._orientation(root,cloth)[0]))
            angle = -1.05 if key in ('P06','P30') and not cloth else -.60
            pivot = root.head.copy()
            root.matrix = (Matrix.Translation(pivot) @ Matrix.Rotation(angle,4,axis)
                           @ Matrix.Translation(-pivot) @ root.matrix)
        rig.update_tag()
        raw = mesh(skin)
        setattr(rig,option,True)
        corrected = mesh(skin)
        assert distance(raw,corrected) > .005, (key,cloth)
        fixed = set(range(len(raw))).difference(*panels)
        assert distance(raw,corrected,fixed) < .00001
        for ids in panels:
            p = next(iter(ids))
            assert all(abs((corrected[i]-corrected[p]).length -
                           (raw[i]-raw[p]).length) < .00001 for i in ids)
        if key in ('P02','P12','P72'):
            assert intersections(skin,corrected,cloth) < intersections(skin,raw,cloth)
        setattr(rig,option,False)
        assert len(skin.modifiers)==1 and distance(raw,mesh(skin)) < .00001
        bpy.data.objects.remove(skin,do_unlink=True)
        bpy.data.objects.remove(rig,do_unlink=True)
    print('Checked contact on',len(catalog),'rigs for',option)


# Measure the actual ponytail tip against the posed torso, including cases
# where the game mesh leaves a gap even before physics has moved the hair.
for key in ('P00','P01','P02'):
    rig = de.append_asset(c,key,(0,0,0))
    skin = rig['DE skin']
    raw = mesh(skin)
    tip = min(indices(skin,['Accessory.0']), key=lambda i: raw[i].z)
    ids = indices(skin,contact.UPPER)
    faces = [list(f.vertices) for f in skin.data.polygons if set(f.vertices) <= ids]
    surface = BVHTree.FromPolygons(raw,faces)
    rig.de_hair_collision = True
    for strength in (0.,100.):
        rig.de_follow_strength = strength
        settled = mesh(skin)
        gap = surface.find_nearest(settled[tip])[-1]
        assert .0004 < gap < .005, (key,gap)
        assert gap < surface.find_nearest(raw[tip])[-1]
        assert distance(raw,settled,ids) < .00001
    rig.de_hair_collision = False
    assert distance(raw,mesh(skin)) < .00001
    bpy.data.objects.remove(skin,do_unlink=True)
    bpy.data.objects.remove(rig,do_unlink=True)

# Both options on the same actor. Exercise live pose changes, scrubbing,
# independent toggles and a saved scene without generating animation keys.
rig = de.append_asset(c,'P02',(0,0,0))
skin = rig['DE skin']
c.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='POSE')
rig.de_follow_strength = rig.de_clothing_strength = 50.
# Raise one knee without touching the garment or advancing the timeline.
# Its front must lift, the back should stay put, and lowering should reset it.
rig.pose.bones['Root']['IK Leg.L'] = 0.
rig.update_tag()
rig.de_clothing_collision = True
neutral = mesh(skin)
leg = rig.pose.bones['Thigh.L']
rest = leg.matrix.copy()
leg.matrix = (Matrix.Translation(leg.head) @ Matrix.Rotation(-.5,4,'X')
              @ Matrix.Translation(-leg.head) @ rest)
rig.update_tag()
raised = mesh(skin)
assert distance(raised,neutral,indices(skin,['Accessory.3'])) > .1
assert distance(raised,neutral,indices(skin,['Accessory.4'])) < .00001
leg.matrix = rest
rig.update_tag()
assert distance(neutral,mesh(skin)) < .00001
rig.de_clothing_collision = False
row = next(row for row in de.mo.CLIPS if row[0]=='P02' and row[1]=='p02ata02')
action = de.mo.apply(rig,c.scene,row)
def keys():
    return [[tuple(k.co) for k in fc.keyframe_points] for layer in action.layers
            for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]
original = keys()
hair = indices(skin, ['Accessory.0'])
cloth = indices(skin, ['Accessory.3','Accessory.4'])
def sample(frame):
    c.scene.frame_set(frame)
    return mesh(skin)
uncorrected = [sample(f) for f in range(1,16)]
rig.de_hair_collision = True
hair_only = [sample(f) for f in range(1,16)]
assert max(distance(a,b,hair) for a,b in zip(uncorrected,hair_only)) > .01
assert max(distance(a,b,cloth) for a,b in zip(uncorrected,hair_only)) < .00001
rig.de_clothing_collision = True
both = [sample(f) for f in range(1,16)]
assert max(distance(a,b,hair) for a,b in zip(both,hair_only)) < .00001
assert max(distance(a,b,cloth) for a,b in zip(both,hair_only)) > .01
assert distance(both[1],sample(2)) < .00001
assert original == keys()
assert len(skin.modifiers)==3
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp)/'contact.blend')
    name = rig.name
    bpy.ops.wm.save_as_mainfile(filepath=path,copy=True,relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path,load_ui=False)
    rig = bpy.data.objects[name]
    skin = rig['DE skin']
    action = rig.animation_data.action
    assert rig.de_hair_collision and rig.de_clothing_collision
    assert len(skin.modifiers)==3
    assert distance(both[1],sample(2)) < .00001
    rig.de_follow_strength = 0.
    assert len(skin.modifiers)==3
    rig.de_hair_collision = False
    assert len(skin.modifiers)==2
    assert distance(both[1],sample(2),cloth) < .00001
    rig.de_follow_strength = 50.
    rig.de_hair_collision = True
    assert distance(both[11],sample(12)) < .00001
    rig.de_hair_collision = rig.de_clothing_collision = False
    assert distance(uncorrected[11],sample(12)) < .00001
    assert len(skin.modifiers)==1 and original==keys()
de.unregister()
print('Validated two independent collision settings, action keys, pose mode, scrubbing and file reload.')
