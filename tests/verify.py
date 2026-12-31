"""Integration checks with an already built Dark Earth Studio library.

Run from the checkout with blender --background --factory-startup --python-exit-code 1 --python tests/verify.py
"""
from pathlib import Path
import sys
import bpy
import addon_utils

if not bpy.app.background:
    raise RuntimeError("Run these checks in a disposable background Blender.")
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
de=addon_utils.enable('dark_earth',default_set=True)
assert Path(de.__file__).resolve().parent==root/'dark_earth'
for panel in (de.DE_PT_assets, de.DE_PT_clips, de.rig.DE_PT_cast_controls):
    assert panel.bl_category==de.bl_info['name']=='Dark Earth Studio'
assert de.setup.current, 'Build the local library in Blender first.'
ctx=bpy.context
st=ctx.window_manager.de_studio
for category,total in zip('CITB',[103,119,1240,407]):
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
