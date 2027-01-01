# Dark Earth character controls. Run this text once for the optional sidebar.
# The armatures and custom shapes work without this panel.
bl_info = {"name":"Dark Earth Rig Controls", "version":(1,0,0), "blender":(5,3,0),
           "category":"Animation", "location":"3D View > Sidebar > Dark Earth Studio > Rig controls"}
import bpy
if __package__:
    from . import shoulders, follow, equipment
from mathutils import Vector, Quaternion
from math import atan2, cos, sin
def _controls(bones):
    for name in ('Root','IK-FK'):
        bone=bones.get(name)
        if bone and any(k.startswith('IK ') for k in bone.keys()):return bone
    return None

def _limb(label):
    side=label[-2:]
    base=('UpperArm','Forearm','Hand','IK.Hand','Pole.Elbow') if 'Arm.' in label else ('Thigh','Shin','Foot','IK.Foot','Pole.Knee')
    return tuple(n+side for n in base)

def _sync(context,rig):
    rig.update_tag()
    context.view_layer.update()

def _match(context,rig,label,to_ik):
    """Match the visible pose, including the wrist or ankle orientation."""
    bones=rig.pose.bones
    top,mid,end,goal,pole=(bones[n] for n in _limb(label))
    wing=bones.get('IK.Wing'+label[-2:]) if label.startswith('Leg.') else None
    board=_controls(bones)
    prop='IK '+label
    saved=[b.matrix.copy() for b in (top,mid,end)]
    if to_ik:
        if wing:
            # The wing target is offset from the old ankle at the visible tip.
            wing.matrix=saved[2] @ goal.bone.matrix_local.inverted() @ wing.bone.matrix_local
        else:goal.matrix=saved[2]
        p,q,t=(m.translation for m in saved)
        axis=(t-p).normalized()
        # Reconstruct the pole plane from the upper bone's orientation,
        # retaining the user's distance to the axis (including a straight limb).
        bias=mid.constraints[prop].pole_angle
        normal=saved[0].to_3x3()@Vector((cos(bias),0,sin(bias)))
        perp=normal-axis*axis.dot(normal)
        if perp.length>1.e-5:
            m=pole.matrix.copy()
            along=axis.dot(m.translation-p)
            center=p+axis*along
            radius=max(.06,(m.translation-center).length)
            m.translation=center+perp.normalized()*radius
            pole.matrix=m
        _sync(context,rig)
        board[prop]=1.
        _sync(context,rig)
        # The pole angle is defined in the rest pose. Correct the residual
        # rotation around the limb, including FK poses with elbow twist.
        for _ in range(3):
            old_dir=saved[0].to_3x3()
            new_dir=top.matrix.to_3x3()
            basis=min((0,1,2),key=lambda j: abs(old_dir.col[j].dot(axis)))
            first=old_dir.col[basis];last=new_dir.col[basis]
            first=first-axis*first.dot(axis);last=last-axis*last.dot(axis)
            angle=atan2(axis.dot(last.cross(first)),last.dot(first))
            if abs(angle)<.00001:break
            m=pole.matrix.copy()
            m.translation=p+Quaternion(axis,angle)@(m.translation-p)
            pole.matrix=m
            _sync(context,rig)
    else:
        board[prop]=0.
        _sync(context,rig)
        for b,mat in zip((top,mid,end),saved):
            b.matrix=mat
            _sync(context,rig)
    return (top,mid,end,wing or goal,pole)

def _restore_links(context,rig,links,saved):
    for b,mat in zip(links,saved):
        b.matrix=mat
        b.location=(0,0,0)
        _sync(context,rig)
        if __package__ and rig.de_follow_strength and follow.FOLLOW in b.constraints:
            # FK restores tail physics. Remove its current contribution
            # from the matched key so the visible bend isn't added twice.
            delta=b.matrix.to_quaternion().inverted() @ mat.to_quaternion()
            b.matrix=mat @ delta.to_matrix().to_4x4()
            b.location=(0,0,0)
            _sync(context,rig)

