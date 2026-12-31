"""Native clavicle arcs for the shoulder handles on studio rigs."""
import bpy
from bpy.app.handlers import persistent
from math import radians


def available(rig):
    if (not rig.get('DE skin') or rig.library or rig.data.library or
            rig.hide_select or rig.data.users > 1 or rig['DE skin'].data.users > 1):
        return False
    bones = rig.pose.bones
    return all('Shoulder.' + side in bones and 'MCH.Clavicle.' + side not in bones
               for side in 'LR')


def _settle_collar(rig, skin):
    # The game's neck and head own separate polygons. Keep the inner
    # collar still too, fading the original cap weights into the chest.
    groups = skin.vertex_groups
    chest = groups['Chest']
    protected = {g.index for g in groups if g.name in ('Neck', 'Head')}
    bones = rig.data.bones
    neck = bones['Neck'].head_local
    left, right = (bones['UpperArm.' + s].head_local for s in 'LR')
    half = abs(left.x - right.x) * .5
    center = (left.x + right.x) * .5
    for side in 'LR':
        group = groups['Shoulder.' + side]
        edits = []
        for v in skin.data.vertices:
            weights = {g.group:g.weight for g in v.groups if g.weight > 0}
            if group.index not in weights:
                continue
            weight = weights[group.index]
            if protected.intersection(weights):
                # Do not let a shoulder drive a head or neck vertex.
                edits.append((v.index, 0., weights.get(chest.index, 0.) + weight))
                continue
            x = abs(v.co.x - center) / half
            if x >= .75 or v.co.z < neck.z - .40 * half:
                continue
            t = max(0., (x - .52) / .23)
            keep = weight * t * t * (3 - 2 * t)
            edits.append((v.index, keep, weights.get(chest.index, 0.) + weight - keep))
        for index, keep, other in edits:
            if keep:
                group.add([index], keep, 'REPLACE')
            else:
                group.remove([index])
            chest.add([index], other, 'REPLACE')
        group.name = 'MCH.Clavicle.' + side


def _link(bone, control, kind, name):
    c = bone.constraints.new(kind)
    c.name = name
    c.target = bone.id_data
    c.subtarget = control.name
    c.owner_space = c.target_space = 'LOCAL'
    return c


def hide_helpers(rig):
    """Keep the internal joints out of both Pose Mode and Edit Mode."""
    if not rig.is_editable or not rig.data.is_editable or rig.mode == 'EDIT':
        return
    for side in 'LR':
        socket = rig.pose.bones.get('MCH.Clavicle.' + side)
        if not socket or 'Clavicle arc' not in socket.constraints:
            continue
        # In Blender 5.3 Bone.hide covers Edit Mode only. PoseBone.hide
        # covers the normal viewport, and the hidden collection also
        # keeps Reveal Hidden (Alt+H) from exposing this mechanism.
        if not socket.hide:
            socket.select = False
            socket.hide = True
        if not socket.bone.hide:
            socket.bone.hide = True
        if not socket.bone.hide_select:
            socket.bone.hide_select = True
        guides = rig.data.collections.get('Bend guides')
        if guides is None:
            guides = rig.data.collections.new('Bend guides')
            guides.is_visible = False
        if guides.name not in socket.bone.collections:
            guides.assign(socket.bone)


@persistent
def refresh_helpers(_dummy=None):
    # Also cover rigs saved with the original shoulder preview.
    for rig in bpy.data.objects:
        if (rig.type == 'ARMATURE' and rig.get('DE skin') and rig.pose and
                'MCH.Clavicle.L' in rig.pose.bones):
            hide_helpers(rig)


def register():
    bpy.app.handlers.load_post.append(refresh_helpers)
    if not bpy.app.background:
        # bpy.data is restricted during registration.
        bpy.app.timers.register(refresh_helpers, first_interval=.1)


def unregister():
    if bpy.app.timers.is_registered(refresh_helpers):
        bpy.app.timers.unregister(refresh_helpers)
    if refresh_helpers in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(refresh_helpers)


