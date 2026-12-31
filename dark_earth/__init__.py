bl_info = {"name":"Dark Earth Studio", "author":"ArkhanLight",
           "version":(1,2,0), "blender":(5,3,0), "category":"Animation",
           "description":"Browse and drop packed assets, pose the cast, and import CAN motion",
           "location":"3D View > Sidebar > Dark Earth Studio"}
import bpy
from bpy.app.handlers import persistent
from bpy.props import StringProperty, BoolProperty, IntProperty, EnumProperty, PointerProperty
from pathlib import Path
from functools import lru_cache
import math, json, os, textwrap
from . import rig_controls as rig
from . import motions as mo
from . import cameras, setup, updates, guardians, equipment, shoulders, feet, item_frames

HERE=Path(__file__).parent
LIB=None
CATALOG=json.loads((HERE/'catalog.json').read_text('utf8'))
INDEX={k:(cat,ob,title)for cat,k,ob,title in CATALOG}
CATS={'C':'Characters','I':'Items','T':'Textures','B':'Backgrounds'}
ACTORS={k:label.split('·',1)[-1].strip()for cat,k,ob,label in CATALOG if cat=='C'}
ACTORS['P04']='No model'
def actor_label(key):
    return key+'  '+ACTORS.get(key,'').split(' · ')[0]
BOOT=json.loads((HERE/'boot.json').read_text('utf8'))
def set_boot(obj,raw,repair):
    m=obj.data
    for i,mat,uv,opm,opuv in raw:
        face=m.polygons[i]
        face.material_index=opm if repair else mat
        for loop,co in zip(face.loop_indices,opuv if repair else uv):
            m.uv_layers['Atlas'].data[loop].uv=co
    m.update()
    obj['DE mirrored boot']=repair

# The add-on owns its filters and thumbnails. Only the chosen object is
# appended from the packed files, with no asset library preference entry.
import bpy.utils.previews
from bpy.props import CollectionProperty
GROUPS=json.loads((HERE/'groups.json').read_text('utf8'))
BUCKETS={
    'C':['Humans','Animals','Creatures'],
    'I':['Weapons','Ammunition','Doors','Keys & crystals','Equipment','Food & drink',
         'Documents','Tools & parts','Misc'],
    'T':['Portraits','Video stills','Model sheets','Interface & artwork','Object text','Lighting','Depth'],
    'B':sorted({GROUPS[k] for k in GROUPS if INDEX[k][0]=='B'}),
}
KIND_LABEL={'C':'character','I':'item','T':'texture','B':'background'}
SHORT={'Interface & artwork':'Artwork & UI','Keys & crystals':'Keys & crystals','Model sheets':'Model sheets'}
def groups_for(cat):
    return [('All','All locations' if cat=='B' else 'All','Show every '+KIND_LABEL[cat])]+[
        (g,SHORT.get(g,g),g) for g in BUCKETS[cat]]

def name_of(key):
    return INDEX[key][2].split('·',1)[-1].strip()
def normalized(s):
    return s.casefold().replace('’',"'").replace('-',' ').replace('_',' ')
def asset_words(cat,k,label):
    extra=''
    if cat=='T':
        ref=label.split('·')[-1].strip()
        if ref in INDEX:extra=name_of(ref)
        elif ref.startswith('DESC') and ref[4:].isdigit():
            item='OB'+ref[4:].zfill(2)
            if item in INDEX:extra=name_of(item)
    return normalized(' '.join([k,label,GROUPS[k],extra]))
ASSET_TEXT={k:asset_words(cat,k,label) for cat,k,n,label in CATALOG}
@lru_cache(maxsize=64)
def find_assets(cat,subset,query):
    words=normalized(query).split()
    # Keep Zed's on-character copy in the library for existing scenes.
    return tuple(k for group,k,ob,label in CATALOG if group==cat and k!='OB68' and
                 (subset=='All' or GROUPS[k]==subset) and all(t in ASSET_TEXT[k] for t in words))

class DE_PG_card(bpy.types.PropertyGroup):
    left:StringProperty()
    right:StringProperty()
    left_tip:StringProperty()
    right_tip:StringProperty()

