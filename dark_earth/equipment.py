"""Fit existing item objects to the cast with native Blender bone parenting."""
import textwrap

import bpy
from bpy.props import EnumProperty
from mathutils import Quaternion, Matrix, Vector
from mathutils.bvhtree import BVHTree

from .item_frames import FITS, IDENTITY, source_to_item

SIDES = ('L', 'R')
MARK = 'DE equipped'
RELEASED = 'DE last released '


def game_pivot(item):
    """The unmodified game marker, in source coordinates, for inspection."""
    if 'DE game pivot' in item:
        return Vector(item['DE game pivot'])
    return Vector(FITS[item['DE asset']]['marker'])


def pivot(item):
    contact = FITS[item['DE asset']].get('contact', (0, 0, 0))
    return source_to_item(item) @ Vector(contact)


def orientation(item, side):
    # Mirror the fitted prop around its contact in the character's rest
    # space, before wrist animation. A rotation alone cannot flip an
    # asymmetric item. Keep the reflection in the attachment, not the mesh.
    fit = FITS[item['DE asset']]
    grip = Quaternion(fit.get('R', IDENTITY)).normalized().to_matrix()
    if side == 'L' and 'palm' in fit:
        grip = Matrix.Diagonal((-1., 1., 1.)) @ grip
    return (grip @ source_to_item(item).to_3x3().transposed()).to_4x4()


def pickup_basis(item, before):
    # A left-hand release bakes the reflection into the free object's
    # scale. At pickup take only the size, so the new hand sets parity once.
    scale = Vector(tuple(abs(n) for n in before.to_scale()))
    return Matrix.LocRotScale(-(scale * pivot(item)), None, scale)


def is_item(obj):
    return obj.type == 'MESH' and obj.get('DE group') == 'I'


FOLLOW = 'DE Grip | '


def tracks(item):
    return [c for c in item.constraints if c.type == 'CHILD_OF' and
            c.name.startswith(FOLLOW) and c.subtarget.endswith(('.L', '.R'))]


def active_track(item):
    return next((c for c in tracks(item) if c.target and not c.mute and c.influence > .5), None)


def wearer(item):
    if (item.parent_type == 'BONE' and item.get(MARK) in SIDES and
            item.parent and item.parent.type == 'ARMATURE'):
        return item.parent
    track = active_track(item)
    if track:
        return track.target


def selection(context):
    """Resolve either selection order, coalescing a rig and its own skin."""
    actors = set()
    items = []
    for obj in context.selected_objects:
        if is_item(obj):
            items.append(obj)
            continue
        rig = obj.parent if obj.type == 'MESH' else obj
        if not (rig and rig.type == 'ARMATURE' and rig.get('DE skin') and
                (obj == rig or obj == rig['DE skin'])):
            return None, None
        actors.add(rig)
    if len(actors) > 1 or len(items) > 1:
        return None, None
    item = items[0] if items else None
    owner = wearer(item) if item else None
    actor = next(iter(actors), owner)
    if owner:
        return (owner, None) if owner == actor else (None, None)
    return actor, item


def held(actor, scene=None):
    # Timed props are independent objects. A released prop can be picked
    # up by another actor, so only count its currently active constraint.
    result = {}
    for obj in (scene or bpy.context.scene).objects:
        if not is_item(obj):
            continue
        if obj.parent == actor and wearer(obj):
            result[obj[MARK]] = obj
        elif obj.constraints:
            track = active_track(obj)
            if track and track.target == actor:
                result[track.subtarget[-1]] = obj
    return result


def _released_slot(obj, frame):
    """Choose one hand for an animated prop, including after a handoff."""
    links = {t.path_from_id('influence'): (t.target, t.subtarget[-1])
             for t in tracks(obj) if t.target}
    if not links:
        return None
    if len(links) == 1:
        return next(iter(links.values()))
    # Both hands can have tracks, but a released item belongs under the
    # last hand that held it. Before the first pickup, show its first hand.
    events = [(p.co.x, links[fc.data_path]) for fc in curves(obj) if fc.data_path in links
              for p in fc.keyframe_points if p.co.y > .5]
    if events:
        return min(events, key=lambda e: (e[0] > frame, abs(frame - e[0])))[1]
    return None


