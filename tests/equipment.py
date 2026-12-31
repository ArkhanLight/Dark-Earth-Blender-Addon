"""Run with blender -b --factory-startup --python-exit-code 1 -P tests/equipment.py."""
import json
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

if not bpy.app.background:
    raise RuntimeError("Run this in a disposable background Blender.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import formats

de.register()
eq = de.equipment
c = bpy.context
assert de.setup.current


def append(key):
    return de.append_asset(c, key, (0, 0, 0))


def select(*objects):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    c.view_layer.objects.active = objects[-1]


def equip(action, side='R', expected='FINISHED'):
    assert expected in bpy.ops.de.equipment(action=action, side=side)


def near(first, second, tol=1e-4):
    assert max(abs(a - b) for r, s in zip(first, second) for a, b in zip(r, s)) < tol


def at_socket(actor, item, side):
    bone = actor.pose.bones['Grip.' + side]
    target = actor.matrix_world @ bone.head
    if eq.FITS[item['DE asset']].get('palm') == 'shaft':
        # P01 has slightly different hand meshes on each side.
        center = (4.0004, 1.4628, -14.9303) if side == 'R' else (-4.1051, 1.6764, -13.8927)
        if item['DE asset'] == 'OB74':
            center = (-4.337, 1.4628, -14.9303) if side == 'R' else (4.2494, 1.6764, -13.8927)
        frame = actor.matrix_world @ bone.matrix @ bone.bone.matrix_local.inverted()
        target += frame.to_3x3() @ (Vector(center) * .001)
    tolerance = .0001 if eq.FITS[item['DE asset']].get('palm') == 'shaft' else .011
    assert (item.matrix_world @ eq.pivot(item) - target).length < tolerance, item.name


actor = append('P01')
actor.location = (1, -3, .31)
actor.rotation_euler.z = 1.24
actor.scale = (1.25,) * 3
skin = actor['DE skin']
axe, saber, bottle = (append(key) for key in ('OB26', 'OB38', 'OB24'))
axe.scale = (.9, .8, .7)
select(axe, skin)
equip('EQUIP')
at_socket(actor, axe, 'R')
assert (axe.matrix_world.to_scale() - Vector((.9, .8, .7))).length < .0001
select(actor, saber)
equip('EQUIP', 'R', 'CANCELLED')
assert saber.parent is None
equip('EQUIP', 'L')
at_socket(actor, saber, 'L')
assert not hasattr(axe, 'de_grip')
neutral = axe.matrix_basis.copy()
axe.location += Vector((.02, -.03, .04))
axe.rotation_euler.x = .25
local = axe.matrix_basis.copy()
equip('MOVE')
assert eq.held(actor) == {'L': axe, 'R': saber}
near(local, axe.matrix_basis)
axe.matrix_basis = neutral
c.view_layer.update()
at_socket(actor, axe, 'L')
equip('MOVE')
assert eq.held(actor) == {'R': axe, 'L': saber}

clip = next(row for row in de.mo.CLIPS if row[:2] == ['P01', 'p01ata10'])
de.mo.apply(actor, c.scene, clip)
for frame in range(1, c.scene.frame_end + 1):
    c.scene.frame_set(frame)
    at_socket(actor, axe, 'R')
    at_socket(actor, saber, 'L')
de.mo.restore(actor, c.scene)
select(actor)
bpy.ops.object.mode_set(mode='POSE')
for side, obj in [('R', axe), ('L', saber)]:
    for ik in (False, True):
        before = obj.matrix_world.copy()
        assert 'FINISHED' in bpy.ops.de_cast.limb_mode(limb='Arm.' + side, ik=ik)
        c.view_layer.update()
        near(obj.matrix_world, before, .0005)
        at_socket(actor, obj, side)
    actor.pose.bones['IK.Hand.' + side].location.x += .07
    c.view_layer.update()
    at_socket(actor, obj, side)
bpy.ops.object.mode_set(mode='OBJECT')
select(saber)
before = saber.matrix_world.copy()
equip('DROP', 'L')
near(saber.matrix_world, before)
assert saber.parent is None and eq.MARK not in saber
select(actor)
equip('MOVE')
at_socket(actor, axe, 'L')
equip('DROP', 'L')

select(actor, axe, saber)
equip('EQUIP', 'L', 'CANCELLED')
select(actor, append('sheet_P12'))
equip('EQUIP', 'R', 'CANCELLED')
select(actor, bottle)
bottle.parent = saber
equip('EQUIP', 'R', 'CANCELLED')
assert bottle.parent == saber
bottle.parent = None

# Check both existing libraries and the original OME markers that new builds retain.
recipes = json.loads((Path(de.__file__).parent / 'bindings.json').read_bytes())
# Independent source-to-Grip.R matrices from the fitted P01 scene. These
# include a posed arm, an axe, the engraved coin, and the terra-cotta bowl.
reviewed = {
    'OB23': ((-.981343, .1198887, -.1503073, -.0497036),
             (-.0881354, -.9753077, -.202501, -.0277732),
             (-.1708735, -.1854755, .9676784, -.1412214)),
    'OB26': ((-.9814959, .16492, -.0972984, -.0719206),
             (-.1622423, -.9861344, -.0348725, .2368038),
             (-.1017005, -.0184411, .9946442, -.0367386)),
    'OB60': ((-.9651049, -.2575814, .0471637, -.0135004),
             (.0042901, -.1956366, -.9806671, -.0446382),
             (.2618286, -.9462444, .1899151, -.04286)),
    'OB65': ((-.8930908, -.0958588, -.4395446, .0649728),
             (.0811018, -.9953337, .0522817, -.0550225),
             (-.4425054, .0110446, .8966979, -.0917269)),
}
with bpy.data.libraries.load(str(de.LIB / 'I.blend'), link=False) as (src, dst):
    dst.objects = [name for cat, key, name, label in de.CATALOG if cat == 'I']
original = {obj['DE asset']: obj for obj in dst.objects}
assert set(original) == set(eq.FITS)
actor.scale = (1, 1, 1)
c.view_layer.update()
presets = {k for k, fit in eq.FITS.items() if 'palm' in fit}
assert sum(fit.get('palm') == 'shaft' for fit in eq.FITS.values()) == 25
assert len(presets) == 104
weapons = 0
assert set(de.find_assets('I', 'All', '')) == set(original) - {'OB68'}
for key in original:
    if de.GROUPS[key] == 'Weapons':
        assert key in presets
        weapons += 1
    obj = append(key)
    if 'marker' in eq.FITS[key]:
        recipe = recipes[key]
        source = Path(de.setup.game) / recipe['path']
        if source.is_file():
            native = formats.item_grip(source.read_bytes(), recipe)
            assert (Vector(native) - eq.game_pivot(obj)).length < .001, key
            obj['DE game pivot'] = native
            assert (eq.game_pivot(obj) - Vector(native)).length < 1e-6
    # A drop is always rigid. The centered origin and new axes must not
    # affect the original vertices' positions once the object is equipped.
    frame = de.item_frames.source_to_item(obj)
    source = original[key]
    assert abs(frame.determinant() - 1.) < 1e-5
    assert len(source.data.vertices) == len(obj.data.vertices)
    assert max((frame @ v.co - w.co).length for v, w in
               zip(source.data.vertices, obj.data.vertices)) < .000003
    if de.GROUPS[key] == 'Doors':
        near(frame, Matrix.Identity(4))
    if de.GROUPS[key] in ('Weapons', 'Doors'):
        assert frame.translation.length == 0
    else:
        assert all(abs(min(axis)+max(axis)) < 1e-5 for axis in
                   zip(*(v.co for v in obj.data.vertices)))
    assert obj.rotation_euler.to_matrix().is_identity
    offset = de.ground_offset(obj)
    heights = [v.co.z + offset for v in obj.data.vertices]
    assert abs(min(heights)) < 1e-6
    if key == 'OB65':
        assert max(heights[30:40]) < .0001 and min(heights[:10]) > .069
    if key == 'OB60':
        assert max(heights) < .009 and max(heights[16:]) < .0001
    for side in ('R', 'L'):
        near(eq.orientation(obj, side) @ frame.to_3x3().to_4x4(),
             eq.orientation(source, side), 1e-5)
        assert (frame @ eq.pivot(source) - eq.pivot(obj)).length < 1e-5
    select(obj, actor)
    equip('EQUIP')
    at_socket(actor, obj, 'R')
    if key in reviewed:
        grip = eq.socket(actor, 'R')
        parent = actor.matrix_world @ grip.matrix @ Matrix.Translation((0, grip.length, 0))
        near(parent.inverted() @ obj.matrix_world @ frame, reviewed[key], .00001)
    if key in presets:
        assert eq.orientation(obj, 'R') != eq.orientation(obj, 'L')
        assert abs(eq.orientation(obj, 'R').determinant() - 1.) < 1e-5
    right = obj.matrix_world.copy()
    equip('MOVE')
    at_socket(actor, obj, 'L')
    if key in presets:
        # Compare actual mesh positions around the contact, in actor space.
        # Different rotations are insufficient for an asymmetric prop.
        flip = Matrix.Diagonal((-1., 1., 1.))
        right_local = (actor.matrix_world.inverted() @ right).to_3x3()
        left_local = (actor.matrix_world.inverted() @ obj.matrix_world).to_3x3()
        near(left_local, flip @ right_local, 1e-5)
        assert obj.matrix_world.is_negative
    else:
        assert not obj.matrix_world.is_negative
    before = obj.matrix_world.copy()
    equip('DROP', 'L')
    near(before, obj.matrix_world)
    if key in ('OB26', 'OB35', 'OB65'):
        select(obj, actor)
        equip('EQUIP', 'L')
        near(before, obj.matrix_world)
        equip('MOVE')
        near(right, obj.matrix_world)
        equip('DROP', 'R')
    bpy.data.objects.remove(obj, do_unlink=True)
assert weapons == 33

count = 0
shoulders = 0
for key in de.find_assets('C', 'All', ''):
    character = append(key)
    layer = character.data.collections.get('Shoulders')
    if layer:
        assert layer.is_visible
        shoulders += 1
    model = character['DE skin']
    for side in 'LR':
        select(model, bottle)
        unsupported = key in ('P91', 'P92') or de.GROUPS[key] == 'Animals' or (
            (key, side) in {('P31', 'R'), ('P63', 'L'), ('P66', 'L')})
        if unsupported:
            equip('EQUIP', side, 'CANCELLED')
            continue
        equip('EQUIP', side)
        assert bottle.parent == character and bottle.parent_bone.endswith('.' + side)
        group = model.vertex_groups['Hand.' + side].index
        verts = [model.matrix_world @ v.co for v in model.data.vertices
                 if any(g.group == group for g in v.groups)]
        point = bottle.matrix_world @ eq.pivot(bottle)
        assert min((point - v).length for v in verts) < .20, (key, side, point)
        equip('DROP', side)
        count += 1
    bpy.data.objects.remove(model, do_unlink=True)
    bpy.data.objects.remove(character, do_unlink=True)
assert shoulders == 96

select(axe, actor)
equip('EQUIP')
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / 'hands.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    actor = next(o for o in c.scene.objects if o.get('DE asset') == 'P01')
    axe = eq.held(actor)['R']
    at_socket(actor, axe, 'R')
    select(actor)
    equip('DROP')
de.unregister()
print(f'Validated {count} hands, all 119 items, animation, IK/FK, swapping and save/reload.')