def refresh_assets(st,c):
    _views.clear()
    cat=st.category
    keys=find_assets(cat,getattr(st,'filter_'+cat),getattr(st,'search_'+cat))
    if st.alphabetical:keys=sorted(keys,key=lambda k:normalized(name_of(k)))
    st.row=-1
    st.cards.clear()
    if not len(st.slot):st.slot.add()
    stride=1 if st.details else 2
    for i in range(0,len(keys),stride):
        item=st.cards.add()
        item.left=keys[i]
        item.left_tip=INDEX[keys[i]][2]
        if stride==2 and i+1<len(keys):
            item.right=keys[i+1]
            item.right_tip=INDEX[keys[i+1]][2]
    st.total=len(keys)
    if c and c.area:c.area.tag_redraw()

def refresh_motion(self,context):
    self.clip_page=0

_views={}
_keys=[]

class DE_PG_browser(bpy.types.PropertyGroup):
    category:EnumProperty(name='Browse',items=[(k,v,v)for k,v in CATS.items()],default='C',update=refresh_assets)
    cards:CollectionProperty(type=DE_PG_card,options={'SKIP_SAVE'})
    total:IntProperty(default=0,options={'SKIP_SAVE'})
    row:IntProperty(default=-1,options={'SKIP_SAVE'})
    slot:CollectionProperty(type=DE_PG_card,options={'SKIP_SAVE'})
    alphabetical:BoolProperty(name='Sort by name',description='Sort A to Z. Turn off to restore game order',default=False,update=refresh_assets)
    details:BoolProperty(name='List with names',description='Switch between a two-column gallery and larger text labels',update=refresh_assets)
    filter_C:EnumProperty(name='Character type',items=groups_for('C'),update=refresh_assets)
    filter_I:EnumProperty(name='Item type',items=groups_for('I'),update=refresh_assets)
    filter_T:EnumProperty(name='Texture type',items=groups_for('T'),update=refresh_assets)
    filter_B:EnumProperty(name='Location',items=groups_for('B'),update=refresh_assets)
    search_C:StringProperty(name='Find characters',options={'TEXTEDIT_UPDATE'},update=refresh_assets)
    search_I:StringProperty(name='Find items',options={'TEXTEDIT_UPDATE'},update=refresh_assets)
    search_T:StringProperty(name='Find textures',options={'TEXTEDIT_UPDATE'},update=refresh_assets)
    search_B:StringProperty(name='Find backgrounds',options={'TEXTEDIT_UPDATE'},update=refresh_assets)
    room:BoolProperty(name='Original room coordinates',default=False,description='Use the game world position. Otherwise place the room floor reference at the 3D cursor, keeping the camera angle and focal length')
    clips:StringProperty(name='Search motions',options={'TEXTEDIT_UPDATE'},update=refresh_motion)
    only:BoolProperty(name='Selected character only',default=True,update=refresh_motion)
    clip_page:IntProperty(min=0)
    fit:BoolProperty(name='Fit timeline',default=True,description='Start at frame 1 and set the playback range. Otherwise insert at the current frame')
    floor:BoolProperty(name='Ground feet',default=True,description='Estimate vertical contact from the lowest vertex at each source key. Disable for airborne motion')

def attach_skin(r,collection):
    m=r.get('DE skin')
    if not m or m.parent!=r:return
    shoulders=r.data.collections.get('Shoulders')
    if shoulders:shoulders.is_visible=True
    if m.name not in collection.objects:collection.objects.link(m)
    # Native drag can link widget dependencies as regular scene objects.
    # Limit cleanup to this imported rig's own unshared widget objects.
    for p in r.pose.bones:
        w=p.custom_shape
        if w and w.name.startswith('WGT  /') and w.name in collection.objects:
            collection.objects.unlink(w)
    if r.asset_data:r.asset_clear()

def library_file(cat,slug):
    return 'A' if cat=='T' and slug.startswith('art_') else cat