def released(actor, side, scene):
    """Keep the checkbox usable after release, without owning the prop."""
    obj = actor.get(RELEASED + side)
    if (isinstance(obj, bpy.types.Object) and scene.objects.get(obj.name) == obj
            and is_item(obj) and not obj.parent and not wearer(obj)
            and _released_slot(obj, scene.frame_current_final) in (None, (actor, side))):
        return obj
    # Also support an old animated file, or a seek before the first pickup.
    # Never choose arbitrarily between two different items for one hand.
    candidates = [o for o in scene.objects if o.constraints and is_item(o) and
                  not o.parent and not wearer(o) and
                  _released_slot(o, scene.frame_current_final) == (actor, side)]
    return candidates[0] if len(candidates) == 1 else None


def socket(actor, side):
    # Some meshes have vestigial hand bones (missing arms, fins, snake).
    hand = 'Hand.' + side
    skin = actor.get('DE skin')
    if not skin or hand not in skin.vertex_groups:
        return None
    bones = actor.pose.bones
    wrist = bones.get(hand)
    grip = bones.get('Grip.' + side)
    if wrist and grip and grip.parent == wrist:
        return grip
    return wrist


def close_gap(mesh, hand, at, item, side, limit):
    """Seat small props on an open palm once at equip time, in rest space."""
    ids = {v.index for v in hand}
    faces = [list(f.vertices) for f in mesh.polygons if all(i in ids for i in f.vertices)]
    if not faces or not item.data.polygons:
        return at
    palm = BVHTree.FromPolygons([v.co for v in mesh.vertices], faces)
    centre, rotation = pivot(item), orientation(item, side).to_3x3()
    points = [at + rotation @ (v.co - centre) for v in item.data.vertices]
    prop_faces = [list(f.vertices) for f in item.data.polygons]
    prop = BVHTree.FromPolygons(points, prop_faces)
    if palm.overlap(prop):
        return at
    # Check both directions. A thin shaft may have no vertices near the hand.
    shifts = [v.co - p for v in hand if (p := prop.find_nearest(v.co)[0]) is not None]
    shifts.extend(q - p for p in points if (q := palm.find_nearest(p)[0]) is not None)
    if not shifts:
        return at
    move = min(shifts, key=lambda v: v.length_squared)
    if 0 < move.length < limit:
        # A thin sheet can pass straight through a finger. Back off to the
        # contact point if adding a millimetre of overlap would miss again.
        seated = move + move.normalized() * .001
        if palm.overlap(BVHTree.FromPolygons([p + seated for p in points], prop_faces)):
            return at + seated
        return at + move
    return at


def anchor(actor, bone, side, item=None):
    """Map Blender's bone-tip parent frame to an unscaled palm frame."""
    rest = bone.bone
    at = rest.head_local
    fallback = bone.name.startswith('Hand.') or (rest.parent and rest.parent.length > .30)
    key = item.get('DE asset') if item is not None else None
    handheld = 'palm' in FITS.get(key, {})
    human = handheld and actor.get('DE category') == 'Humans'
    if fallback or handheld:
        mesh = actor['DE skin']
        group = mesh.vertex_groups['Hand.' + side].index
        hand = [v for v in mesh.data.vertices
                 if any(g.group == group and g.weight > .5 for g in v.groups)]
        verts = [v.co for v in hand]
        if not verts:
            at = rest.tail_local
        elif human:
            # Fit between thumb and fingers. Use fractions of the rest hand
            # bounds so the contact moves with different palm sizes and origins.
            lo = Vector(tuple(map(min, zip(*verts))))
            hi = Vector(tuple(map(max, zip(*verts))))
            if FITS[key]['palm'] == 'shaft':
                # The narrow pick needs to sit closer to the fingers.
                x = .415 if key == 'OB74' else .539606
                grip = Vector((x, .641788, .385545))
            elif key == 'DOUILLE':
                grip = Vector((.37, .61, .45))
            else:
                grip = Vector((.48, .62, .46))
            if side == 'L':
                grip.x = 1 - grip.x
            at = lo + (hi - lo) * grip
        elif fallback:
            # Several creature sockets are on the forearm or claw tip.
            at = sum(verts, Vector()) / len(verts)
        # Preserve the reviewed P01 contact on both sides. A second gap
        # correction would shift the mirrored grip on narrow blades.
        reviewed = actor.get('DE asset') == 'P01'
        if handheld and hand and not reviewed:
            at = close_gap(mesh.data, hand, at, item, side, .035 if human else .15)
    world = actor.matrix_world @ bone.matrix
    deformation = world @ rest.matrix_local.inverted()
    target = deformation.to_quaternion().to_matrix().to_4x4()
    target.translation = deformation @ at
    parent = deformation if rest.use_relative_parent else (
        world @ Matrix.Translation((0, rest.length, 0)))
    return parent.inverted() @ target


