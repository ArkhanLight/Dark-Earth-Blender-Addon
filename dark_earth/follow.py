"""Additive motion for articulated hair, tails and clothing.

Native local-space constraints supply the pose response. Sample the active
action at fixed time offsets for inertia. No integration history, cached
poses or changes to the animator's curves are needed when scrubbing.
"""
from math import radians
from time import perf_counter
from collections import deque
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector, Quaternion, Euler
from . import contact, motions

FOLLOW = 'DE Follow'
LEAN = 'DE Body lean'
# Full strength matches 200% in the previous preview.
RESPONSE_SCALE = 3.
# Only identified head-mounted strands, braids and plumes. Accessory
# slots also carry jaw parts, garments, tools and armour on other actors.
HAIR = {
    'P00':(0,), 'P01':(0,), 'P02':(0,), 'P06':(0,), 'P10':(0,1,2),
    'P11':(1,), 'P12':(0,1,2,3), 'P13':(0,1,2,3), 'P14':(1,2),
    'P26':(0,), 'P27':(1,2), 'P28':(1,2), 'P30':(0,), 'P33':(0,1),
    'P41':(0,), 'P56':(0,), 'P65':(1,2), 'P84':(1,2), 'P86':(0,),
    'P95':(1,), 'P96':(0,),
}
TAILS = {
    'P92':('Accessory.1','Accessory.2','Accessory.3','Accessory.4'),
    'POISSON':('Tail',), 'RAT':('Tail',),
}
# Slot numbers are local to a model. Include hanging panels, strips and
# sleeves only. For example, P02 has hair in 0 and its two panels in 3/4.
CLOTHING = {
    'P00':(3,4), 'P02':(3,4), 'P03':(3,4), 'P08':(0,),
    'P15':(0,1,2,3,4), 'P16':(0,1), 'P18':(0,1,2,3,4), 'P19':(0,1,2),
    'P20':(0,1,2,3,4), 'P21':(0,1,2,3,4), 'P22':(0,1,2,3,4),
    'P23':(3,4), 'P25':(0,1), 'P26':(1,2), 'P30':(1,2), 'P31':(1,2),
    'P72':(0,1,2,3), 'P73':(0,2), 'P74':(0,1,2), 'P75':(0,1,2,3),
    'P76':(0,1,2,3), 'P77':(0,2), 'P78':(0,2), 'P79':(1,2,3,4),
    'P80':(0,2), 'P81':(0,2), 'P82':(0,1,2), 'P98':(3,4), 'P99':(3,4),
}
IK = {'P92':'IK Tail'}


def _accessories(slots):
    return tuple('Accessory.' + str(i) for i in slots)


def parts(rig, clothing=False):
    key = rig.get('Asset ID')
    if clothing:
        names = _accessories(CLOTHING.get(key, ()))
    else:
        names = TAILS.get(key) or _accessories(HAIR.get(key, ()))
    skin = rig.get('DE skin')
    if not skin or not names or not rig.pose:
        return []
    return [rig.pose.bones[n] for n in names
            if n in rig.pose.bones and n in skin.vertex_groups]


def _enabled(rig):
    return rig.de_follow_strength > 0 or rig.de_clothing_strength > 0


def _active_parts(rig):
    bones = parts(rig) if rig.de_follow_strength else []
    if rig.de_clothing_strength:
        bones.extend(parts(rig, clothing=True))
    return bones


def _anchor(bone, strand):
    depth = 0
    source = bone.parent
    while source in strand:
        source = source.parent
        depth += 1
    return source, depth


def _rotation(bone, source, name, strength, offset):
    """Project the parent tilt onto the two bending axes of this link."""
    co = bone.constraints.get(name)
    if co is None:
        co = bone.constraints.new('TRANSFORM')
        co.name = name
        co.target, co.subtarget = bone.id_data, source.name
        co.owner_space = co.target_space = 'LOCAL'
        co.map_from = co.map_to = 'ROTATION'
        co.mix_mode_rot = 'BEFORE'
        co.from_rotation_mode = 'XYZ'
        for axis in 'xyz':
            setattr(co, 'from_min_' + axis + '_rot', -1.)
            setattr(co, 'from_max_' + axis + '_rot', 1.)
        key = bone.id_data.get('Asset ID')
        if key in IK:
            # Give the IK solver full control of the tip when active.
            driver = co.driver_add('influence').driver
            var = driver.variables.new()
            var.name = 'ik'
            var.type = 'SINGLE_PROP'
            var.targets[0].id = bone.id_data
            var.targets[0].data_path = 'pose.bones["Root"]["' + IK[key] + '"]'
            driver.expression = '1.0 - ik'
    basis = bone.bone.matrix_local.to_3x3().transposed() @ source.bone.matrix_local.to_3x3()
    for i, axis in enumerate('xyz'):
        row = basis[i]
        j = max(range(3), key=lambda k:abs(row[k]))
        value = row[j] * strength if i != 1 else 0.
        direction = 'XYZ'[j]
        if getattr(co, 'map_to_' + axis + '_from') != direction:
            setattr(co, 'map_to_' + axis + '_from', direction)
        for end, angle in (('min', offset[i] + value), ('max', offset[i] - value)):
            prop = 'to_' + end + '_' + axis + '_rot'
            if abs(getattr(co, prop) - angle) > 1e-6:
                setattr(co, prop, angle)