def append_asset(context,slug,position):
    if not setup.current:raise RuntimeError('Choose the Dark Earth folder first.')
    cat,name,label=INDEX[slug]
    path=LIB/(library_file(cat,slug)+'.blend')
    with bpy.data.libraries.load(str(path),link=False) as (src,dst):
        if name not in src.objects:raise KeyError(name)
        dst.objects=[name]
    ob=dst.objects[0]
    # The catalog can change independently of the locally built library.
    ob['DE category']=GROUPS[slug]
    collection=context.collection or context.scene.collection
    if collection.library or collection.hide_viewport or context.view_layer.active_layer_collection.exclude:
        collection=context.scene.collection
    collection.objects.link(ob)
    parts=[ob]
    if cat=='C':
        m=ob.get('DE skin')
        if not m or m.type!='MESH' or m.parent!=ob or m.library or m.data.library or ob.data.library:
            raise RuntimeError('Could not load a local rig and skin together')
        attach_skin(ob,collection)
        if slug in guardians.GUARDS and guardians.MAPPING not in m.data:
            guardians.set_shins(m,True,LIB)
        if not any(mod.type=='ARMATURE' and mod.object==ob for mod in m.modifiers):
            raise RuntimeError('Skin has no matching armature')
        parts.append(m)
    if ob.asset_data:ob.asset_clear()
    if cat=='I':
        item_frames.place(ob)
        if name!=label:
            ob.name=label
            ob['Catalog name']=name_of(slug)
    if cat=='B':cameras.orient(ob)
    ob.location=position
    sp=context.space_data
    if sp and sp.type=='VIEW_3D':
        if sp.local_view:
            for obj in parts:obj.local_view_set(sp,True)
        if not sp.show_object_viewport_mesh:sp.show_object_viewport_mesh=True
        if sp.shading.type=='SOLID' and sp.shading.color_type=='MATERIAL':sp.shading.color_type='TEXTURE'
    context.view_layer.update()
    if cat=='C':
        shoulders.setup(context,ob)
        feet.fit(ob)
    return ob

def ground_offset(o):
    basis=o.matrix_basis.to_3x3()
    return -min((basis@v.co).z for v in o.data.vertices)

def new_ids():
    db=bpy.data
    return {i for seq in (db.objects,db.armatures,db.meshes,db.materials,db.images,db.cameras) for i in seq}

class DE_OT_drop(bpy.types.Operator):
    bl_idname="de.drop"
    bl_label="Place Dark Earth asset"
    bl_description="Drag into the viewport. Release to place, or press Esc to cancel"
    bl_options={'UNDO','BLOCKING'}
    slug:StringProperty(options={'SKIP_SAVE'})

    def invoke(self,c,event):
        if event.type!='LEFTMOUSE' or event.value!='PRESS' or c.mode!='OBJECT':
            return {'CANCELLED'}
        if self.slug not in INDEX:return {'CANCELLED'}
        self.ob=None
        self.added=set()
        c.workspace.status_text_set(INDEX[self.slug][2]+'     •     Release to place     •     Esc to cancel')
        c.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def position(self,c,event):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d,region_2d_to_vector_3d,region_2d_to_location_3d
        from mathutils import Vector
        x,y=event.mouse_x,event.mouse_y
        def inside(q):return q.x<=x<q.x+q.width and q.y<=y<q.y+q.height
        if c.area.type!='VIEW_3D':return None
        if any(inside(q) for q in c.area.regions if q.type in {'UI','TOOLS','HEADER','TOOL_HEADER','ASSET_SHELF','ASSET_SHELF_HEADER'} and q.height>1 and q.width>1):return None
        reg=next((q for q in c.area.regions if q.type=='WINDOW' and inside(q)),None)
        if not reg:return None
        xy=(x-reg.x,y-reg.y)
        rv=reg.data or c.space_data.region_3d
        # Project onto the fixed world floor. In an elevation view or
        # above the horizon, use the plane through the world origin for
        # depth. Camera setup is a separate, explicit action.
        view=rv.view_rotation@Vector((0.,0.,-1.))
        if abs(view.z)>=.065:
            origin=region_2d_to_origin_3d(reg,rv,xy)
            direction=region_2d_to_vector_3d(reg,rv,xy)
            if abs(direction.z)>.002:
                distance=-origin.z/direction.z
                if not rv.is_perspective or 0<distance<max(rv.view_distance*10,20):
                    result=origin+distance*direction
                    result.z=0.
                    return result
        result=region_2d_to_location_3d(reg,rv,xy,Vector((0.,0.,0.)))
        result.z=0.
        return result

    def cancel(self,c):
        c.workspace.status_text_set(None)
        if self.added:
            # Only IDs created synchronously by this one preview.
            bpy.data.batch_remove(ids=list(self.added))
            self.added.clear()
        if c.area:c.area.tag_redraw()

    def modal(self,c,event):
        if event.type in {'ESC','RIGHTMOUSE','WINDOW_DEACTIVATE'} or c.mode!='OBJECT':
            self.cancel(c)
            return {'CANCELLED'}
        drop=event.type=='LEFTMOUSE' and event.value=='RELEASE'
        if event.type!='MOUSEMOVE' and not drop:return {'RUNNING_MODAL'}
        try:
            point=self.position(c,event)
            if point is None:
                if drop:
                    self.cancel(c)
                    return {'CANCELLED'}
                return {'RUNNING_MODAL'}
            if self.ob is None:
                before=new_ids()
                try:self.ob=append_asset(c,self.slug,point)
                finally:self.added=new_ids()-before
            if INDEX[self.slug][0] in ('I','T','B'):
                point.z=ground_offset(self.ob)
            self.ob.location=point
            c.area.tag_redraw()
            if drop:
                if INDEX[self.slug][0]=='B':
                    c.view_layer.update()
                    before=new_ids()
                    try:cameras.drop(c,self.ob)
                    finally:self.added.update(new_ids()-before)
                for obj in list(c.selected_objects):obj.select_set(False)
                self.ob.select_set(True)
                c.view_layer.objects.active=self.ob
                c.workspace.status_text_set(None)
                self.added.clear()
                return {'FINISHED'}
        except Exception as e:
            self.cancel(c)
            self.report({'ERROR'},str(e))
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