def attach(actor, item, side, inverse):
    item.parent = actor
    item.parent_type = 'BONE'
    item.parent_bone = socket(actor, side).name
    # Keep the preset in the parent frame. Switch hands can then apply the
    # other hand's orientation without losing normal Blender object edits.
    item.matrix_parent_inverse = inverse @ orientation(item, side)
    item[MARK] = side


def detach(item):
    world = item.matrix_world.copy()
    item.parent = None
    item.parent_type = 'OBJECT'
    item.parent_bone = ''
    item.matrix_parent_inverse = Matrix.Identity(4)
    item.matrix_world = world
    del item[MARK]


def blocked(item, keyed=False):
    if not item.is_editable or (item.parent and not wearer(item)):
        return 'Choose an editable item without another parent.'
    ad = item.animation_data
    if len(item.constraints) != len(tracks(item)) or (ad and (
            ad.drivers or ad.nla_tracks or ad.use_tweak_mode)):
        return 'Choose an item without other constraints, drivers or NLA tracks.'
    if ad and ad.action:
        if not keyed:
            return 'Enable Blender Auto Keying to keep existing animation.'
        if not ad.action.is_editable or ad.action.users > 1 + int(ad.action.use_fake_user):
            return 'Make the item action local and single-user before adding keys.'
    if (item.delta_location.length or tuple(item.delta_scale) != (1., 1., 1.) or
            any(item.delta_rotation_euler) or item.delta_rotation_quaternion.angle):
        return 'Clear the item’s delta transforms before equipping it.'
    return ''


def curves(item):
    ad = item.animation_data
    if ad and ad.action and ad.action_slot:
        for layer in ad.action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(ad.action_slot)
                if bag:
                    yield from bag.fcurves


def _key(owner, path, frame):
    owner.keyframe_insert(data_path=path, frame=frame, group='Hand equipment')


def _track(item, actor, side, inverse, frame, initial=False):
    bone = socket(actor, side)
    for track in tracks(item):
        # A saved 1.1.0 action can already contain an unmirrored left
        # socket. Preserve its earlier keys and use a new track for the flip.
        if (track.target == actor and track.subtarget == bone.name and
                track.inverse_matrix.is_negative == inverse.is_negative):
            return track
    # A Child Of constraint uses the bone's head. Blender bone parenting
    # normally uses its tail. Store the difference once, in bone space.
    track = item.constraints.new('CHILD_OF')
    track.name = FOLLOW + side + ' | ' + actor.name
    track.target, track.subtarget = actor, bone.name
    rest = bone.bone
    offset = (rest.matrix_local.inverted() if rest.use_relative_parent else
              Matrix.Translation((0, rest.length, 0)))
    track.inverse_matrix = offset @ inverse
    track.set_inverse_pending = False
    track.influence = float(initial)
    _key(track, 'influence', frame - 1)
    return track


def _transform_paths(item):
    rot = {'QUATERNION':'rotation_quaternion', 'AXIS_ANGLE':'rotation_axis_angle'}
    return ('location', rot.get(item.rotation_mode, 'rotation_euler'), 'scale')


def timed_change(item, actor, side, anchor_matrix, action, frame):
    """Convert a static attachment if necessary and insert a stepped space change."""
    world = item.matrix_world.copy()
    before = item.matrix_basis.copy()
    if item.parent:
        # A first key may be a release. Keep all earlier frames riding the
        # original socket, including any manual grip and object keyframes.
        _track(item, actor, item[MARK], item.matrix_parent_inverse.copy(), frame, True)
        item.parent = None
        item.parent_type = 'OBJECT'
        item.parent_bone = ''
        item.matrix_parent_inverse = Matrix.Identity(4)
        del item[MARK]
        item.matrix_basis = before
    target = None
    if action == 'KEY':
        # A diamond sets the current state without re-fitting the prop.
        # A released prop needs a zero-influence socket for later pickups.
        target = active_track(item)
        if not target:
            _track(item, actor, side, anchor_matrix @ orientation(item, side), frame)
    elif action != 'DROP':
        target = _track(item, actor, side, anchor_matrix @ orientation(item, side), frame)

    slots = tracks(item)
    channels = _transform_paths(item)
    names = {t.path_from_id('influence') for t in slots}
    old = list(curves(item))
    # When inserting an earlier pickup, the next existing event must also
    # switch off this new socket. Backfill missing channels at prior events.
    events = {pt.co.x for fc in old if fc.data_path in names for pt in fc.keyframe_points}
    for t in slots:
        path = t.path_from_id('influence')
        fcurve = next((fc for fc in old if fc.data_path == path), None)
        if fcurve:
            previous = {pt.co.x for pt in fcurve.keyframe_points}
            for f in events - previous:
                fcurve.keyframe_points.insert(f, fcurve.evaluate(f)).interpolation = 'CONSTANT'
        t.influence = float(t == target)
        _key(t, 'influence', frame)
    # Seed just before the cut and preserve the incoming animation if the
    # item already has keyed motion (e.g. a thrown prop on its way in).
    for path in channels:
        incoming = {fc.array_index:fc.evaluate(frame - 1) for fc in old if fc.data_path == path}
        values = getattr(item, path)
        for i, val in incoming.items():
            values[i] = val
        _key(item, path, frame - 1)
    if action == 'DROP':
        item.matrix_basis = world
    elif action == 'EQUIP':
        item.matrix_basis = pickup_basis(item, before)
    else:
        item.matrix_basis = before
    for path in channels:
        _key(item, path, frame)
    for fc in curves(item):
        if fc.data_path in names or fc.data_path in channels:
            for point in fc.keyframe_points:
                if fc.data_path in names or abs(point.co.x - (frame - 1)) < .001:
                    point.interpolation = 'CONSTANT'
            fc.update()
    item.update_tag()


