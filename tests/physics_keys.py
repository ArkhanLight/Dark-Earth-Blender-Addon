"""Compare keyed physics with the same settings applied by hand in Blender."""
from pathlib import Path
import tempfile
import sys
import bpy

assert bpy.app.background
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import follow, contact

de.register()
c = bpy.context
s = c.scene


def snapshot(rig):
    c.view_layer.update()
    mesh = rig['DE skin'].evaluated_get(c.evaluated_depsgraph_get()).data
    return [v.co.copy() for v in mesh.vertices]


def near(a, b):
    error = max((x-y).length for x, y in zip(a, b))
    assert error < .00002, (s.frame_current, error)


def setup(key):
    r = de.append_asset(c, key, (0, 0, 0))
    if key == 'P02':
        row = next(row for row in de.mo.CLIPS if row[0] == key and row[1] == 'p02ata02')
        de.mo.apply(r, s, row)
    else:
        r.pose.bones['Root']['IK Tail'] = 0.
        for f, x in ((1, 0.), (9, .3), (18, 0.)):
            r.location.x = x
            r.keyframe_insert(data_path='location', frame=f)
    return r


settings = ('de_follow_strength', 'de_clothing_strength', 'de_hair_collision', 'de_clothing_collision')
cases = ((1, (0., 75., False, True)), (5, (100., 0., True, False)),
         (10, (30., 100., True, True)), (15, (0., 0., False, False)))
for key in ('P02', 'P92'):
    rig, reference = setup(key), setup(key)
    fields = settings if key == 'P02' else settings[:1]
    for f, values in cases:
        s.frame_set(f)
        for field, value in zip(fields, values):
            assert rig.bl_rna.properties[field].is_animatable
            setattr(rig, field, value)
            assert rig.keyframe_insert(data_path=field, frame=f)
    curves = follow._channels(rig)
    assert all(field in curves for field in fields)
    saved = {}
    for frame in (1, 3, 5, 6, 8, 10, 12, 15, 5, 1, 10, 6, 15):
        s.frame_set(frame)
        values = {attr:curves[attr][0].evaluate(frame) for attr in fields}
        for field, value in values.items():
            assert abs(getattr(rig, field)-value) < .001, (field, frame, value)
            setattr(reference, field, bool(value) if field.endswith('collision') else value)
        pose = snapshot(rig)
        near(pose, snapshot(reference))
        if key == 'P02':
            mods = {m.node_group[contact.TAG]:m for m in rig['DE skin'].modifiers if m.type == 'NODES'}
            assert len(mods) == 2
            for kind in ('Hair', 'Clothing'):
                assert mods[kind].show_render == mods[kind].show_viewport == bool(values['de_'+kind.lower()+'_collision'])
        if frame in saved:
            near(pose, saved[frame])
        saved[frame] = pose
    with tempfile.TemporaryDirectory() as tmp:
        name = rig.name
        path = str(Path(tmp) / 'physics.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        rig = bpy.data.objects[name]
        s = c.scene
        for f in reversed(saved):
            s.frame_set(f)
            near(snapshot(rig), saved[f])
    print(key, 'keyed response, collision, nonsequential frames and reload verified.')
de.unregister()
