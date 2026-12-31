"""Fit the existing foot widgets to each skin, without changing its rig."""
from math import atan2, cos, sin
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector


def _stock(bone, ik):
    """Recognize the original ankle-relative offsets. Respect manual edits."""
    if not bone or bone.custom_shape_transform or bone.use_custom_shape_bone_size:
        return False
    name = 'Sole' if ik else 'Ankle'
    if not bone.custom_shape or bone.custom_shape.name.split('.')[0] != 'WGT  /  ' + name:
        return False
    size = Vector((.083, .15, .088) if ik else (.082, .142, .09))
    scale = bone.custom_shape_scale_xyz
    unit = scale.z / size.z
    offset = ((0., -.073*unit, max(.012*unit - bone.bone.head_local.z, -.126*unit))
              if ik else (0., -.06*unit, -.045*unit))
    axes = bone.bone.matrix_local.to_3x3()
    rotation = axes @ bone.custom_shape_rotation_euler.to_matrix()
    return ((scale - size*unit).length < .00001 and
            (axes @ bone.custom_shape_translation - Vector(offset)).length < .00001 and
            all((row - expected).length < .0001 for row, expected in zip(rotation, Matrix.Identity(3))))


def _width(y):
    # Half-width of the existing Sole outline, from the toes to the heel.
    outline = [(-1., .65), (-.69, 1.), (.1, .94), (.86, .73), (1., .48)]
    for (a, x), (b, end) in zip(outline, outline[1:]):
        if y <= b:
            return x + (end-x) * (y-a) / (b-a)
    return .48


def _footprint(points):
    # Use this foot's own bottom. Some creatures stand on their hands,
    # and P96 has one raised foot. Exclude the tall upper hock on P36.
    z = min(v.z for v in points)
    height = max(v.z for v in points) - z
    base = [v for v in points if v.z <= z + max(.065, min(.17, height*.63))]
    if len(base) < 4:
        base = points
    front = min(v.y for v in base)
    length = max(v.y for v in base) - front

    def middle(band):
        xs = [v.x for v in band]
        return (min(xs) + max(xs)) * .5

    # Feet point toward -Y in the source rig, often splayed outwards.
    toe = middle(v for v in base if v.y <= front + .30*length)
    heel = middle(v for v in base if v.y >= front + .70*length)
    yaw = atan2(toe-heel, .8*length)
    side = Vector((cos(yaw), sin(yaw), 0.))
    back = Vector((-sin(yaw), cos(yaw), 0.))
    x, y = ([v.dot(axis) for v in base] for axis in (side, back))
    center = side * ((max(x)+min(x))*.5) + back * ((max(y)+min(y))*.5)
    half_length = (max(y)-min(y))*.5
    margin = max(.012, min(.022, half_length*.11))
    depth = half_length + margin
    width = max((abs(side.dot(v-center)) + margin*.8) / _width(back.dot(v-center)/depth)
                for v in base)
    # A broad heel on a narrow stance can make the two handles intersect.
    if min(abs(v.x) for v in base) < .07:
        width = min(width, (max(x)-min(x))*.5 + margin*1.5)
    return center, max(.059, width), depth, yaw, z, height


def fit(rig):
    if (rig.type != 'ARMATURE' or not rig.is_editable or rig.mode == 'EDIT' or
            not rig.pose or rig.get('Asset ID') in ('P91', 'P92')):
        return
    skin = rig.get('DE skin')
    if not skin or skin.parent != rig or skin.type != 'MESH':
        return
    bones = rig.pose.bones
    root = bones.get('Root')
    if not root:
        return
    for side in 'LR':
        if 'IK Leg.' + side not in root:
            continue
        widgets = [(bones.get(name + side), ik) for name, ik in (('IK.Foot.', True), ('Foot.', False))]
        widgets = [(p, ik) for p, ik in widgets if _stock(p, ik)]
        if not widgets:
            continue
        indices = {g.index for g in skin.vertex_groups if g.name in ('Foot.'+side, 'Toe.'+side)}
        points = [v.co for v in skin.data.vertices
                  if any(g.group in indices and g.weight > 0 for g in v.groups)]
        if len(points) < 3:
            continue
        center, width, depth, yaw, floor, height = _footprint(points)
        for p, ik in widgets:
            # Convert from the rest mesh to the control's own axes. Never
            # sample a posed transform or move the IK target or FK pivot.
            inverse = p.bone.matrix_local.inverted_safe()
            center.z = floor + (max(.004, min(.009, depth*.035)) if ik else min(.10, height*.43))
            p.custom_shape_translation = inverse @ center
            p.custom_shape_rotation_euler = (inverse.to_3x3() @ Matrix.Rotation(yaw, 3, 'Z')).to_euler()
            factor = 1. if ik else .97
            p.custom_shape_scale_xyz = (width*factor, depth*factor, min(.125, max(.065, height*.72)))


@persistent
def refresh(_dummy=None):
    for rig in bpy.data.objects:
        if rig.type == 'ARMATURE' and rig.get('DE skin'):
            fit(rig)


def register():
    bpy.app.handlers.load_post.append(refresh)
    if not bpy.app.background:
        bpy.app.timers.register(refresh, first_interval=.1)


def unregister():
    if bpy.app.timers.is_registered(refresh):
        bpy.app.timers.unregister(refresh)
    if refresh in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(refresh)