def animated(scene, actor, objects, sides):
    # Protect earlier keys for this hand or item. A keyed left hand alone
    # must not turn a static right-hand attachment into an animation.
    return (any(tracks(obj) for obj in objects) or
            any(t.target == actor and t.subtarget[-1] in sides
                for o in scene.objects if o.constraints and is_item(o)
                for t in tracks(o)))


class DE_OT_equipment(bpy.types.Operator):
    bl_idname = 'de.equipment'
    bl_label = 'Hand equipment'
    bl_options = {'UNDO'}

    action: EnumProperty(items=[
        ('EQUIP', 'Equip', 'Attach the item to this hand'),
        ('TOGGLE', 'Toggle attachment', 'Release or reattach the item'),
        ('KEY', 'Key attachment', 'Key the current attachment state'),
        ('MOVE', 'Switch hands', 'Move equipment to the opposite hand'),
        ('DROP', 'Detach from hand', 'Leave the item at its current world position')])
    side: EnumProperty(items=[('L', 'Left hand', ''), ('R', 'Right hand', '')])

    @classmethod
    def description(cls, context, props):
        return {
            'EQUIP': 'Attach the selected item to this hand',
            'TOGGLE': 'Uncheck to release in place. Check again to attach the same item. Changes are keyed after the first hand key or with Auto Keying',
            'KEY': 'Key this hand on the current frame. The next attachment changes for this hand or item are recorded automatically',
            'MOVE': 'Move held items to the opposite hand, preserving grip adjustments',
            'DROP': 'Detach from the hand and leave the item where it is in the scene',
        }.get(props.action, cls.bl_label)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        actor, item = selection(context)
        if not actor:
            return {'CANCELLED'}
        scene = context.scene
        hands = held(actor, scene)
        side = self.side
        action = self.action
        if action in ('TOGGLE', 'KEY'):
            item = hands.get(side) or released(actor, side, scene)
            if not item:
                return {'CANCELLED'}
            if action == 'TOGGLE':
                action = 'DROP' if side in hands else 'EQUIP'
        if action == 'KEY':
            moves = {side: item}
        elif action == 'EQUIP':
            if not item or side in hands:
                return {'CANCELLED'}
            moves = {side: item}
        elif action == 'MOVE':
            moves = {('L' if s == 'R' else 'R'): obj for s, obj in hands.items()}
        else:
            if side not in hands:
                return {'CANCELLED'}
            moves = {side: hands[side]}
        if not moves:
            return {'CANCELLED'}
        keyed = (action == 'KEY' or scene.tool_settings.use_keyframe_insert_auto or
                 animated(scene, actor, moves.values(), moves))
        for obj in moves.values():
            reason = blocked(obj, keyed)
            if reason:
                self.report({'WARNING'}, reason)
                return {'CANCELLED'}
        context.view_layer.update()
        targets = {}
        if action != 'DROP':
            # Validate both targets before moving either item in a swap.
            for dest in moves:
                bone = socket(actor, dest)
                if not bone:
                    return {'CANCELLED'}
                try:
                    targets[dest] = anchor(actor, bone, dest, moves[dest])
                except ValueError:
                    self.report({'WARNING'}, 'Check the character and hand scale.')
                    return {'CANCELLED'}
        for dest, obj in moves.items():
            if keyed:
                timed_change(obj, actor, dest, targets.get(dest), action,
                             context.scene.frame_current_final)
            elif action == 'DROP':
                detach(obj)
            else:
                attach(actor, obj, dest, targets[dest])
                if action == 'EQUIP':
                    obj.matrix_basis = pickup_basis(obj, obj.matrix_basis)
            if action == 'DROP':
                actor[RELEASED + dest] = obj
                # The selection may have consisted of the item alone.
                # Keep the character's checkboxes accessible after release.
                if self.action == 'TOGGLE':
                    obj.select_set(False)
                    focus = actor if actor.visible_get() else actor['DE skin']
                    if not actor.select_get() and not actor['DE skin'].select_get():
                        focus.select_set(True)
                    context.view_layer.objects.active = actor if actor.select_get() else actor['DE skin']
            elif action in ('EQUIP', 'MOVE'):
                for s in SIDES:
                    if actor.get(RELEASED + s) == obj:
                        del actor[RELEASED + s]
            if action == 'EQUIP':
                # Keep the timed item selected alongside the rig so its
                # diamond keys appear in the Timeline immediately.
                obj.select_set(keyed)
                context.view_layer.objects.active = (
                    actor if actor.select_get() else actor['DE skin'])
        context.view_layer.update()
        return {'FINISHED'}


