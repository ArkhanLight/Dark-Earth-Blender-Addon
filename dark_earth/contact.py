"""One-way body contact for the cast's jointed hair and garments.

Run on the posed mesh in Geometry Nodes so viewport edits, IK, NLA and
renders see the same surface. Probe a subdivided copy, never the material
or topology of the visible mesh. Each strip pivots as a unit at its root.
"""
from math import radians
import bpy
from mathutils import Vector

TAG = 'DE body contact'
SOLVER = 'Contact solver 1'
HAIR_SOLVER = 'Hair contact 2'
# A small inward rest angle closes the authored gap behind these collars.
# Only the collision modifier receives this adjustment.
SETTLE = {'P00':2., 'P01':9., 'P02':11.}
TORSO = ('Pelvis', 'Spine.01', 'Spine.02', 'Chest')
UPPER = TORSO + ('Neck', 'Head', 'Shoulder.L', 'Shoulder.R',
                 'MCH.Clavicle.L', 'MCH.Clavicle.R', 'UpperArm.L', 'UpperArm.R')
LOWER = TORSO + ('Thigh.L', 'Thigh.R', 'Shin.L', 'Shin.R')


class _Graph:
    """Small socket helpers for the two native node trees below."""
    def __init__(self, tree, inputs):
        self.tree = tree
        self.columns = {}
        for name, kind in inputs:
            tree.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocket' + kind)
        tree.interface.new_socket(name='Mesh', in_out='OUTPUT', socket_type='NodeSocketGeometry')
        self.inputs = self.node('NodeGroupInput').outputs

    def node(self, kind, args=None, **settings):
        node = self.tree.nodes.new(kind)
        for key, value in settings.items():
            setattr(node, key, value)
        x = 0
        for key, value in (args or {}).items():
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, node.inputs[key])
                x = max(x, value.node.location.x + 230)
            else:
                node.inputs[key].default_value = value
        node.location = (x, self.columns.get(x, 0))
        node.hide = kind in ('ShaderNodeMath', 'ShaderNodeVectorMath')
        self.columns[x] = node.location.y - (85 if node.hide else 390)
        return node

    def math(self, op, a, b):
        return self.node('ShaderNodeMath', {0:a, 1:b}, operation=op).outputs[0]

    def vector(self, op, a, b=None):
        args = {0:a}
        if b is not None:
            args['Scale' if op == 'SCALE' else 1] = b
        n = self.node('ShaderNodeVectorMath', args, operation=op)
        return n.outputs['Value' if op == 'DOT_PRODUCT' else 'Vector']

    def mask(self, names):
        # Vertex groups become point-domain attributes after skinning.
        fields = [self.node('GeometryNodeInputNamedAttribute', {'Name':name},
                            data_type='FLOAT').outputs['Attribute'] for name in names]
        while len(fields) > 1:
            fields = [self.math('MAXIMUM', a, b) for a,b in zip(fields[::2], fields[1::2])] + (
                      fields[-1:] if len(fields) % 2 else [])
        return fields[0]

    def separate(self, mesh, mask):
        return self.node('GeometryNodeSeparateGeometry', {'Geometry':mesh, 'Selection':mask},
                         domain='POINT').outputs['Selection']

    def finish(self, mesh):
        self.node('NodeGroupOutput', {'Mesh':mesh})