def _match_snake(context,rig,label,to_ik):
    """P91 has two linked IK targets for each half of its body."""
    bones=rig.pose.bones
    board=_controls(bones)
    if label=='Body':
        names=('Spine.01','Spine.02','Chest','Neck','Head')
        targets=('IK.Coil','IK.Head')
    else:
        names=('Thigh.R','Shin.R','Foot.R','Toe.R')
        targets=('IK.Foot.R','IK.Tip','Pole.Knee.R')
    links=[bones[n] for n in names]
    goals=[bones[n] for n in targets]
    saved=[b.matrix.copy() for b in links]
    if not to_ik:
        board['IK '+label]=0.
        _sync(context,rig)
        _restore_links(context,rig,links,saved)
    elif label=='Body':
        coil,head=goals
        m=coil.matrix.copy()
        m.translation=saved[2].translation
        coil.matrix=m
        _sync(context,rig)
        head.matrix=saved[-1]
        board['IK Body']=1.
        _sync(context,rig)
    else:
        # The tip target is parented to the base. Place its parent first.
        base,tip,_=goals
        end=links[-1].tail.copy()
        base.matrix=saved[2]
        _sync(context,rig)
        m=tip.matrix.copy()
        m.translation=end
        tip.matrix=m
        _sync(context,rig)
        _match(context,rig,label,True)
    return links+goals,goals[1] if to_ik else links[0]


def _key_switch(board,name,frame,old):
    """Key a hard switch while retaining other, previously authored keys."""
    path='["'+name+'"]'
    board.keyframe_insert(data_path=path,frame=frame,group=board.name)
    ad=board.id_data.animation_data
    if not ad or not ad.action or not ad.action_slot:return
    for layer in ad.action.layers:
        for strip in layer.strips:
            bag=strip.channelbag(ad.action_slot)
            if not bag:continue
            curve=bag.fcurves.find(board.path_from_id(path))
            if not curve:continue
            points=curve.keyframe_points
            if len(points)==1:
                points.insert(frame-1,old)
            for point in reversed(points):
                if point.co.x>frame+.001:continue
                point.interpolation='CONSTANT'
                if point.co.x<frame-.001:break
            curve.update()


def _match_tail(context,rig,to_ik):
    """Match P92 at the visible tip, including the bend of all four links."""
    bones=rig.pose.bones
    board=_controls(bones)
    tail=[bones['Accessory.'+str(i)] for i in range(1,5)]
    chain=[bones['MCH.Tail.%02d'%i] for i in range(1,5)]
    goal=bones['IK.Tail']
    saved=[b.matrix.copy() for b in tail]
    board['IK Tail']=0.
    _sync(context,rig)
    if to_ik:
        # Seed the connected solver with the current FK curvature. Its
        # axes span the joints while the original game pivots are stubs.
        for b,link,mat in zip(tail,chain,saved):
            link.matrix=mat @ b.bone.matrix_local.inverted() @ link.bone.matrix_local
            link.location=(0,0,0)
            _sync(context,rig)
        target=goal.matrix.copy()
        target.translation=chain[-1].tail
        goal.matrix=target
        board['IK Tail']=1.
        _sync(context,rig)
    else:
        _restore_links(context,rig,tail,saved)
    return tail+chain+[goal],goal if to_ik else tail[0]

def _actor(context):
    o=context.active_object
    if not o:
        return None
    if __package__ and context.mode=='OBJECT' and equipment.is_item(o):
        o=equipment.selection(context)[0]
        if not o:
            return None
    if o.type=='MESH':
        o=o.parent
    if o and o.type=='ARMATURE' and o.get('Asset ID') and o.pose.bones.get('Root') and o.pose.bones['Root'].custom_shape:
        return o

def _keys(b):
    rot='rotation_quaternion' if b.rotation_mode=='QUATERNION' else 'rotation_axis_angle' if b.rotation_mode=='AXIS_ANGLE' else 'rotation_euler'
    return ('location',rot,'scale')

class DE_CAST_OT_limb_mode(bpy.types.Operator):
    bl_idname="de_cast.limb_mode"
    bl_label="Match and switch"
    bl_description="Match the current pose before changing modes. With auto keying, key this limb on the current frame"
    bl_options={'REGISTER','UNDO'}
    limb:bpy.props.StringProperty()
    ik:bpy.props.BoolProperty()
    def execute(self,context):
        r=_actor(context)
        if not r or r.mode!='POSE':
            return {'CANCELLED'}
        board=_controls(r.pose.bones)
        name='IK '+self.limb
        if not board or name not in board or board[name]==float(self.ik):
            return {'CANCELLED'}
        old=board[name]
        if 'IK Body' in board:
            keyed,focus=_match_snake(context,r,self.limb,self.ik)
        elif self.limb=='Tail':
            keyed,focus=_match_tail(context,r,self.ik)
        else:
            a,b,c,t,p=_match(context,r,self.limb,self.ik)
            keyed=(a,b,c,t,p)
            focus=t if self.ik else a
        if context.scene.tool_settings.use_keyframe_insert_auto:
            for pb in keyed:
                for key in _keys(pb):
                    pb.keyframe_insert(data_path=key,group=pb.name)
            _key_switch(board,name,context.scene.frame_current_final,old)
        for bone in r.pose.bones:
            bone.select=False
        focus.select=True
        r.data.bones.active=focus.bone
        return {'FINISHED'}