def attachment_icon(obj, actor, side, frame):
    if obj:
        paths = {t.path_from_id('influence') for t in tracks(obj)
                 if t.target == actor and t.subtarget.endswith('.' + side)}
        if paths:
            if any(abs(point.co.x - frame) < .001 for fc in curves(obj) if fc.data_path in paths
                   for point in fc.keyframe_points):
                return 'KEYFRAME_HLT'
            return 'DECORATE_ANIMATE'
    return 'KEYFRAME'


def draw(layout, context):
    actor, item = selection(context)
    if not actor:
        return
    scene = context.scene
    hands = held(actor, scene)
    assigned = {s: hands.get(s) or released(actor, s, scene) for s in SIDES}
    if not item and not any(assigned.values()):
        return
    sockets = {s: socket(actor, s) for s in SIDES}
    name = actor.name.split('  ·  ', 1)[-1].split(' · ', 1)[0]
    layout.separator()
    layout.label(text='Equipment  ·  ' + name, icon='ARMATURE_DATA')
    if item:
        layout.label(text=item.name, icon='OBJECT_DATA')
        reason = blocked(item, scene.tool_settings.use_keyframe_insert_auto or
                         animated(scene, actor, [item], SIDES))
        if not any(sockets.values()):
            layout.label(text='This character has no hands.', icon='INFO')
        elif reason:
            for line in textwrap.wrap(reason, 32):
                layout.label(text=line)
        else:
            narrow = context.region.width / context.preferences.system.ui_scale < 340
            row = layout.column(align=True) if narrow else layout.row(align=True)
            for s, label in zip(SIDES, ('left', 'right')):
                cell = row.row(align=True)
                cell.enabled = bool(sockets[s]) and s not in hands
                op = cell.operator('de.equipment', text=('Equip to ' if sockets[s] else 'No ') + label + ' hand')
                op.action, op.side = 'EQUIP', s
    if any(assigned.values()):
        for s, label in zip(SIDES, ('left', 'right')):
            obj = assigned[s]
            row = layout.split(factor=.91, align=True)
            row.enabled = bool(obj and sockets[s])
            toggle = row.row(align=True)
            toggle.alignment = 'LEFT'
            op = toggle.operator('de.equipment', text='Attached to ' + label + ' hand',
                                 icon='CHECKBOX_HLT' if s in hands else 'CHECKBOX_DEHLT',
                                 emboss=False)
            op.action, op.side = 'TOGGLE', s
            op = row.operator('de.equipment', text='', emboss=False,
                              icon=attachment_icon(obj, actor, s, scene.frame_current_final))
            op.action, op.side = 'KEY', s
            if obj:
                layout.label(text=obj.name.split('·', 1)[-1].strip(), icon='BLANK1')
    if hands and all(sockets.values()):
        label = 'Swap hands' if len(hands) == 2 else 'Switch hands'
        layout.operator('de.equipment', text=label, icon='ARROW_LEFTRIGHT').action = 'MOVE'


def register():
    bpy.utils.register_class(DE_OT_equipment)


def unregister():
    bpy.utils.unregister_class(DE_OT_equipment)
