"""Opt-in CAN cleanup in a disposable Blender with a built library."""
from pathlib import Path
import sys
import bpy

assert bpy.app.background
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import follow

de.register()
c = bpy.context
s = c.scene


def select(rig):
    for obj in c.selected_objects:
        obj.select_set(False)
    rig.select_set(True)
    c.view_layer.objects.active = rig


def snapshot(rig):
    return {path: {i: [tuple(p.co) for p in fc.keyframe_points] for i, fc in curves.items()}
            for path, curves in follow._channels(rig).items()}


def load(rig, clip, fit=True):
    return de.mo.apply(rig, s, next(r for r in de.mo.CLIPS if r[1] == clip), fit=fit)


clear = bpy.ops.de_cast.remove_part_keys
r = de.append_asset(c, 'P02', (0, 0, 0))
select(r)
assert clear() == {'CANCELLED'}
action = load(r, 'p02mar01')
# Simulate a 1.2 action, including a key before the imported range.
del action['CAN start'], action['CAN fps']
initial = snapshot(r)
for prop, value in (('de_follow_strength', 100.), ('de_clothing_strength', 65.),
                    ('de_hair_collision', True), ('de_clothing_collision', True)):
    setattr(r, prop, value)
    r.keyframe_insert(data_path=prop, frame=-3)
    r.keyframe_insert(data_path=prop, frame=9)
before = snapshot(r)
assert all(before[k] == keys for k, keys in initial.items())
assert follow.has_part_keys(r, False) and follow.has_part_keys(r, True)
hair = {p.path_from_id('rotation_quaternion') for p in follow.parts(r)}
cloth = {p.path_from_id('rotation_quaternion') for p in follow.parts(r, True)}
# Both characters start on the same slot of the same action.
other = de.append_asset(c, 'P02', (2, 0, 0))
ad = other.animation_data_create()
ad.action = action
ad.action_slot = r.animation_data.action_slot
assert snapshot(other) == before
prop = de.append_asset(c, 'OB26', (0, 0, 0))
select(r)
prop.select_set(True)
c.view_layer.objects.active = prop
assert de.rig._actor(c) == r
s.frame_set(9, subframe=.25)
assert clear(clothing=False) == {'FINISHED'}
assert s.frame_current_final == 9.25
assert r.animation_data.action != action and ad.action == action
assert snapshot(r) == {k:v for k,v in before.items() if k not in hair}
assert snapshot(other) == before and not follow.has_part_keys(r, False)
assert all(tuple(p.rotation_quaternion) == (1., 0., 0., 0.) for p in follow.parts(r))
assert clear(clothing=False) == {'CANCELLED'}
select(r)
bpy.ops.object.mode_set(mode='POSE')
assert clear(clothing=True) == {'FINISHED'}
assert snapshot(r) == {k:v for k,v in before.items() if k not in hair | cloth}
assert snapshot(other) == before
bpy.ops.object.mode_set(mode='OBJECT')

# Later actions preserve their start and FPS across changes to the timeline.
s.frame_set(38)
load(r, 'p02ata02', fit=False)
s.render.fps = 30
bone = follow.parts(r)[0]
path = bone.path_from_id('rotation_quaternion')
fc = follow._channels(r)[path][2]
fc.keyframe_points[3].co.y += .2
edited = fc.keyframe_points[3].co.x
bone.rotation_quaternion = (1,0,0,0)
bone.keyframe_insert(data_path='rotation_quaternion', frame=120)
bone.keyframe_insert(data_path='location', frame=41)
changed = snapshot(r)
assert clear(clothing=False) == {'FINISHED'}
after = snapshot(r)
for k, curves in changed.items():
    if k == path:
        for i, points in curves.items():
            assert after[k][i] == [p for p in points if p[0] in (edited, 120)]
    else:
        assert after[k] == curves
assert clear(clothing=False) == {'CANCELLED'}
assert snapshot(r) == after

# An unrelated action and tails are never candidates.
r.animation_data.action = None
bone.keyframe_insert(data_path='rotation_quaternion', frame=1)
assert clear(clothing=False) == {'CANCELLED'}
assert path in snapshot(r)
tail = de.append_asset(c, 'P92', (4,0,0))
select(tail)
load(tail, next(row[1] for row in de.mo.CLIPS if row[0] == 'P92'))
assert not follow.has_part_keys(tail, False)
assert clear(clothing=False) == {'CANCELLED'}
de.unregister()
print("Validated opt-in removal, legacy clips, shared actions, edited keys and independent physics.")