def _channels(rig):
    ad = rig.animation_data
    if not ad or not ad.action or not ad.action_slot:
        return {}
    result = {}
    for layer in ad.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(ad.action_slot)
            if bag:
                for fc in bag.fcurves:
                    if not fc.mute:
                        result.setdefault(fc.data_path, {})[fc.array_index] = fc
    return result


def _basis(node, frame, channels):
    def read(attr):
        curves = channels.get(node.path_from_id(attr))
        values = list(getattr(node, attr))
        if curves:
            for i, curve in curves.items():
                values[i] = curve.evaluate(frame)
        return values
    mode = node.rotation_mode
    if mode == 'QUATERNION':
        q = Quaternion(read('rotation_quaternion')).normalized()
    elif mode == 'AXIS_ANGLE':
        a, *axis = read('rotation_axis_angle')
        q = Quaternion(axis, a)
    else:
        q = Euler(read('rotation_euler'), mode)
    return Matrix.LocRotScale(read('location'), q, read('scale'))


def _motion(rig, source, frame, channels):
    # Compose only the parent chain up to the attachment point. Sampling
    # the simulated links themselves here would feed the result back in.
    m = _basis(rig, frame, channels)
    for p in list(reversed(source.parent_recursive)) + [source]:
        rest = p.bone.matrix_local
        m = m @ rest @ _basis(p, frame, channels) @ rest.inverted()
    return m


def _trail(sample, tip, delay):
    """Estimate travel over a fixed time window ending at the current pose.

    The binomial-smoothed difference rejects single-frame reversals. These
    three pairs have unit first moment, so at steady speed the lag remains
    0.45 * delay. Subtract positions in pairs to cancel the scene origin.
    """
    step = .45 * delay
    return ((sample(6*step) @ tip - sample(0.) @ tip)
            + (sample(5*step) @ tip - sample(step) @ tip) * 4.
            + (sample(4*step) @ tip - sample(2*step) @ tip) * 5.) / 32.


def _update(scene, rig, bones, create=False, live=None, channels=None, strengths=None):
    if channels is None:
        channels = _channels(rig) if live is None else {}
    frame = scene.frame_current_final
    fps = scene.render.fps / scene.render.fps_base
    key = rig.get('Asset ID')
    tail = key in TAILS
    garments = _accessories(CLOTHING.get(key, ()))
    samples = {}

    def sample(source, time):
        key = (source.name, time)
        if key not in samples:
            samples[key] = _motion(rig, source, time, channels)
        return samples[key]

    for p in bones:
        if not create and FOLLOW not in p.constraints:
            continue
        cloth = p.name in garments
        percent = rig.de_clothing_strength if cloth else rig.de_follow_strength
        if strengths is not None:
            percent = strengths[cloth]
        amount = percent * RESPONSE_SCALE / 100.
        source, depth = _anchor(p, bones)
        if not source:
            continue
        response = .18 if cloth else .12 if tail else .24
        strength = amount * response / (1. + .55 * depth)
        offset = Vector()
        if amount and (channels or live):
            delay = .088 + depth * .040 if cloth else .068 + depth * .034
            def at(d):
                return live(source, d) if live else sample(source, frame - fps*d)

            now = at(0.)
            tip = p.bone.tail_local
            if tail:
                # The articulating tail has its own timing and IK response.
                last, older = at(delay), at(2.*delay)
                delta = (last @ tip - now @ tip) - .55 * (older @ tip - last @ tip)
            else:
                delta = _trail(at, tip, delay)
            local = (now @ p.bone.matrix_local).to_3x3().inverted_safe() @ delta
            rate = .30 if cloth else .34
            offset = Vector((local.z, 0., -local.x)) * (rate / max(.06, p.bone.length))
            limit = radians(12 if cloth else 10 if tail else 17)
            if offset.length > limit:
                offset = offset.normalized() * limit
            # Scale after limiting to preserve the full range during fast motion.
            offset *= amount
        _rotation(p, source, FOLLOW, strength, offset)
        if create:
            trunk = rig.pose.bones.get('Pelvis' if tail or cloth else 'Chest')
            if trunk and trunk != source:
                _rotation(p, trunk, LEAN, strength * .55, Vector())