def _hair_angle(g, body, samples, pos, pivot, out, down, limit):
    """Estimate a rigid swing, then measure again along the rotated arc."""
    axis = g.vector('CROSS_PRODUCT', down, out)

    def correction(point):
        origin = g.vector('ADD', point, g.vector('SCALE', out, .85))
        ray = g.node('GeometryNodeRaycast', {'Target Geometry':body, 'Source Position':origin,
                     'Ray Direction':g.vector('SCALE', out, -1.), 'Ray Length':1.})
        depth = g.math('SUBTRACT', .853, ray.outputs['Hit Distance'])
        offset = g.vector('SUBTRACT', point, pivot)
        reach = g.vector('DOT_PRODUCT', offset, down)
        inward = g.vector('DOT_PRODUCT', offset, g.vector('SCALE', out, -1.))
        span = g.math('MAXIMUM', reach, g.math('SUBTRACT', inward, .045))
        # The hair tie is embedded in the head. Allow overlap near that seam
        # so a few millimetres at its root cannot lever a long braid outward.
        seam = g.node('ShaderNodeMapRange', {'Value':span, 'From Min':.032, 'From Max':.076,
                      'To Min':.18, 'To Max':0.}, interpolation_type='SMOOTHERSTEP').outputs[0]
        angle = g.math('ARCTAN2', g.math('SUBTRACT', depth, seam), g.math('MAXIMUM', reach, .065))
        return g.node('GeometryNodeAttributeStatistic', {'Geometry':samples,
                      'Selection':ray.outputs['Is Hit'], 'Attribute':angle}, domain='POINT').outputs['Max']

    first = g.math('MINIMUM', limit, g.math('MAXIMUM', 0., correction(pos)))
    trial = g.node('ShaderNodeVectorRotate', {'Vector':pos, 'Center':pivot, 'Axis':axis,
                   'Angle':first}, rotation_type='AXIS_ANGLE').outputs[0]
    # The second pass is signed. Undo excess lift when the first probe
    # struck a shoulder that the hair has already cleared.
    refined = g.math('ADD', first, g.math('MULTIPLY', .55, correction(trial)))
    # Keep a final safety margin on the inward side of a fast swing.
    refined = g.math('MINIMUM', limit, g.math('MAXIMUM', 0., refined))
    check = g.node('ShaderNodeVectorRotate', {'Vector':pos, 'Center':pivot, 'Axis':axis,
                   'Angle':refined}, rotation_type='AXIS_ANGLE').outputs[0]
    safe = g.math('ADD', refined, g.math('MAXIMUM', 0., correction(check)))
    return g.math('MINIMUM', limit, g.math('MAXIMUM', 0., safe))


def _cloth_angle(g, body, samples, pos, pivot, out, down, limit):
    # Probe from the intended side of the character. A nearest-surface
    # query alone can put a fast-moving strip on the far side of the body.
    origin = g.vector('ADD', pos, g.vector('SCALE', out, .85))
    ray = g.node('GeometryNodeRaycast', {'Target Geometry':body, 'Source Position':origin,
                 'Ray Direction':g.vector('SCALE', out, -1.), 'Ray Length':.856})
    depth = g.math('SUBTRACT', .856, ray.outputs['Hit Distance'])
    reach = g.vector('DOT_PRODUCT', g.vector('SUBTRACT', pos, pivot), down)
    # Fade out the response at the sewn-in edge. The original meshes
    # overlap here even at rest. A hard threshold would pop on a head turn.
    # A strip driven almost horizontal by a fast swing still needs contact.
    # Use its inward extent too, excluding the width of the anchored end.
    inward = g.vector('DOT_PRODUCT', g.vector('SUBTRACT', pivot, pos), out)
    span = g.math('MAXIMUM', reach, g.math('MINIMUM', g.math('SUBTRACT', inward, .055),
                                          g.math('ADD', reach, .09)))
    weight = g.node('ShaderNodeMapRange', {'Value':span, 'From Min':.025, 'From Max':.056,
                    'To Min':0., 'To Max':1.}, interpolation_type='SMOOTHERSTEP').outputs[0]
    turn = g.math('MULTIPLY', weight, g.math('ARCTAN2', depth, g.math('MAXIMUM', reach, .075)))
    peak = g.node('GeometryNodeAttributeStatistic', {'Geometry':samples, 'Selection':ray.outputs['Is Hit'],
                  'Attribute':turn}, domain='POINT').outputs['Max']
    # A high kick moves the knee up as well as forward. The probe only
    # measures forward travel, so give steep contacts a little more lift.
    steep = g.math('MAXIMUM', 0., g.math('SUBTRACT', peak, radians(45)))
    peak = g.math('ADD', peak, g.math('MULTIPLY', .58, steep))
    return g.math('MINIMUM', limit, g.math('MAXIMUM', 0., peak))