class DE_OT_boot(bpy.types.Operator):
    bl_idname='de.boot'
    bl_label='Switch Guardian shin material'
    bl_description='Toggle the original shin materials and the correction. P45 mirrors the left shin. P52, P54 and P55 use matching P50 boots'
    bl_options={'UNDO'}
    def execute(self,c):
        r=rig._actor(c);m=r and r.get('DE skin')
        if m and m.get('Asset ID') in guardians.GUARDS:
            try:guardians.set_shins(m,not m.data.get(guardians.ENABLED),LIB)
            except (ValueError,OSError) as exc:
                self.report({'ERROR'},str(exc))
                return {'CANCELLED'}
            return {'FINISHED'}
        if not m or m.get('Asset ID')!='P45' or len(m.data.polygons)!=656 or not m.data.uv_layers.get('Atlas'):
            self.report({'ERROR'},'This needs the unmodified P45 topology')
            return {'CANCELLED'}
        if m.data.users>1:m.data=m.data.copy()
        set_boot(m,BOOT,not m.get('DE mirrored boot',False))
        return {'FINISHED'}

class DE_OT_page(bpy.types.Operator):
    bl_idname='de.page'
    bl_label='Change page'
    value:IntProperty()
    def execute(self,c):
        st=c.window_manager.de_studio
        st.clip_page=self.value
        return {'FINISHED'}

class DE_OT_motion(bpy.types.Operator):
    bl_idname='de.motion'
    bl_label='Load motion'
    bl_options={'REGISTER','UNDO'}
    index:IntProperty(default=-1)
    @classmethod
    def description(cls,c,p):
        if p.index<0:return 'Return to the previous action, pose and IK settings'
        k,name,n,ms,*_=mo.CLIPS[p.index]
        kind=mo.clip_label(name)
        return (f"{k}  {ACTORS.get(k,'')}   ·   {kind}\n"
                f"{k}.CAN  /  {name}   ·   {n} keys   ·   {ms} ms")
    def execute(self,c):
        r=rig._actor(c)
        if not r:return {'CANCELLED'}
        st=c.window_manager.de_studio
        if self.index<0:
            mo.restore(r,c.scene)
        else:
            row=mo.CLIPS[self.index]
            try:mo.apply(r,c.scene,row,st.fit,st.floor)
            except Exception as exc:
                self.report({'ERROR'},str(exc))
                return {'CANCELLED'}
        c.view_layer.update()
        return {'FINISHED'}