def _connect(rig, side):
    control = rig.pose.bones['Shoulder.' + side]
    socket = rig.pose.bones['MCH.Clavicle.' + side]
    control.lock_location = (False, False, False)
    control.lock_rotation = (False, False, False)
    control.rotation_mode = 'XYZ'
    # Local X points forward on the left and backward on the right.
    # Local Y allows a small shift of the whole shoulder, without scaling.
    length = control.bone.length
    slide = control.constraints['Shrug']
    slide.name = 'Reach and shrug'
    slide.use_min_x = slide.use_max_x = True
    slide.use_min_y = slide.use_max_y = True
    slide.min_y, slide.max_y = -.10 * length, .085 * length
    slide.min_x, slide.max_x = ((-.30 * length, .46 * length) if side == 'L' else
                                (-.46 * length, .30 * length))
    slide.min_z, slide.max_z = -.25 * length, .48 * length
    turn = control.constraints['Collarbone tilt and reach']
    turn.use_limit_y = True
    turn.min_y, turn.max_y = radians(-12), radians(12)
    turn.min_x, turn.max_x = radians(-16), radians(26)
    turn.min_z, turn.max_z = radians(-26), radians(26)

    # The sternum end glides a little while the arm socket travels on
    # an arc. A separate local-space joint avoids self-referential drivers.
    glide = _link(socket, control, 'COPY_LOCATION', 'Inner clavicle')
    glide.use_y = False
    glide.influence = .18
    lateral = _link(socket, control, 'COPY_LOCATION', 'Lateral glide')
    lateral.use_x = lateral.use_z = False
    lateral.use_offset = True
    sweep = _link(socket, control, 'TRANSFORM', 'Clavicle arc')
    sweep.map_from = 'LOCATION'
    sweep.map_to = 'ROTATION'
    sweep.map_to_x_from = 'Z'
    sweep.map_to_z_from = 'X'
    sweep.from_min_x = sweep.from_min_z = -.5 * length
    sweep.from_max_x = sweep.from_max_z = .5 * length
    sweep.to_min_x_rot, sweep.to_max_x_rot = -.42, .42
    sweep.to_min_z_rot, sweep.to_max_z_rot = .42, -.42
    _link(socket, control, 'COPY_ROTATION', 'Manual tilt and roll').mix_mode = 'AFTER'
    cap = socket.constraints.new('LIMIT_ROTATION')
    cap.name = 'Clavicle range'
    cap.owner_space = 'LOCAL'
    cap.use_limit_x = cap.use_limit_y = cap.use_limit_z = True
    cap.min_x, cap.max_x = radians(-18), radians(32)
    cap.min_y, cap.max_y = radians(-14), radians(14)
    cap.min_z, cap.max_z = radians(-30), radians(30)


def setup(context, rig):
    if not available(rig):
        return
    skin = rig['DE skin']
    if (context.mode != 'OBJECT' or not rig.is_editable or not skin.is_editable or
            not rig.visible_get() or not skin.data.is_editable):
        return
    for side in 'LR':
        name = 'Shoulder.' + side
        p = rig.pose.bones[name]
        if (name not in skin.vertex_groups or 'Shrug' not in p.constraints or
                'Collarbone tilt and reach' not in p.constraints):
            return
    layer = context.view_layer
    old = layer.objects.active
    selected = rig.select_get()
    layer.objects.active = rig
    rig.select_set(True)
    try:
        # Keep other selected armatures out of multi-object edit mode.
        with context.temp_override(object=rig, active_object=rig,
                                   selected_objects=[rig], selected_editable_objects=[rig]):
            if not bpy.ops.object.mode_set.poll():
                return
            bpy.ops.object.mode_set(mode='EDIT')
            try:
                bones = rig.data.edit_bones
                for side in 'LR':
                    control = bones['Shoulder.' + side]
                    children = list(control.children)
                    socket = bones.new('MCH.Clavicle.' + side)
                    socket.head, socket.tail, socket.roll = control.head, control.tail, control.roll
                    socket.parent = control.parent
                    control.use_deform = False
                    socket.use_deform = True
                    for child in children:
                        child.parent = socket
            finally:
                bpy.ops.object.mode_set(mode='OBJECT')
    finally:
        rig.select_set(selected)
        layer.objects.active = old
    _settle_collar(rig, skin)
    for side in 'LR':
        _connect(rig, side)
    hide_helpers(rig)
    rig.update_tag()
    layer.update()
