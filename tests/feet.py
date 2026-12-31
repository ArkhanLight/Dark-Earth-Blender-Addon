"""Check the real display shapes in an isolated Blender with a built library."""
from pathlib import Path
import sys
import bpy
from mathutils import Matrix

assert bpy.app.background
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import feet
de.register()
c = bpy.context


def outline(p):
    assert not p.custom_shape_transform and not p.use_custom_shape_bone_size
    t = p.matrix @ Matrix.LocRotScale(p.custom_shape_translation, p.custom_shape_rotation_euler,
                                     p.custom_shape_scale_xyz)
    return [t @ v.co for v in p.custom_shape.data.vertices]


def mesh(skin):
    c.view_layer.update()
    obj = skin.evaluated_get(c.evaluated_depsgraph_get())
    return [v.co.copy() for v in obj.data.vertices]


def settings(rig):
    return {p.name:(tuple(p.custom_shape_translation), tuple(p.custom_shape_rotation_euler),
                    tuple(p.custom_shape_scale_xyz)) for p in rig.pose.bones}


tested = total = 0
for key in de.find_assets('C', 'All', ''):
    rig = de.append_asset(c,key,(2,1,0))
    skin = rig['DE skin']
    bones = rig.pose.bones
    saved = settings(rig)
    feet.fit(rig)
    assert saved == settings(rig)
    sides = [s for s in 'LR' if 'IK Leg.'+s in bones['Root']]
    if key in ('P91','P92'):
        if key=='P91':
            assert 'Coil' in bones['IK.Foot.R'].custom_shape.name
        else:
            assert feet._stock(bones['IK.Foot.L'], True)
        sides = []
    tested += bool(sides)
    total += len(sides)
    for side in sides:
        group = skin.vertex_groups['Foot.'+side].index
        vs = [v.co for v in skin.data.vertices
              if any(g.group==group and g.weight > 0 for g in v.groups)]
        ik = bones['IK.Foot.'+side]
        fk = bones['Foot.'+side]
        sole = outline(ik)
        ankle = outline(fk)
        floor = min(v.z for v in vs)
        assert not feet._stock(ik,True) and not feet._stock(fk,False)
        assert .003 < min(v.z for v in sole)-floor < .010, (key,side)
        assert floor < min(v.z for v in ankle) < max(v.z for v in vs)
        # Toe pointer extends past the front of the foot and faces forwards.
        assert sole[11].y < min(v.y for v in vs), (key,side)
        tip = min(vs,key=lambda v:v.z)
        assert min(v.x for v in sole) < tip.x < max(v.x for v in sole), (key,side)
    if len(sides)==2:
        for name in ('Foot.', 'IK.Foot.'):
            left,right = [outline(bones[name+s]) for s in sides]
            assert min(v.x for v in left) > max(v.x for v in right)+.004, (key,name)
    if key == 'P36':
        c.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode='POSE')
        goal = bones['IK.Foot.L']
        start = mesh(skin)
        old = outline(goal)
        goal.location.x += .03
        rig.update_tag()
        moved = mesh(skin)
        assert max((a-b).length for a,b in zip(start,moved)) > .02
        assert (outline(goal)[0]-old[0]).length > .02
        for ik in (False,True):
            assert 'FINISHED' in bpy.ops.de_cast.limb_mode(limb='Leg.L',ik=ik)
            assert max((a-b).length for a,b in zip(moved,mesh(skin))) < .0005
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.data.objects.remove(skin,do_unlink=True)
    bpy.data.objects.remove(rig,do_unlink=True)

assert (tested,total) == (95,189), (tested,total)
de.unregister()
assert feet.refresh not in bpy.app.handlers.load_post
print('Verified',total,'individual IK sole and FK ankle pairs on',tested,'rigs, plus P36 movement and matching.')