@lru_cache(maxsize=32)
def find_clips(key,only,query):
    words=normalized(query).split()
    def matches(k,code):
        if only and k!=key:return False
        text=normalized(' '.join((k+'.CAN',code,ACTORS.get(k,''),mo.clip_label(code))))
        return all(word in text for word in words)
    return sorted([i for i,(k,code,*extra)in enumerate(mo.CLIPS) if matches(k,code)],key=lambda i:(mo.CLIPS[i][0]!=key,mo.CLIPS[i][0],mo.CLIPS[i][1]))

def pager(layout,st,field,items,step):
    pages=max(1,math.ceil(len(items)/step))
    page=min(getattr(st,field),pages-1)
    bar=layout.row(align=True)
    def arrow(i,icon):
        cell=bar.row(align=True);cell.enabled=0<=i<pages and i!=page
        op=cell.operator('de.page',text='',icon=icon);op.value=i
    arrow(0,'REW');arrow(page-1,'TRIA_LEFT')
    mid=bar.row(align=True);mid.alignment='CENTER';mid.label(text=f'{page+1} / {pages}    ·    {len(items):,}')
    arrow(page+1,'TRIA_RIGHT');arrow(pages-1,'FF')
    return items[page*step:page*step+step]

ICONS=None
def thumbnail(key):
    if key not in ICONS:
        try:ICONS.load(key,str(setup.current/'previews'/(key+'.png')),'IMAGE')
        except (RuntimeError,KeyError,OSError):return 0
    return ICONS[key].icon_id

def caption(key,detail=False):
    cat,_,title=INDEX[key]
    source=title.split('  ·  ')[-1].strip()
    if cat=='B':return (GROUPS[key][3:].strip(),source) if detail else (source,'')
    if cat=='T':
        display=source
        if source in INDEX:display=name_of(source).split(' · ')[0]
        if not detail:return ((source+' '+display).strip() if display!=source else source,'')
        return (display,source+'   ·   '+GROUPS[key] if source!=display else GROUPS[key])
    title=name_of(key)
    if detail:return title,key+'   ·   '+GROUPS[key]
    if cat=='I':
        # The two inventory name files serve different purposes. Use the
        # complete OBJDESCR name here, including the owner and any qualifier.
        if '_IM' in key:title=title.split(' · ',1)[-1]
        return key+' '+title,''
    short=title.split(' · ')[0]
    return (short if len(key)>5 else key+' '+short),''

def item_lines(key,width,details):
    # Wrap in the available tile, never replace an owner's name by a noun.
    title=caption(key,details)[0]
    return textwrap.wrap(title,width=max(10,int((width-22)/6.7)),
                         break_long_words=False,break_on_hyphens=False)

# Give each visible tile its own Blender hit area. Layout is driven by the
# preview and caption. There are no per-column rows or filters to resize.
_TILE_HEIGHT=.01
def tile(layout,st,name):
    holder=layout.column(align=True)
    # Collapse the list's built-in chrome. Only the preview and caption
    # are sized in UI units. Blender still identifies the tile under the mouse.
    holder.scale_y=_TILE_HEIGHT
    holder.template_list('DE_UL_tile',name,st,'slot',st,'row',rows=1,maxrows=1,sort_lock=True)

def line(parent,height):
    part=parent.row(align=True)
    part.scale_y=height/_TILE_HEIGHT
    return part

