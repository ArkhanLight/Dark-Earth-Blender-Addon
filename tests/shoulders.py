"""Regression checks for the pose handles. Run in a background Blender."""
import sys
from pathlib import Path
import bpy
from mathutils import Vector

assert bpy.app.background
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import dark_earth as de
de.register()
c = bpy.context
count = 0
for key in de.find_assets('C', 'All', ''):
    rig = de.append_asset(c, key, (0,0,0))
    skin = rig['DE skin']
    bones = rig.pose.bones
    if key in {'P91','P92'} or de.GROUPS[key]=='Animals':
        assert 'MCH.Clavicle.L' not in bones
    else:
        count += 1
        groups = skin.vertex_groups
        protected = {g.index for g in groups if g.name in ('Head','Neck')}
        caps = {g.index for g in groups if g.name.startswith('MCH.Clavicle')}
        keep = []
        assert len(caps)==2,key
        for v in skin.data.vertices:
            ids = {g.group for g in v.groups if g.weight > 0}
            if ids & protected:
                assert not ids & caps
                keep.append(v.index)
            if ids & caps:
                assert abs(sum(g.weight for g in v.groups)-1) < .0001
        def points():
            mesh = skin.evaluated_get(c.evaluated_depsgraph_get()).data
            return [mesh.vertices[v].co.copy() for v in keep]
        neutral = points()
        for side, sign in (('L',1),('R',-1)):
            control = bones['Shoulder.'+side]
            socket = bones['MCH.Clavicle.'+side]
            arm = bones['UpperArm.'+side]
            assert arm.parent == socket and socket.bone.hide
            assert socket.hide and socket.bone.hide_select and not socket.select
            assert 'Bend guides' in socket.bone.collections
            assert not any(control.lock_location)
            assert all(t.is_valid for t in socket.constraints)
            assert (arm.head-arm.bone.head_local).length<.0002,(key,side)
            start = arm.head.copy()
            for move in [Vector((0,-1,0)),Vector((0,1,0)),Vector((0,0,1)),Vector((0,0,-1))]:
                step = control.bone.length*.16
                control.location = (move.y * (-sign) * step,0,move.z * step)
                rig.update_tag()
                c.view_layer.update()
                assert (arm.head-start).dot(move) > .72*step,(key,side,move,arm.head,start)
                assert abs((socket.head-socket.tail).length-socket.bone.length)<.0001
                assert (socket.head-socket.bone.head_local).length < step*.25
                assert all((p-q).length<.00005 for p,q in zip(neutral,points())),(key,side)
            control.location=(0,.06*control.bone.length,0)
            rig.update_tag()
            c.view_layer.update()
            assert (arm.head-start).x*sign > .05*control.bone.length
            assert abs((socket.head-socket.tail).length-socket.bone.length)<.0001
            control.location=(0,0,0)
            control.rotation_euler=(.2,.1,.15)
            rig.update_tag()
            c.view_layer.update()
            assert (arm.head-start).length>step*.65
            assert all((p-q).length<.00005 for p,q in zip(neutral,points())),key
            control.rotation_euler=(0,0,0)
        rig.update_tag()
        c.view_layer.update()
        assert all(fc.driver.is_valid for fc in rig.animation_data.drivers),key
        if key == 'P02':
            c.view_layer.objects.active = rig
            rig.select_set(True)
            bpy.ops.object.mode_set(mode='POSE')
            for reveal in (False, True):
                if reveal:
                    bpy.ops.pose.reveal(select=False)
                visible = {p.name for p in c.visible_pose_bones}
                assert not any(n.startswith('MCH.Clavicle.') for n in visible)
                assert {'Shoulder.L','Shoulder.R'} <= visible
            bpy.ops.object.mode_set(mode='OBJECT')
    bpy.data.objects.remove(skin,do_unlink=True)
    bpy.data.objects.remove(rig,do_unlink=True)
assert count == 96
print('Validated both shoulders, neutral alignment, arcs and neck isolation on',count,'rigs')
de.unregister()