def _solver(clothing):
    tag = SOLVER if clothing else HAIR_SOLVER
    for tree in bpy.data.node_groups:
        if tree.get(TAG) == tag and not tree.library:
            return tree
    tree = bpy.data.node_groups.new('DE · Body contact' if clothing else 'DE · Hair contact', 'GeometryNodeTree')
    tree[TAG] = tag
    g = _Graph(tree, [('Mesh','Geometry'), ('Body','Geometry'), ('Strip','Bool'),
                      ('Pivot','Vector'), ('Outward','Vector'), ('Down','Vector'),
                      ('Limit','Float')])
    mesh, body, strip, pivot, out, down, limit = list(g.inputs)[:7]
    pos = g.node('GeometryNodeInputPosition').outputs[0]
    # The panels can have as few as five vertices. Include interior samples
    # to catch a moving knee or shoulder between their outer corners.
    patch = g.separate(mesh, strip)
    samples = g.node('GeometryNodeSubdivideMesh', {'Mesh':patch, 'Level':3}).outputs[0]
    solve = _cloth_angle if clothing else _hair_angle
    angle = solve(g, body, samples, pos, pivot, out, down, limit)
    axis = g.vector('CROSS_PRODUCT', down, out)
    rotated = g.node('ShaderNodeVectorRotate', {'Vector':pos, 'Center':pivot, 'Axis':axis,
                     'Angle':angle}, rotation_type='AXIS_ANGLE').outputs[0]
    g.finish(g.node('GeometryNodeSetPosition', {'Geometry':mesh, 'Selection':strip,
                    'Position':rotated}).outputs[0])
    return tree


def _strips(bones):
    for root in bones:
        if root.parent in bones:
            continue
        yield root, [p.name for p in bones if p == root or root in p.parent_recursive]


def _orientation(root, clothing):
    """Choose the outside of each piece in its supporting bone's rest frame."""
    base = root.parent
    if not clothing:
        # Kalhi's two short locks sit on either side of her face.
        if root.id_data.get('Asset ID') in ('P12','P13') and root.name in ('Accessory.2','Accessory.3'):
            return (1 if root.bone.head_local.x > 0 else -1, 0, 0), 35
        return (0,1,0), 70
    if base.name.startswith('Forearm.'):
        return (1 if base.name.endswith('.L') else -1, 0, 0), 18
    front = root.bone.head_local.y < base.bone.head_local.y
    return (0,-1 if front else 1,0), 96 if base.name in ('Spine.01', 'Pelvis') else 65