def gallery(layout,c,st):
    state=_views.setdefault(c.region.as_pointer(),{'start':0,'hover':''})
    lines=2 if c.region.height/c.preferences.system.ui_scale<635 else 3
    count=min(len(st.cards),lines+int(st.details))
    limit=len(st.cards)-count
    state['start']=min(state['start'],limit)
    state['limit']=limit
    state['count']=count
    state['tiles']={}
    state['labels']={}
    usable=max(100.,c.region.width/c.preferences.system.ui_scale-62.)
    if limit:
        # Blender stretches ui_units_x in a row. Reserve a constant track in
        # UI pixels, accounting for the N-panel margins, tabs and column gap.
        split=layout.split(factor=1.-23./usable,align=False)
        grid=split.column(align=False)
        scroll=split.column(align=True)
    else:grid=layout.column(align=False)
    width=usable-(23 if limit else 0)
    if st.details:width*=.64
    elif st.total>1:width=(width-8)/2
    height=-.70
    for i in range(count):
        if i:grid.separator(factor=1.4)
        r=grid.split(factor=.5,align=False) if not st.details and st.total>1 else grid.row()
        card=st.cards[state['start']+i]
        rows=1
        for j,key in enumerate((card.left,card.right)):
            if not key:
                if not st.details and st.total>1:r.column().separator(factor=.1)
                break
            name='tile'+str(2*i+j)
            state['tiles'][name]=key
            if st.category=='I':
                labels=item_lines(key,width,st.details)
                state['labels'][name]=labels
                rows=max(rows,len(labels))
            tile(r,st,name)
        height+=max(3.65,1.8+rows*.96) if st.details else 6.30+(rows-1)*.86
    if limit:
        size=max(.85,height*count/len(st.cards))
        state['travel']=height-size
        state['thumb']=size
        tile(scroll,st,'bar')
    layout.separator(factor=1.2)

class DE_UL_tile(bpy.types.UIList):
    def draw_item(self,c,layout,data,item,icon,active_data,active_propname,index):
        state=_views[c.region.as_pointer()]
        col=layout.column(align=True)
        if self.list_id=='bar':
            top=state['travel']*state['start']/state['limit']
            bottom=state['travel']-top
            if top>.01:line(col,top).label(text='')
            thumb=line(col,state['thumb'])
            thumb.enabled=False
            thumb.progress(factor=1.,type='BAR',text='')
            if bottom>.01:line(col,bottom).label(text='')
            return
        key=state['tiles'][self.list_id]
        hot=state['hover']==self.list_id
        def caption_line(row,title):
            if hot:
                row.enabled=False
                row.progress(type='BAR',factor=1.,text=title)
            else:row.label(text=title)
        def preview(cell):
            i=thumbnail(key)
            if i:cell.template_icon(icon_value=i,scale=1)
            else:cell.label(text=key,icon='IMAGE_DATA')
        if data.details:
            split=col.split(factor=.36,align=True)
            preview(line(split,3.05))
            meta=split.column(align=True)
            title,sub=caption(key,True)
            for text in state['labels'].get(self.list_id,[title]):
                caption_line(line(meta,.96),text)
            if data.category=='I':sub=key+' · '+GROUPS[key]
            hint=line(meta,1.1);hint.active=False;hint.label(text=sub)
        else:
            preview(line(col,4.75))
            for i,text in enumerate(state['labels'].get(self.list_id,[caption(key)[0]])):
                label=line(col,.86 if i else .96);label.alignment='CENTER'
                caption_line(label,text)
    def draw_filter(self,c,layout):
        pass

class DE_PT_updates(bpy.types.Panel):
    bl_label='Updates'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category=bl_info['name']
    bl_order=0
    @classmethod
    def poll(cls,c):return c.mode=='OBJECT'
    def draw(self,c):
        updates.draw(self.layout, compact=True)

class DE_PT_assets(bpy.types.Panel):
    bl_label='Asset browser'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category=bl_info['name']
    bl_order=1
    @classmethod
    def poll(cls,c):return c.mode=='OBJECT'
    def draw_header_preset(self,c):
        if setup.current and not setup.job:
            back=setup.show_settings
            self.layout.operator('de.settings',text='Assets' if back else 'Settings',
                                 icon='BACK' if back else 'PREFERENCES',emboss=False)
    def draw(self,c):
        st=c.window_manager.de_studio
        layout=self.layout
        if not setup.current or setup.job or setup.show_settings:
            setup.draw(layout)
            return
        equipment.draw(layout, c)
        cat=st.category
        col=layout.column(align=True)
        for group in ('CI','TB'):
            row=col.row(align=True);row.scale_y=1.18
            for key in group:row.prop_enum(st,'category',key)
        kind='filter_'+cat
        if cat=='B':
            layout.prop(st,kind,text='',icon='WORLD')
        else:
            col=layout.column(align=True)
            choices=['All']+BUCKETS[cat]
            for i in range(0,len(choices),2):
                row=col.row(align=True)
                for key in choices[i:i+2]:row.prop_enum(st,kind,key)
        bar=layout.row(align=True)
        bar.prop(st,'search_'+cat,text='',placeholder='Search '+CATS[cat].lower(),icon='VIEWZOOM')
        bar.prop(st,'alphabetical',text='',icon='SORTALPHA',toggle=True)
        bar.prop(st,'details',text='',icon='ALIGN_JUSTIFY' if not st.details else 'GRID',toggle=True)
        if st.total:
            n=st.total
            layout.label(text=f'{n:,} '+(KIND_LABEL[cat] if n==1 else CATS[cat].lower())+'   ·   Drag into view',icon='MOUSE_LMB')
            gallery(layout,c,st)
        else:
            layout.label(text='No matches',icon='INFO')
            layout.operator('de.clear_search',icon='LOOP_BACK')
        cameras.draw(layout,c)

