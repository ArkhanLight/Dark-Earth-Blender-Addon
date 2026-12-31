"""Exercise the individual attachment checkboxes and key diamonds."""
from pathlib import Path
import tempfile
import sys
import bpy

assert bpy.app.background
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de

de.register()
c = bpy.context
s = c.scene
eq = de.equipment
assert not hasattr(s, 'de_key_equipment')


def add(key):
    return de.append_asset(c, key, (0,0,0))


actor, axe, gun = add('P01'), add('OB26'), add('OB35')


def change(f, action, side, *objects):
    s.frame_set(f)
    bpy.ops.object.select_all(action='DESELECT')
    targets = objects or [actor]
    for o in targets:
        o.select_set(True)
    c.view_layer.objects.active = targets[-1]
    assert bpy.ops.de.equipment(action=action, side=side) == {'FINISHED'}


def near(a, b):
    assert max(abs(x-y) for u, v in zip(a,b) for x,y in zip(u,v)) < .00004


change(1, 'EQUIP', 'L', actor, gun)
gun.location.y += .02
c.view_layer.update()
before = gun.matrix_world.copy()
change(1, 'KEY', 'L')
near(gun.matrix_world, before)
assert eq.attachment_icon(gun, actor, 'L', 1) == 'KEYFRAME_HLT'
change(2, 'EQUIP', 'R', actor, axe)
assert not eq.tracks(axe) and axe.parent == actor
for frame, x in ((1, 0.), (20, 2.)):
    actor.location.x = x
    actor.keyframe_insert(data_path='location', frame=frame)
s.frame_set(6)
released = gun.matrix_world.copy()
change(6, 'TOGGLE', 'L', gun)
assert eq.selection(c) == (actor, None)
assert eq.released(actor,'L',s) == gun
assert eq.held(actor) == {'R':axe}
s.frame_set(10)
near(released, gun.matrix_world)
change(11, 'TOGGLE', 'L')
assert eq.held(actor) == {'R':axe, 'L':gun}
assert gun.matrix_world.is_negative
assert axe.parent == actor and not eq.tracks(axe)
change(12, 'TOGGLE', 'R', axe)
assert not eq.tracks(axe) and not axe.parent
free = axe.matrix_world.copy()
change(12, 'KEY', 'R')
assert not eq.wearer(axe)
near(axe.matrix_world, free)
change(16, 'TOGGLE', 'R')
assert eq.held(actor) == {'R':axe,'L':gun}
change(18, 'TOGGLE', 'L')
change(20, 'TOGGLE', 'R')
assert not eq.held(actor)
assert eq.released(actor, 'R', s) == axe and eq.released(actor, 'L', s) == gun


def verify():
    for frame in (1,5,6,9,10,11,15,16,17,18,19,20,7,17,20):
        s.frame_set(frame)
        held = eq.held(actor)
        assert ('L' in held) == (frame < 6 or 11 <= frame < 18), (frame, held)
        assert ('R' in held) == (16 <= frame < 20), (frame, held)
        if 6 <= frame < 11:
            near(gun.matrix_world, released)
        if frame < 16:
            near(axe.matrix_world, free)


verify()
with tempfile.TemporaryDirectory() as tmp:
    names = actor.name, gun.name, axe.name
    path = str(Path(tmp) / 'hands.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    actor, gun, axe = (bpy.data.objects[n] for n in names)
    s = c.scene
    verify()
    change(22,'TOGGLE','L')
    assert eq.held(actor) == {'L':gun}
    change(23,'TOGGLE','R')
    assert eq.held(actor) == {'L':gun,'R':axe}
    change(26,'MOVE','L')
    assert eq.held(actor) == {'L':axe,'R':gun}
    verify()
    change(30,'TOGGLE','L')
    change(31,'TOGGLE','R')
    assert eq.released(actor, 'L', s) == axe and eq.released(actor, 'R', s) == gun
    s.frame_set(20)
    assert eq.released(actor, 'L', s) == gun and eq.released(actor, 'R', s) == axe
de.unregister()
print('Validated independent static and animated hand controls, released keys, swaps and reload.')
