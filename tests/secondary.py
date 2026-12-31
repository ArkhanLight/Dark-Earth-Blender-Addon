"""Test opt-in, deterministic physics in Blender."""
import tempfile
from pathlib import Path
import sys
import bpy

assert bpy.app.background
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import follow

de.register()
c = bpy.context
s = c.scene


def snapshot(rig, clothing=False):
    return [p.matrix.copy() for p in follow.parts(rig, clothing)]


def difference(a, b):
    return max(abs(i-j) for u,v in zip(a,b) for row,col in zip(u,v) for i,j in zip(row,col))


def keys(action):
    return [[tuple(p.co) for p in fc.keyframe_points] for layer in action.layers
            for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]


for key, clothing in ([(k, False) for k in (*follow.HAIR, *follow.TAILS)] +
                      [(k, True) for k in follow.CLOTHING]):
    rig = de.append_asset(c,key,(0,0,0))
    skin = rig['DE skin']
    strength = 'de_clothing_strength' if clothing else 'de_follow_strength'
    slots = follow.CLOTHING[key] if clothing else (follow.HAIR.get(key) or follow.TAILS[key])
    parts = follow.parts(rig, clothing)
    assert len(parts)==len(slots),key
    assert not set(follow.parts(rig)).intersection(follow.parts(rig, True))
    assert not follow._enabled(rig) and getattr(rig, strength)==0.
    if key in follow.IK:
        rig.pose.bones['Root'][follow.IK[key]] = 0.
    for f,x in ((1,0.),(11,.18),(25,.18)):
        rig.location.x = x
        rig.keyframe_insert(data_path='location',frame=f)
    s.frame_set(1)
    static = snapshot(rig, clothing)
    setattr(rig, strength, 50.)
    c.view_layer.update()
    assert difference(snapshot(rig, clothing),static) < .0001,key
    s.frame_set(7)
    moving = snapshot(rig, clothing)
    assert difference(moving,static) > .005,key
    setattr(rig, strength, 0.)
    c.view_layer.update()
    assert difference(snapshot(rig, clothing),static) < .0001,key
    setattr(rig, strength, 250.)
    assert getattr(rig, strength)==100.
    c.view_layer.update()
    assert difference(snapshot(rig, clothing),static) > difference(moving,static)*1.5,key
    setattr(rig, strength, 50.)
    s.frame_set(25)
    assert difference(snapshot(rig, clothing),static) < .0001,key
    s.frame_set(7)
    assert difference(snapshot(rig, clothing),moving) < .0001,key
    if key in follow.IK:
        root = rig.pose.bones['Root']
        root[follow.IK[key]] = 1.
        rig.update_tag()
        c.view_layer.update()
        assert all(p.constraints[follow.FOLLOW].influence == 0. for p in parts)
        root[follow.IK[key]] = 0.
        rig.update_tag()
    setattr(rig, strength, 0.)
    c.view_layer.update()
    assert difference(snapshot(rig, clothing),static) < .0001,key
    assert not any(co.name in (follow.LEAN,follow.FOLLOW) for p in parts for co in p.constraints)
    bpy.data.objects.remove(skin,do_unlink=True)
    bpy.data.objects.remove(rig,do_unlink=True)

for asset in ('P35', 'P05'):  # jaw, belt pouch
    obj = de.append_asset(c,asset,(0,0,0))
    assert not follow.parts(obj) and not follow.parts(obj, True)
dual = de.append_asset(c,'P02',(0,0,0))
other = de.append_asset(c,'P02',(0,0,0))
dual_name = dual.name
for f,x in ((1,0.),(11,.18)):
    dual.location.x = x
    dual.keyframe_insert(data_path='location',frame=f)
s.frame_set(7)
hair, cloth = snapshot(dual), snapshot(dual,True)
dual.de_clothing_strength = 32.5
c.view_layer.update()
cloth_moving = snapshot(dual,True)
assert difference(cloth,cloth_moving) > .005
assert difference(hair,snapshot(dual)) < .0001
dual.de_follow_strength = 80.
c.view_layer.update()
hair_moving = snapshot(dual)
assert difference(hair,hair_moving) > .005
assert difference(cloth_moving,snapshot(dual,True)) < .0001
dual.de_clothing_strength = 0.
c.view_layer.update()
assert difference(cloth,snapshot(dual,True)) < .0001
assert difference(hair_moving,snapshot(dual)) < .0001
dual.de_clothing_strength = 32.5
assert not follow._enabled(other)
assert other.de_clothing_strength == other.de_follow_strength == 0.
other_name = other.name
# Emulate a preview file with an explicitly set hair slider and the old
# implicit 100% clothing strength. Both were enabled when the file was saved.
other.de_follow_motion = True
other.de_clothing_motion = True
other.de_follow_strength = 90.
other.property_unset('de_strength_rescaled')
rig = de.append_asset(c,'P12',(0,0,0))
row = next(row for row in de.mo.CLIPS if row[0]=='P12' and row[3]>800)
action = de.mo.apply(rig,s,row)
before = keys(action)
s.frame_set(7)
manual = snapshot(rig)
rig.de_follow_strength = 50.
c.view_layer.update()
moving = snapshot(rig)
assert difference(moving,manual) > .0005
assert before == keys(action)
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp)/'hair.blend')
    name = rig.name
    # Mimic a rig saved when helpers were hidden in Edit Mode only.
    helper = rig.pose.bones['MCH.Clavicle.L']
    helper.hide = False
    rig.data.collections['Bend guides'].unassign(helper.bone)
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    rig = bpy.data.objects[name]
    assert rig.de_follow_strength == 50.
    helper = rig.pose.bones['MCH.Clavicle.L']
    assert helper.hide and 'Bend guides' in helper.bone.collections
    dual = bpy.data.objects[dual_name]
    assert follow._enabled(dual)
    assert dual.de_clothing_strength == 32.5 and dual.de_follow_strength == 80.
    other = bpy.data.objects[other_name]
    assert other.de_follow_strength == 30.
    assert abs(other.de_clothing_strength - 100./3.) < .0001
    follow._upgrade_strengths()
    assert other.de_follow_strength == 30.
    assert abs(other.de_clothing_strength - 100./3.) < .0001
    c.scene.frame_set(2)
    c.scene.frame_set(7)
    assert difference(cloth_moving,snapshot(dual,True)) < .0001
    assert difference(hair_moving,snapshot(dual)) < .0001
    assert difference(snapshot(rig),moving) < .0001
    rig.de_follow_strength = 0.
    c.view_layer.update()
    assert difference(snapshot(rig),manual) < .0001
    assert before == keys(rig.animation_data.action)
    de.mo.restore(rig,c.scene)
de.unregister()
assert follow._sample_frame not in bpy.app.handlers.frame_change_pre
assert follow._upgrade_strengths not in bpy.app.handlers.load_post
print('Physics verified on',len(follow.HAIR),'hair rigs,',len(follow.TAILS),'tails and',
      len(follow.CLOTHING),'clothing rigs, including strength, seek, IK, clip keys and reload.')