class DE_OT_clear_search(bpy.types.Operator):
    bl_label='Clear filters'
    bl_idname='de.clear_search'
    def execute(self,c):
        st=c.window_manager.de_studio
        setattr(st,'search_'+st.category,'')
        setattr(st,'filter_'+st.category,'All')
        return {'FINISHED'}

class DE_PT_clips(bpy.types.Panel):
    bl_label='Animations'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category=bl_info['name']
    bl_order=2
    @classmethod
    def poll(cls,c):return bool(setup.current and c.mode in {'OBJECT','POSE'})
    def draw(self,c):
        r=rig._actor(c)
        layout=self.layout
        if not r:
            layout.label(text='Select a character or rig',icon='ARMATURE_DATA');return
        st=c.window_manager.de_studio
        owner=mo.owner(r)
        key=r.get('Asset ID',owner)
        layout.label(text=('' if st.only else 'Apply to  ')+key+'  '+ACTORS.get(key,r.name),icon='ARMATURE_DATA')
        layout.prop(st,'only')
        layout.prop(st,'clips',text='',icon='VIEWZOOM',placeholder='Character, clip or motion')
        hits=find_clips(owner,st.only,st.clips)
        if hits:
            keys=pager(layout,st,'clip_page',hits,6)
            # Keep each source heading with its clips, including when a
            # page starts halfway through a character's archive.
            last=None
            for i in keys:
                k,name,n,ms,*_=mo.CLIPS[i]
                if k!=last:
                    if not st.only:
                        layout.label(text=k+'.CAN  ·  '+ACTORS.get(k,'').split(' · ')[0],icon='FILE')
                    col=layout.column(align=True)
                    col.scale_y=1.12
                    last=k
                txt=f'{name}   ·   {mo.clip_label(name)}   {ms/1000:.2f} s'
                col.operator('de.motion',text=txt,icon='ACTION',depress=r.get('DE clip')==name).index=i
        elif st.only and not find_clips(owner,True,''):
            layout.label(text='No matching archive',icon='INFO')
            layout.label(text='Turn the filter off to retarget')
        elif st.only and find_clips(owner,False,st.clips):
            layout.label(text='Uncheck the filter to see other rigs',icon='INFO')
        else:layout.label(text='No matching clips')
        if not st.only:layout.label(text='Shared bones only across rigs',icon='INFO')
        opts=layout.row(align=True);opts.prop(st,'fit')
        if owner!='P92':opts.prop(st,'floor')
        if 'DE before' in r:
            playing=c.screen.is_animation_playing
            row=layout.row(align=True);row.scale_y=1.2
            row.operator('screen.animation_play',text='Pause' if playing else 'Play',icon='PAUSE' if playing else 'PLAY')
            row.operator('de.motion',text='Restore pose',icon='LOOP_BACK').index=-1