def _apply(rig, context, clothing):
    bones = parts(rig, clothing)
    channels = _channels(rig)
    field = 'de_clothing_strength' if clothing else 'de_follow_strength'
    if getattr(rig, field) or field in channels:
        _update(context.scene, rig, bones, True, channels=channels)
    else:
        for p in bones:
            for name in (LEAN, FOLLOW):
                co = p.constraints.get(name)
                if co:
                    if rig.get('Asset ID') in IK:
                        co.driver_remove('influence')
                    p.constraints.remove(co)
    rig.update_tag()
    return channels


def _toggle(rig, context):
    if rig.is_evaluated:
        return
    channels = _apply(rig, context, clothing=False)
    if rig.get('Asset ID') in HAIR:
        contact.sync(rig, parts(rig), False, rig.de_hair_collision, 'de_hair_collision' in channels)


def _toggle_clothing(rig, context):
    if rig.is_evaluated:
        return
    channels = _apply(rig, context, clothing=True)
    contact.sync(rig, parts(rig, True), True, rig.de_clothing_collision, 'de_clothing_collision' in channels)


def _remove_snake_follow(rig):
    """Retire only our previous P91 tail overlay, leaving the IK chain intact."""
    for name in ('Thigh.R', 'Shin.R', 'Foot.R', 'Toe.R'):
        bone = rig.pose.bones.get(name)
        if not bone:
            continue
        for label in (FOLLOW, LEAN):
            co = bone.constraints.get(label)
            if co and co.type == 'TRANSFORM' and co.target == rig and co.subtarget == 'Pelvis':
                co.driver_remove('influence')
                bone.constraints.remove(co)
    for field in ('de_follow_motion', 'de_follow_strength'):
        if rig.is_property_set(field):
            rig.property_unset(field)


@persistent
def _upgrade_strengths(_dummy=None):
    """Convert both older preview ranges exactly once, including implicit defaults."""
    for rig in bpy.data.objects:
        if rig.type != 'ARMATURE' or not rig.is_editable or not rig.get('DE skin'):
            continue
        if rig.get('Asset ID') == 'P91' and rig.pose:
            _remove_snake_follow(rig)
            continue
        factor = 2. if rig.de_strength_rescaled else 3.
        for toggle, field, collision in (
                ('de_follow_motion', 'de_follow_strength', 'de_hair_collision'),
                ('de_clothing_motion', 'de_clothing_strength', 'de_clothing_collision')):
            if not rig.is_property_set(toggle):
                continue
            active = getattr(rig, toggle)
            previous = getattr(rig, field) if rig.is_property_set(field) else 100.
            if not active and getattr(rig, collision):
                setattr(rig, collision, False)
            setattr(rig, field, previous / factor if active else 0.)
            rig.property_unset(toggle)
        if rig.is_property_set('de_strength_rescaled'):
            rig.property_unset('de_strength_rescaled')
        contact.upgrade(rig, parts)


@persistent
def _sample_frame(scene, depsgraph=None):
    # This runs before Blender evaluates the rig. The RNA values still
    # describe the previous frame, especially when seeking backwards.
    frame = scene.frame_current_final
    for rig in scene.objects:
        if rig.type != 'ARMATURE' or not rig.is_editable or not rig.get('DE skin'):
            continue
        if not (_enabled(rig) or (rig.animation_data and rig.animation_data.action)):
            continue
        channels = _channels(rig)
        strengths, bones = {}, []
        key = rig.get('Asset ID')
        for cloth, strength, collision in (
                (False, 'de_follow_strength', 'de_hair_collision'),
                (True, 'de_clothing_strength', 'de_clothing_collision')):
            curve = channels.get(strength, {}).get(0)
            hit = channels.get(collision, {}).get(0)
            if not (curve or hit or getattr(rig, strength)):
                continue
            strand = parts(rig, cloth)
            if not strand:
                continue
            if hit and (cloth or key in HAIR):
                contact.sync(rig, strand, cloth, hit.evaluate(frame) >= .5, animated=True)
            if curve or getattr(rig, strength):
                strengths[cloth] = (max(0., min(100., curve.evaluate(frame))) if curve
                                    else getattr(rig, strength))
                bones.extend(strand)
        if bones:
            _update(scene, rig, bones, create=True, channels=channels, strengths=strengths)


