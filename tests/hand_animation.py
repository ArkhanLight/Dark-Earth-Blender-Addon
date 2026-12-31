"""Playback and save/reload checks for keyed hand equipment in Blender 5.3."""
from pathlib import Path
import tempfile
import sys
import bpy

assert bpy.app.background
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from mathutils import Matrix

de.register()
c = bpy.context
s = c.scene
eq = de.equipment


def add(key, x=0):
    return de.append_asset(c, key, (x,0,0))


def change(frame, *objects, act='EQUIP', side='R'):
    s.frame_set(frame)
    bpy.ops.object.select_all(action='DESELECT')
    for o in objects:
        o.select_set(True)
    c.view_layer.objects.active = objects[-1]
    assert bpy.ops.de.equipment(action=act, side=side) == {'FINISHED'}


def near(a, b, tol=.00004):
    error = max(abs(i-j) for row,col in zip(a,b) for i,j in zip(row,col))
    assert error < tol, (s.frame_current, error, a, b)


def check(frame, side=None, world=None):
    s.frame_set(frame)
    if world is not None:
        near(axe.matrix_world, world)
    assert (eq.wearer(axe) == actor) == bool(side)
    if side:
        assert eq.held(actor)[side] == axe
        assert axe.matrix_world.is_negative == (side == 'L')
        b = eq.socket(actor, side)
        expected = (actor.matrix_world @ b.matrix @ Matrix.Translation((0,b.length,0)) @
                    eq.anchor(actor,b,side,axe) @ eq.orientation(axe,side) @
                    Matrix.Translation(-(axe.scale * eq.pivot(axe))) @ Matrix.Diagonal((*axe.scale,1)))
        near(axe.matrix_world, expected)


actor = add('P01', .3)
actor.scale = (1.25,)*3
axe = add('OB26', 2)
axe.rotation_euler.x = .27
axe.scale = (.92,1.12,.87)
c.view_layer.update()
start = axe.matrix_world.copy()
for frame in (1,12,25,40):
    actor.location.x = frame/8
    actor.rotation_euler.z = frame/60
    for path in ('location','rotation_euler'):
        actor.keyframe_insert(data_path=path, frame=frame)
s.tool_settings.use_keyframe_insert_auto = True
change(8, axe, actor)
assert axe.select_get() and actor.select_get()
check(1, world=start)
check(7, world=start)
check(8, 'R')
check(10, 'R')
change(13, axe, act='MOVE')
check(13, 'L')
check(12, 'R')
check(16, 'L')
released = axe.matrix_world.copy()
change(16, actor, act='DROP', side='L')
check(30, world=released)
check(16, world=released)
check(15, 'L')
check(10, 'R')
check(1, world=start)
change(22, actor, axe)
check(30, 'R')
check(19, world=released)
check(1, world=start)
check(10, 'R')

# Key a release on a pre-existing, manually adjusted static grip.
prop = add('OB15')
other = add('P12', 3)
s.tool_settings.use_keyframe_insert_auto = False
change(30, prop, other, side='L')
assert not prop.select_get()
prop.rotation_euler.x = .15
prop.location.y += .05
c.view_layer.update()
poses = {}
for frame in (2,18,26,30):
    s.frame_set(frame)
    poses[frame] = prop.matrix_world.copy()
s.tool_settings.use_keyframe_insert_auto = True
change(30, other, act='DROP', side='L')
s.tool_settings.use_keyframe_insert_auto = False
for frame in (40,30,26,18,2):
    s.frame_set(frame)
    near(prop.matrix_world, poses[min(frame,30)])
# A timed prop stays animated even after turning off Auto Keying.
change(32, prop, actor, side='L')
change(35, actor, act='MOVE')
assert eq.held(actor) == {'L':axe,'R':prop}
assert axe.matrix_world.is_negative and not prop.matrix_world.is_negative
s.frame_set(34)
assert eq.held(actor) == {'L':prop,'R':axe}
assert prop.matrix_world.is_negative and not axe.matrix_world.is_negative
change(40, actor, act='DROP', side='L')
change(41, other, axe, side='L')
assert eq.held(other) == {'L':axe}
assert eq.held(actor) == {'R':prop}
for f in (2,4,9,13,16,19,23,29,30,40,41,46):
    s.frame_set(f)
    assert sum(t.influence>.5 for t in eq.tracks(axe)) <= 1

with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp)/'keyed.blend')
    names = actor.name, axe.name, prop.name, other.name
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    actor, axe, prop, other = (bpy.data.objects[n] for n in names)
    s = c.scene
    check(1, world=start)
    check(10, 'R')
    check(15, 'L')
    check(19, world=released)
    check(23, 'R')
    check(35, 'L')
    s.frame_set(46)
    assert eq.held(other) == {'L':axe} and eq.held(actor) == {'R':prop}

de.unregister()
print('Validated timed pickup, release, re-grip, Auto Keying, swaps, handoff and reload.')