class DE_OT_tile(bpy.types.Operator):
    bl_idname='de.tile'
    bl_label='Dark Earth asset gallery'
    bl_options={'INTERNAL'}
    @classmethod
    def poll(cls,c):
        return bool(c.area and c.area.type=='VIEW_3D' and c.region and c.region.type=='UI' and
                    c.mode=='OBJECT' and c.ui_list and c.ui_list.bl_idname=='DE_UL_tile')
    def invoke(self,c,event):
        state=_views.get(c.region.as_pointer())
        if not state:return {'PASS_THROUGH'}
        name=c.ui_list.list_id
        if event.type=='MOUSEMOVE':
            if state['hover']!=name:
                state['hover']=name
                c.region.tag_redraw()
            return {'PASS_THROUGH'}
        if event.type=='LEFTMOUSE':
            if name=='bar':
                self.y=event.mouse_y
                self.start=state['start']
                self.units=state['travel']*20*c.preferences.system.ui_scale
                c.window_manager.modal_handler_add(self)
                return {'RUNNING_MODAL'}
            key=state['tiles'].get(name)
            if key:
                state['hover']=''
                c.region.tag_redraw()
                bpy.ops.de.drop('INVOKE_DEFAULT',slug=key)
            return {'FINISHED'}
        down=event.type=='WHEELDOWNMOUSE' or (event.type=='TRACKPADPAN' and event.mouse_y>event.mouse_prev_y)
        target=state['start']+(1 if down else -1)
        if not 0<=target<=state['limit']:return {'PASS_THROUGH'}
        state['start']=target
        c.region.tag_redraw()
        return {'FINISHED'}
    def modal(self,c,event):
        state=_views.get(c.region.as_pointer())
        if not state:return {'CANCELLED'}
        if event.type in {'ESC','RIGHTMOUSE','WINDOW_DEACTIVATE'}:
            state['start']=self.start
            c.region.tag_redraw()
            return {'CANCELLED'}
        if event.type=='MOUSEMOVE':
            step=round((self.y-event.mouse_y)*state['limit']/self.units)
            state['start']=max(0,min(self.start+step,state['limit']))
            c.region.tag_redraw()
        if event.type=='LEFTMOUSE' and event.value=='RELEASE':return {'FINISHED'}
        return {'RUNNING_MODAL'}

CLASSES=(setup.DE_OT_settings,updates.DE_OT_check_updates,setup.DE_OT_setup,setup.DE_OT_cancel_setup,setup.DE_Preferences,DE_OT_tile,DE_PG_card,DE_PG_browser,DE_OT_drop,DE_OT_boot,DE_OT_page,DE_OT_motion,cameras.DE_OT_camera,DE_OT_clear_search,DE_UL_tile,DE_PT_updates,DE_PT_assets,DE_PT_clips)

@persistent
def init_cards(_):
    # During add-on registration Blender restricts access to bpy.data.
    # The window manager is available even before loading a scene.
    wm=getattr(bpy.context,'window_manager',None)
    if wm and hasattr(wm,'de_studio'):refresh_assets(wm.de_studio,None)

def use_library(path):
    global LIB
    mo.select_library(path)
    LIB=path/'library'
    find_clips.cache_clear()
    ICONS.clear()
    _views.clear()

def register():
    global ICONS
    ICONS=bpy.utils.previews.new()
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.WindowManager.de_studio=PointerProperty(type=DE_PG_browser)
    updates.start(bl_info['version'])
    setup.start(use_library)
    equipment.register()
    shoulders.register()
    feet.register()
    rig.register()
    bpy.app.handlers.load_post.append(init_cards)
    init_cards(None)
    config=bpy.context.window_manager.keyconfigs.addon
    if config:
        km=config.keymaps.new(name='View2D Buttons List',space_type='EMPTY')
        for key in ('LEFTMOUSE','MOUSEMOVE','WHEELUPMOUSE','WHEELDOWNMOUSE','TRACKPADPAN'):
            binding=km.keymap_items.new('de.tile',key,'ANY' if key in {'TRACKPADPAN','MOUSEMOVE'} else 'PRESS',head=True)
            _keys.append((km,binding))

def unregister():
    global ICONS
    updates.cancel()
    setup.cancel()
    for km,binding in _keys:km.keymap_items.remove(binding)
    _keys.clear()
    _views.clear()
    if init_cards in bpy.app.handlers.load_post:bpy.app.handlers.load_post.remove(init_cards)
    rig.unregister()
    feet.unregister()
    shoulders.unregister()
    equipment.unregister()
    del bpy.types.WindowManager.de_studio
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
    if ICONS is not None:
        bpy.utils.previews.remove(ICONS)
        ICONS=None