def _build(tree, skin, bones, clothing):
    tree.is_modifier = True
    g = _Graph(tree, [('Mesh','Geometry'), ('Armature','Object')])
    armature = tree.interface.items_tree['Armature']
    armature.hide_in_modifier = True
    mesh = g.inputs['Mesh']
    names = [name for name in (LOWER if clothing else UPPER) if name in skin.vertex_groups]
    body = g.separate(mesh, g.mask(names))
    solver = _solver(clothing)
    poses = {}

    def pose(bone):
        if bone.name not in poses:
            poses[bone.name] = g.node('GeometryNodeBoneInfo',
                {'Armature':g.inputs['Armature'], 'Bone Name':bone.name},
                transform_space='RELATIVE').outputs['Pose']
        return poses[bone.name]

    for root, group in _strips(bones):
        # P15's lower robes replace the shins, with no underlying skin.
        # Deflecting them from their own knee would separate the leg.
        if root.parent.name.startswith('Shin.'):
            continue
        pivot = g.node('FunctionNodeTransformPoint', {'Transform':pose(root)}).outputs[0]
        parent = root.parent
        basis = parent.bone.matrix_local.to_3x3().transposed()
        outward, cap = _orientation(root, clothing)
        along = (0,0,-1)
        if not clothing and root.id_data.get('Asset ID') in ('P06','P30'):
            # The plumes extend backwards over the skull. Deflect up.
            outward, along, cap = (0,0,1), (0,1,0), 35

        def direction(axis):
            v = g.node('FunctionNodeTransformDirection', {'Direction':basis @ Vector(axis),
                        'Transform':pose(parent)}).outputs[0]
            return g.vector('NORMALIZE', v)

        out, down = direction(outward), direction(along)
        settle = SETTLE.get(root.id_data.get('Asset ID')) if not clothing else None
        if settle:
            axis = g.vector('CROSS_PRODUCT', down, out)
            # Keep the contact probe level with the torso as Arkhan tilts
            # his head. Follow head yaw so the ponytail can sweep sideways.
            chest = root.id_data.pose.bones['Chest']
            vertical = chest.bone.matrix_local.to_3x3().transposed() @ Vector((0,0,-1))
            down = g.node('FunctionNodeTransformDirection', {'Direction':vertical,
                          'Transform':pose(chest)}).outputs[0]
            down = g.vector('NORMALIZE', down)
            lateral = g.vector('CROSS_PRODUCT', down, out)
            out = g.vector('NORMALIZE', g.vector('CROSS_PRODUCT', lateral, down))
            pos = g.node('GeometryNodeInputPosition').outputs[0]
            settled = g.node('ShaderNodeVectorRotate', {'Vector':pos, 'Center':pivot, 'Axis':axis,
                             'Angle':-radians(settle)}, rotation_type='AXIS_ANGLE').outputs[0]
            mesh = g.node('GeometryNodeSetPosition', {'Geometry':mesh, 'Selection':g.mask(group),
                          'Position':settled}).outputs[0]
        mesh = g.node('GeometryNodeGroup', {'Mesh':mesh, 'Body':body, 'Strip':g.mask(group),
                      'Pivot':pivot, 'Outward':out, 'Down':down,
                      'Limit':radians(cap)}, node_tree=solver, label=root.name).outputs[0]
    g.finish(mesh)
    return armature.identifier


def sync(rig, bones, clothing, active, animated=False):
    skin = rig.get('DE skin')
    if not skin or not skin.is_editable:
        return
    kind = 'Clothing' if clothing else 'Hair'
    mod = next((m for m in skin.modifiers if m.type == 'NODES' and m.node_group
                and m.node_group.get(TAG) == kind), None)
    stale = mod and not clothing and mod.node_group.get('solver') != HAIR_SOLVER
    # Keep one node tree while scrubbing. Rebuilding the graph on every
    # switch can stall playback and change the order of the two modifiers.
    if (not active and not animated) or not bones or stale:
        if mod:
            tree = mod.node_group
            skin.modifiers.remove(mod)
            if tree.users == 0:
                bpy.data.node_groups.remove(tree)
            mod = None
        if (not active and not animated) or not bones:
            return
    if mod:
        if mod.show_viewport != active:
            mod.show_viewport = active
        if mod.show_render != active:
            mod.show_render = active
        return
    name = 'DE · ' + kind + ' collision'
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree[TAG] = kind
    tree['solver'] = SOLVER if clothing else HAIR_SOLVER
    try:
        socket = _build(tree, skin, bones, clothing)
        mod = skin.modifiers.new(name, 'NODES')
        mod.node_group = tree
        getattr(mod.properties.inputs, socket).value = rig
        mod.show_expanded = False
        mod.show_viewport = mod.show_render = active
        skin.update_tag()
    except Exception:
        if mod:
            skin.modifiers.remove(mod)
        bpy.data.node_groups.remove(tree)
        raise