# While dragging a pose, there may be no Action keys to sample. Keep a
# short, transient window of evaluated parent transforms for that gesture.
# Never retain Blender objects across loads, deletes or undo.
_history = deque(maxlen=32)


def _recent_pose(history, name, when):
    """Interpolate irregular viewport samples instead of snapping to ticks."""
    newest = history[-1]
    fallback = newest[3][name]
    if when >= newest[1]:
        return fallback
    for older in reversed(history):
        if older[1] <= when:
            a, b = older[3].get(name, fallback), newest[3].get(name, fallback)
            return a.lerp(b, (when - older[1]) / (newest[1] - older[1]))
        newest = older
    return newest[3].get(name, fallback)


def _preview():
    ctx = bpy.context
    wm = ctx.window_manager
    if not wm or wm.is_interface_locked or bpy.app.is_job_running('RENDER'):
        _history.clear()
        return .15
    win = ctx.window or next(iter(wm.windows), None)
    if not win:
        return .15
    scene = win.scene
    rig = win.view_layer.objects.active
    token = (scene.session_uid, scene.frame_current_final, rig.session_uid if rig else None)
    if _history and _history[-1][0] != token:
        previous = _history[-1][0][2]
        _history.clear()
        old = next((r for r in scene.objects if r.session_uid == previous), None)
        if old and _enabled(old) and old.is_editable:
            _update(scene, old, _active_parts(old))
    if (not rig or rig.type != 'ARMATURE' or not _enabled(rig) or
            not rig.is_editable or rig.mode not in {'OBJECT','POSE'} or win.screen.is_animation_playing):
        _history.clear()
        return .08
    dragging = any(getattr(op, 'bl_idname', '').startswith(('TRANSFORM_OT_', 'transform.'))
                   for op in win.modal_operators)
    if not dragging and not _history:
        return .05
    t = perf_counter()
    if not dragging and t - _history[-1][2] > .37:
        _history.clear()
        _update(scene, rig, _active_parts(rig))
        return .06
    bones = _active_parts(rig)
    snapshot = {}
    for bone in bones:
        source, _ = _anchor(bone, bones)
        snapshot[source.name] = rig.matrix_world @ source.matrix @ source.bone.matrix_local.inverted()
    _history.append((token, t, t if dragging else _history[-1][2], snapshot))

    def recent(source, delay):
        return _recent_pose(_history, source.name, t-delay)

    _update(scene, rig, bones, live=recent)
    return .016


def _clip_bag(rig):
    ad = rig.animation_data
    action = ad and ad.action
    if not action or not ad.action_slot or not action.layers or not action.layers[0].strips:
        return None
    if (action.get('CAN source', '')[:-4], action.get('Clip')) not in motions.TIMING_INDEX:
        return None
    return action.layers[0].strips[0].channelbag(ad.action_slot)


def has_part_keys(rig, clothing):
    if not clothing and rig.get('Asset ID') not in HAIR:
        return False
    bag = _clip_bag(rig)
    if not bag:
        return False
    return any(bag.fcurves.find(p.path_from_id('rotation_quaternion'))
               for p in parts(rig, clothing))


