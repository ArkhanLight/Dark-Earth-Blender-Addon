"""Integration checks with an already built Dark Earth Studio library.

Run from the checkout with blender --background --factory-startup --python-exit-code 1 --python tests/verify.py
"""
from pathlib import Path
import re
import sys
import bpy
import addon_utils

if not bpy.app.background:
    raise RuntimeError("Run these checks in a disposable background Blender.")
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
de=addon_utils.enable('dark_earth',default_set=True)
assert Path(de.__file__).resolve().parent==root/'dark_earth'
for panel in (de.DE_PT_updates, de.DE_PT_assets, de.DE_PT_clips, de.rig.DE_PT_cast_controls):
    assert panel.bl_category==de.bl_info['name']=='Dark Earth Studio'
assert de.DE_PT_updates.bl_label=='Updates'
assert de.DE_PT_updates.bl_order < de.DE_PT_assets.bl_order
assert de.DE_PT_updates.poll(bpy.context)
assert de.setup.current, 'Build the local library in Blender first.'
ctx=bpy.context
st=ctx.window_manager.de_studio
for category,total in zip('CITB',[103,118,1240,407]):
    st.category=category
    keys=de.find_assets(category,'All','')
    assert st.total==len(keys)==total
    assert all((de.setup.current/'previews'/(key+'.png')).is_file() for key in keys)
    assert sorted(k for group in de.BUCKETS[category]
                  for k in de.find_assets(category,group,''))==sorted(keys)
assert [len(de.find_assets('C', group, '')) for group in ('Humans','Animals','Creatures')]==[84,5,14]
assert de.find_assets('C','Creatures','P03')==('P03',)
assert not de.find_assets('C','Humans','P03')
assert 'P03' in de.find_assets('C','All','Arkhan')
assert de.find_assets('I','Weapons','zed thunderbolt')==('OB35',)
assert de.find_assets('I','All','OB68')==()
assert de.name_of('OB68')=="Zed's Thunderbolt (on Zed)"
assert de.caption('OB35')[0]=="OB35 Zed's Thunderbolt"
assert de.caption('OB66')[0]=="OB66 Lory's Thunderbolt"
assert de.caption('OBCHAR')[0]=='OBCHAR Cart'
for k in de.find_assets('I','All',''):
    for width in (92,134,300):
        for details in (False,True):
            assert ' '.join(de.item_lines(k,width,details))==de.caption(k,details)[0]
descriptions=Path(de.setup.game)/'datas/dialogue/us/OBJDESCR.TXT'
if descriptions.is_file():
    names={int(n):text.strip() for n,text in re.findall(
        r'^@(\d+)\n([^\n]+)',descriptions.read_text('cp1252'),re.M)}
    for i in range(1,100):
        assert de.name_of(f'OB{i:02}')==names[i],i
assert len(de.mo.CLIPS)==5855
for clip in de.mo.CLIPS:
    assert len(list(de.mo.read_clip(clip)))==clip[2]

def append(key):
    obj=de.append_asset(ctx,key,(0,0,0))
    assert obj['DE asset']==key
    return obj

assert append('P03')['DE category']=='Creatures'
for key in ('P52','P54','P55'):
    guard=append(key)
    ctx.view_layer.objects.active=guard
    mesh=guard['DE skin'].data
    def finish():
        return [(p.material_index, [tuple(mesh.uv_layers['Atlas'].data[i].uv)
                                    for i in p.loop_indices]) for p in mesh.polygons]
    corrected=finish()
    assert mesh[de.guardians.ENABLED]
    assert all('P50' in mesh.materials[corrected[i][0]].name for i in de.guardians.SHINS)
    assert 'FINISHED' in bpy.ops.de.boot()
    original=finish()
    changed={i for i,(a,b) in enumerate(zip(corrected,original)) if a!=b}
    assert changed==set(de.guardians.SHINS)
    assert 'FINISHED' in bpy.ops.de.boot()
    assert corrected==finish()
append('OB26')
append('sheet_P12')
plate=append('art_415')
cam=de.cameras.activate(ctx,plate,False)
assert ctx.scene.camera==cam and plate.parent==cam
rig=append('P92')
skin=rig['DE skin']
assert skin.parent==rig and skin.modifiers[0].object==rig
assert all(im.packed_file for im in bpy.data.images if im.source=='FILE' and im.name!='Render Result')
bpy.ops.object.select_all(action='DESELECT')
rig.select_set(True)
ctx.view_layer.objects.active=rig
bpy.ops.object.mode_set(mode='POSE')
bones=rig.pose.bones
board=bones['Root']
assert board['IK Tail']==board.id_properties_ui('IK Tail').as_dict()['default']==0.
assert bones['IK.Tail'].hide and all(not bones[f'Accessory.{i}'].hide for i in range(1,5))

def mesh():
    ob=skin.evaluated_get(ctx.evaluated_depsgraph_get())
    return [v.co.copy() for v in ob.data.vertices]

switches=0
for strength in (0,50,100):
    rig.de_follow_strength=strength
    for row in de.mo.CLIPS:
        if row[0]!='P92':
            continue
        de.mo.apply(rig,ctx.scene,row,fit=True,floor=True)
        assert not rig.animation_data.action['Ground contact']
        for frame in range(1,ctx.scene.frame_end+1):
            ctx.scene.frame_set(frame)
            for ik in (True,False):
                points=mesh()
                assert 'FINISHED' in bpy.ops.de_cast.limb_mode(limb='Tail',ik=ik)
                ctx.view_layer.update()
                assert board['IK Tail']==float(ik) and bones['IK.Tail'].hide!=ik
                assert max((a-b).length for a,b in zip(points,mesh(),strict=True))<.0004
                switches+=1
        de.mo.restore(rig,ctx.scene)
        ctx.view_layer.update()
        assert board['IK Tail']==0.
assert switches>0
print(f'Validated local library and {switches} matched P92 switches.')

# The snake uses two targets for each half of its body. Both button rows
# must match the evaluated pose without a tail physics overlay.
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.object.select_all(action='DESELECT')
rig=append('P91')
skin=rig['DE skin']
board=rig.pose.bones['Root']
rig.select_set(True)
ctx.view_layer.objects.active=rig
bpy.ops.object.mode_set(mode='POSE')
assert not de.rig.follow.parts(rig) and not rig.de_follow_strength
switches=0
for row in de.mo.CLIPS:
    if row[0]!='P91':
        continue
    de.mo.apply(rig,ctx.scene,row)
    for frame in range(1,ctx.scene.frame_end+1):
        ctx.scene.frame_set(frame)
        for limb in ('Body','Leg.R'):
            for ik in (True,False):
                points=mesh()
                assert 'FINISHED' in bpy.ops.de_cast.limb_mode(limb=limb,ik=ik)
                ctx.view_layer.update()
                assert board['IK '+limb]==float(ik)
                assert max((a-b).length for a,b in zip(points,mesh(),strict=True))<.001
                switches+=1
    de.mo.restore(rig,ctx.scene)
assert switches>0
ctx.scene.tool_settings.use_keyframe_insert_auto=True
for frame,ik in ((3,False),(8,True)):
    ctx.scene.frame_set(frame)
    assert 'FINISHED' in bpy.ops.de_cast.limb_mode(limb='Body',ik=ik)
for frame in range(1,11):
    ctx.scene.frame_set(frame)
    assert board['IK Body']==float(frame<3 or frame>=8)
print(f'Validated {switches} matched P91 switches and stepped mode keys.')
