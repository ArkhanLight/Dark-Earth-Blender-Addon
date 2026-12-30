"""Dark Earth background plates and perspective cameras (Blender Z-up)."""
import bpy,json
from mathutils import Vector,Matrix
from pathlib import Path
VIEWS=json.loads(Path(__file__).with_name('cameras.json').read_text('utf8'))

def plate(obj):
    if not obj:return
    if obj.type=='MESH' and obj.get('DE asset') in VIEWS:return obj
    if obj.type=='CAMERA' and obj.get('DE view'):
        if obj.parent and obj.parent.get('DE asset')==obj['DE view']:return obj.parent
        return next((p for p in obj.children if p.get('DE asset')==obj['DE view']),None)

def paired(p):
    for o in (p.parent,*p.children):
        if o and o.type=='CAMERA' and o.get('DE view')==p['DE asset']:return o

def orient(p):
    # The picture is an XY plane. Its front is local +Z, the same
    # direction as the camera's back vector, even in a steep overhead shot.
    p.rotation_euler=Matrix(VIEWS[p['DE asset']]['rotation']).to_euler('XYZ')

def set_frame(sc):
    sc.render.pixel_aspect_x=sc.render.pixel_aspect_y=1.
    sc.render.resolution_x=max(8,4*round(sc.render.resolution_x/4))
    sc.render.resolution_y=sc.render.resolution_x*3//4

def attach(c,p):
    key=p['DE asset']
    row=VIEWS[key]
    cam=paired(p)
    if cam is None:
        name='DE  ·  '+row['code']
        data=bpy.data.cameras.new(name)
        cam=bpy.data.objects.new(name,data)
        p.users_collection[0].objects.link(cam)
        cam['DE view']=key
        cam['DE source']=row['source']
        cam['Room position']=row['eye']
        cam['Floor reference']=row['anchor']
        cam['Focal pixels']=row['px']
        data.display_size=.25
        if not p.parent:
            cam.parent=p
    elif cam.data.users>1:cam.data=cam.data.copy()
    d=cam.data
    d.type='PERSP';d.sensor_fit='HORIZONTAL';d.sensor_width=36.;d.lens=row['px']*36./640.
    d.shift_x=d.shift_y=0.;d.clip_start=.025;d.clip_end=max(d.clip_end,120.)
    sp=c.space_data
    if sp and sp.type=='VIEW_3D' and sp.local_view:
        cam.local_view_set(sp,True)
        p.local_view_set(sp,True)
    if cam.parent==p:
        # Keep the camera square to the dropped image at the exact
        # framing distance. The drop position is independent of the cursor.
        width=max(v.co.x for v in p.data.vertices)-min(v.co.x for v in p.data.vertices)
        cam.matrix_parent_inverse=Matrix.Identity(4)
        cam.matrix_basis=Matrix.Translation((0.,0.,width*d.lens/d.sensor_width))
        cam['Room coordinates']=False
    return cam

def drop(c,p):
    cam=attach(c,p)
    sc=c.scene
    # A new scene opens on the shot with Numpad 0. Keep an existing
    # artist camera and its render settings until explicit activation.
    if sc.camera is None or sc.camera.get('DE view'):
        sc.camera=cam
        set_frame(sc)
        sp=c.space_data
        if sp and sp.type=='VIEW_3D' and (not sp.use_local_camera or not sp.camera or sp.camera.get('DE view')):
            sp.camera=cam
    c.view_layer.update()
    return cam

def activate(c,p,original):
    cam=attach(c,p)
    row=VIEWS[p['DE asset']]
    # Detach the camera from the ordinary upright sheet. From here on
    # the fitted plate follows the camera, so the two can move as one.
    if cam.parent==p:
        cam.parent=None;cam.matrix_parent_inverse=Matrix.Identity(4)
    base=Vector(row['eye'])
    if not original:base+=c.scene.cursor.location-Vector(row['anchor'])
    cam.matrix_world=Matrix.Translation(base)@Matrix(row['rotation']).to_4x4()
    cam['Room coordinates']=original
    p.parent=cam;p.matrix_parent_inverse=Matrix.Identity(4)
    depth=max(32.,2*(Vector(row['eye'])-Vector(row['anchor'])).length)
    cam.data.clip_end=max(cam.data.clip_end,depth*1.25)
    p.matrix_basis=Matrix.Translation((0.,0.,-depth))
    # Fit the 640 x 480 plate to a horizontal 36 mm film gate. Keep it
    # edge-to-edge for edits to the lens. Native drivers survive sharing.
    for i,span in ((0,36.),(1,27.)):
        coords=[v.co[i] for v in p.data.vertices]
        factor=depth*span/(max(coords)-min(coords))
        p.scale[i]=factor/cam.data.lens
        if p.get('DE fitted'):p.driver_remove('scale',i)
        driver=p.driver_add('scale',i).driver
        var=driver.variables.new();var.name='lens';var.type='SINGLE_PROP'
        var.targets[0].id_type='CAMERA';var.targets[0].id=cam.data;var.targets[0].data_path='lens'
        driver.expression=repr(factor)+'/lens'
    p['DE fitted']=True
    # Only switch between fitted add-on plates, leaving other scene objects alone.
    for o in c.scene.objects:
        if o.get('DE fitted') and o.type=='MESH' and paired(o) and not o.library:
            o.hide_render=o!=p
            if o.name in c.view_layer.objects:o.hide_set(o!=p)
    sc=c.scene;sc.camera=cam
    set_frame(sc)
    sp=c.space_data
    if sp and sp.type=='VIEW_3D':
        sp.camera=cam
        sp.region_3d.view_perspective='CAMERA'
        sp.region_3d.view_camera_offset=(0.,0.)
        sp.region_3d.view_camera_zoom=0
        if sp.shading.type=='SOLID':
            sp.shading.color_type='TEXTURE';sp.shading.light='FLAT'
    c.view_layer.update()
    return cam

class DE_OT_camera(bpy.types.Operator):
    bl_idname='de.camera'
    bl_label='Set background & camera'
    bl_description='Apply the room perspective, fit this picture to its camera and set the scene to 4:3'
    bl_options={'UNDO'}
    def execute(self,c):
        p=plate(c.active_object)
        if not p or p.library:return {'CANCELLED'}
        if p.parent and paired(p)!=p.parent:
            self.report({'WARNING'},'Remove the custom parent before fitting this background')
            return {'CANCELLED'}
        cam=activate(c,p,c.window_manager.de_studio.room)
        for o in list(c.selected_objects):o.select_set(False)
        cam.select_set(True);c.view_layer.objects.active=cam
        return {'FINISHED'}

def draw(layout,c):
    p=plate(c.active_object)
    if not p:return
    row=VIEWS[p['DE asset']]
    box=layout.box()
    box.label(text=f"{row['code']}    ·    {row['px']*36/640:.2f} mm",icon='CAMERA_DATA')
    if row['source']!='INF':box.label(text=row['source'],icon='INFO')
    box.prop(c.window_manager.de_studio,'room')
    box.operator('de.camera',icon='VIEW_CAMERA')