class DE_CAST_OT_focus(bpy.types.Operator):
    bl_idname="de_cast.focus"
    bl_label="Character view"
    bl_description="Pose the selected character, or leave Pose Mode to select another model"
    bl_options={'UNDO'}
    action:bpy.props.EnumProperty(items=[('POSE','Pose',''),('SOLO','Pose solo',''),('GRID','Show grid',''),('OBJECT','Object Mode','')])
    def execute(self,context):
        rig=_actor(context)
        if not rig or context.mode not in {'OBJECT','POSE'}:return {'CANCELLED'}
        sp=context.space_data
        area=context.area
        region=next(q for q in area.regions if q.type=='WINDOW')
        with context.temp_override(area=area,region=region):
            if context.mode=='POSE':
                bpy.ops.object.mode_set(mode='OBJECT')
            if self.action=='GRID' and sp.local_view:
                bpy.ops.view3d.localview(frame_selected=True)
            if self.action in {'GRID','OBJECT'}:
                return {'FINISHED'}
            for o in list(context.selected_objects):
                o.select_set(False)
            rig.select_set(True)
            context.view_layer.objects.active=rig
            if self.action=='SOLO' and not sp.local_view:
                for o in rig.children:
                    if o.type=='MESH':o.select_set(True)
                bpy.ops.view3d.localview(frame_selected=True)
                for o in rig.children:o.select_set(False)
            sp.overlay.show_overlays=True
            sp.overlay.show_bones=True
            sp.show_object_viewport_armature=True
            sp.show_object_select_armature=True
            bpy.ops.object.mode_set(mode='POSE')
            if not context.selected_pose_bones:
                control=_controls(rig.pose.bones) or rig.pose.bones.get('Root')
                control.select=True
                rig.data.bones.active=control.bone
        return {'FINISHED'}

class DE_CAST_OT_shoulders(bpy.types.Operator):
    bl_idname="de_cast.shoulders"
    bl_label="Update shoulder controls"
    bl_description="Add collarbone arcs to this earlier rig and protect the neckline"
    bl_options={'UNDO'}

    def execute(self, context):
        rig = _actor(context)
        if not rig or context.mode != 'OBJECT' or not shoulders.available(rig):
            return {'CANCELLED'}
        shoulders.setup(context, rig)
        if 'MCH.Clavicle.L' not in rig.pose.bones:
            self.report({'WARNING'}, 'Use a visible, selectable, single-user character with the original shoulder controls.')
            return {'CANCELLED'}
        return {'FINISHED'}

def _limb_text(r,lab,text):
    if lab=='Tail':return 'Tail'
    if r.get('Asset ID')=='P92':
        return ('L ' if lab.endswith('.L') else 'R ')+('wing' if lab.startswith('Leg') else 'front fin')
    return text

class DE_CAST_OT_remove_keys(bpy.types.Operator):
    bl_idname="de_cast.remove_part_keys"
    bl_label="Remove original keyframes"
    bl_options={'UNDO'}
    clothing:bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        part = 'clothing' if properties.clothing else 'hair'
        return (f"Remove original {part} bone keys from the active game clip. "
                "Keep edited poses, physics, collision and other bones")

    def invoke(self, context, event):
        rig = _actor(context)
        if not rig or not follow.has_part_keys(rig, self.clothing):
            return {'CANCELLED'}
        part = 'clothing' if self.clothing else 'hair'
        self.target = (rig.session_uid, rig.animation_data.action.session_uid,
                       rig.animation_data.action_slot.identifier)
        return context.window_manager.invoke_confirm(
            self, event, title=f"Remove original {part} keyframes from {rig.name}?",
            message="Only original game keys in the active action. Edited poses and physics keys stay.",
            confirm_text="Remove keyframes", icon='WARNING')

    def execute(self, context):
        rig = _actor(context)
        if not rig or not rig.is_editable or not follow.has_part_keys(rig, self.clothing):
            return {'CANCELLED'}
        ad = rig.animation_data
        if hasattr(self, 'target') and self.target != (
                rig.session_uid, ad.action.session_uid, ad.action_slot.identifier):
            return {'CANCELLED'}
        if ad.use_tweak_mode:
            self.report({'WARNING'}, "Exit NLA Tweak Mode before removing keys")
            return {'CANCELLED'}
        scene = context.scene
        try:
            removed = follow.remove_part_keys(rig, self.clothing, scene)
        except (OSError, ValueError, KeyError) as error:
            self.report({'WARNING'}, f"Could not check the original game clip. {error}")
            return {'CANCELLED'}
        if not removed:
            self.report({'INFO'}, "No matching original keys to remove")
            return {'CANCELLED'}
        scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
        self.report({'INFO'}, f"Removed {removed} original bone keyframes")
        return {'FINISHED'}