def remove_part_keys(rig, clothing, scene):
    """Remove unedited CAN rotations from the active slot, only on explicit request."""
    bones = parts(rig, clothing)
    source = motions.original_rotations(rig, bones, scene)
    bag = _clip_bag(rig)
    edits = {}
    for path, track in source.items():
        # Keep the whole quaternion if even one component was edited.
        channels = [bag.fcurves.find(path, index=i) for i in range(4)]
        if any(not fc or fc.lock or fc.modifiers for fc in channels):
            continue
        frames = set(track)
        for i, fc in enumerate(channels):
            frames.intersection_update(k.co.x for k in fc.keyframe_points
                                       if k.co.x in track and k.interpolation == 'LINEAR'
                                       and abs(track[k.co.x][i] - k.co.y) < 1e-6)
        if frames:
            edits[path] = frames
    if not edits:
        return 0

    ad = rig.animation_data
    action = ad.action
    if not action.is_editable or action.users > 1 + int(action.use_fake_user):
        slot = ad.action_slot.identifier
        ad.action = action.copy()
        ad.action_slot = next(s for s in ad.action.slots if s.identifier == slot)
        bag = _clip_bag(rig)
    for bone in bones:
        path = bone.path_from_id('rotation_quaternion')
        if path not in edits:
            continue
        for i in range(4):
            fc = bag.fcurves.find(path, index=i)
            keys = fc.keyframe_points
            if len(keys) == len(edits[path]):
                bag.fcurves.remove(fc)
                # Deleting a curve otherwise leaves its last sampled value.
                bone.rotation_quaternion[i] = 1. if i == 0 else 0.
            else:
                for j in reversed(range(len(keys))):
                    if keys[j].co.x in edits[path]:
                        keys.remove(keys[j], fast=True)
                fc.update()
    ad.action.update_tag()
    rig.update_tag()
    return sum(map(len, edits.values()))


def draw(layout, rig):
    def control(field, label=None):
        row = layout.row(align=True)
        if label:
            row.prop(rig, field, text=label, slider=True)
        else:
            row.prop(rig, field)
        row.prop_decorator(rig, field)

    key = rig.get('Asset ID')
    if parts(rig):
        label = 'Tail physics' if key in TAILS else 'Hair physics'
        control('de_follow_strength', label)
        if key in HAIR:
            control('de_hair_collision')
            if has_part_keys(rig, False):
                layout.operator('de_cast.remove_part_keys', text='Remove original hair keyframes').clothing = False
        if rig.de_follow_strength and key in IK and rig.pose.bones['Root'][IK[key]] >= .999:
            layout.label(text='Switch the tail to FK for physics', icon='INFO')
    if parts(rig, clothing=True):
        control('de_clothing_strength', 'Clothing physics')
        control('de_clothing_collision')
        if has_part_keys(rig, True):
            layout.operator('de_cast.remove_part_keys', text='Remove original clothing keyframes').clothing = True


def _strength_property(callback):
    return bpy.props.FloatProperty(
        name='Physics', subtype='PERCENTAGE', min=0., max=100., default=0.,
        options={'ANIMATABLE'}, precision=1, update=callback,
        description='How much this part trails the movement. 0% leaves your poses and animation in control')


def register():
    bpy.types.Object.de_hair_collision = bpy.props.BoolProperty(
        name='Hair collision', default=False, options={'ANIMATABLE'}, update=_toggle,
        description='Deflect hair away from this character’s head, shoulders and torso')
    bpy.types.Object.de_clothing_collision = bpy.props.BoolProperty(
        name='Clothing collision', default=False, options={'ANIMATABLE'}, update=_toggle_clothing,
        description='Deflect hanging clothing away from this character’s torso and legs')
    bpy.types.Object.de_strength_rescaled = bpy.props.BoolProperty(
        default=False, options={'HIDDEN'})
    bpy.types.Object.de_follow_strength = _strength_property(_toggle)
    bpy.types.Object.de_clothing_strength = _strength_property(_toggle_clothing)
    # Hidden legacy fields are read and retired on load. The sliders are
    # the only authority for enabling motion in current scenes.
    bpy.types.Object.de_follow_motion = bpy.props.BoolProperty(options={'HIDDEN'})
    bpy.types.Object.de_clothing_motion = bpy.props.BoolProperty(options={'HIDDEN'})
    bpy.app.handlers.load_post.append(_upgrade_strengths)
    bpy.app.handlers.frame_change_pre.append(_sample_frame)
    if not bpy.app.background:
        bpy.app.timers.register(_upgrade_strengths, first_interval=.1)
        bpy.app.timers.register(_preview, first_interval=.15, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_upgrade_strengths):
        bpy.app.timers.unregister(_upgrade_strengths)
    if _upgrade_strengths in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_upgrade_strengths)
    if bpy.app.timers.is_registered(_preview):
        bpy.app.timers.unregister(_preview)
    _history.clear()
    if _sample_frame in bpy.app.handlers.frame_change_pre:
        bpy.app.handlers.frame_change_pre.remove(_sample_frame)
    del bpy.types.Object.de_follow_motion
    del bpy.types.Object.de_follow_strength
    del bpy.types.Object.de_clothing_motion
    del bpy.types.Object.de_clothing_strength
    del bpy.types.Object.de_strength_rescaled
    del bpy.types.Object.de_hair_collision
    del bpy.types.Object.de_clothing_collision