class DE_PT_cast_controls(bpy.types.Panel):
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category="Dark Earth Studio"
    bl_label="Rig controls"
    bl_order=3
    @classmethod
    def poll(cls,context):
        return context.mode in {'OBJECT','POSE'} and _actor(context) is not None
    def draw(self,context):
        box=self.layout
        r=_actor(context)
        if not r:
            box.label(text="Select a character or rig.",icon='ARMATURE_DATA')
            return
        box.label(text=r.name.replace("  RIG  ·  ","    "),icon='ARMATURE_DATA')
        if r.get('Asset ID')=='P45' and r.get('DE skin') and hasattr(bpy.types,'DE_OT_boot'):
            fixed=r['DE skin'].get("DE mirrored boot",False)
            box.operator("de.boot",text="Restore original shin" if fixed else "Mirror left boot",icon='MOD_MIRROR')
        if r.get('Asset ID') in {'P52','P54','P55'} and r.get('DE skin') and hasattr(bpy.types,'DE_OT_boot'):
            fixed=r['DE skin'].data.get('DE Guardian shins',False)
            box.operator("de.boot",text="Restore original shins" if fixed else "Use Guardian boots",icon='MOD_UVPROJECT')
        pose=context.mode=='POSE'
        solo=bool(context.space_data.local_view)
        row=box.row(align=True)
        row.scale_y=1.28
        row.operator("de_cast.focus",text="Object Mode" if pose else "Pose",icon='OBJECT_DATA' if pose else 'POSE_HLT').action='OBJECT' if pose else 'POSE'
        row.operator("de_cast.focus",text="Exit solo" if solo else "Pose solo",icon='HIDE_OFF' if solo else 'VIEWZOOM').action='GRID' if solo else 'SOLO'
        if __package__:
            if not pose and shoulders.available(r):
                box.operator('de_cast.shoulders',icon='ARMATURE_DATA')
            follow.draw(box,r)
            if not pose:
                equipment.draw(box,context)
        if not pose:return
        board=_controls(r.pose.bones)
        if board:
            box.separator()
            if 'IK Body' in board:
                rows=[('Body','Spine & head'),('Leg.R','Tail')]
            else:
                rows=[('Arm.L','Left arm'),('Arm.R','Right arm'),('Leg.L','Left leg'),('Leg.R','Right leg')]
            if 'IK Tail' in board:rows.append(('Tail','Tail'))
            for lab,txt in rows:
                name='IK '+lab
                if name not in board:continue
                txt=_limb_text(r,lab,txt)
                value=board[name]
                row=box.row(align=True)
                row.scale_y=1.18
                side=row.split(factor=.43,align=True)
                side.label(text=txt)
                group=side.row(align=True)
                for on in (False,True):
                    op=group.operator('de_cast.limb_mode',text='IK' if on else 'FK',depress=value==float(on))
                    op.ik=on
                    op.limb=lab
        else:
            box.label(text="R    Rotate body or limbs")
        header,panel=box.panel("de_cast_display",default_closed=True)
        header.label(text="Visible controls")
        if panel:
            for layer in r.data.collections:
                if layer.name in ('Bend guides','Unused game pivots'):continue
                panel.prop(layer,'is_visible',text=layer.name)
            panel.prop(r,'show_in_front',text="In front of mesh")

_classes=(DE_CAST_OT_limb_mode,DE_CAST_OT_focus,DE_CAST_OT_shoulders,DE_CAST_OT_remove_keys,DE_PT_cast_controls)
def register():
    if __name__=="__main__" and hasattr(bpy.types,'DE_PT_assets'):return
    if __package__:follow.register()
    for cls in reversed(_classes):
        old=getattr(bpy.types,cls.__name__,None)
        if old:bpy.utils.unregister_class(old)
    for cls in _classes:bpy.utils.register_class(cls)
def unregister():
    if __package__:follow.unregister()
    for cls in reversed(_classes):bpy.utils.unregister_class(cls)
if __name__=="__main__":
    register()
