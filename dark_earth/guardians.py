"""Reversible shin material for Guardians sharing P50's leg topology."""
import json
import bpy

GUARDS = {'P52', 'P54', 'P55'}
SHINS = (*range(59, 68), 90, *range(153, 162), 184)
MAPPING = 'DE Guardian shin mapping'
ENABLED = 'DE Guardian shins'


def prepare(mesh, donor):
    """Capture both mappings using only the two local meshes."""
    if len(mesh.polygons) != 656 or len(donor.polygons) != 656:
        raise ValueError('This correction needs the original Guardian mesh.')
    source = mesh.uv_layers.get('Atlas')
    target = donor.uv_layers.get('Atlas')
    if not source or not target:
        raise ValueError('The Atlas UV layer is missing.')
    slot = donor.polygons[SHINS[0]].material_index
    rows = []
    for i in SHINS:
        face, other = mesh.polygons[i], donor.polygons[i]
        if tuple(face.vertices) != tuple(other.vertices) or other.material_index != slot:
            raise ValueError('The Guardian shin topology has changed.')
        rows.append([i, list(face.vertices), face.material_index,
                     [list(source.data[j].uv) for j in face.loop_indices],
                     [list(target.data[j].uv) for j in other.loop_indices]])
    # Keep a reference in the mesh so a saved scene can switch back offline.
    mesh.materials.append(donor.materials[slot])
    mesh[MAPPING] = json.dumps([len(mesh.materials)-1, rows], separators=(',', ':'))


def set_shins(skin, enabled, library=None):
    if skin.get('Asset ID') not in GUARDS:
        raise ValueError('This correction is only for P52, P54 and P55.')
    mesh = skin.data
    if mesh.users > 1:
        mesh = skin.data = mesh.copy()
    if MAPPING not in mesh:
        # Libraries created before the correction still have the original UVs.
        if not library:
            raise ValueError('Choose the Dark Earth game folder first.')
        with bpy.data.libraries.load(str(library/'C.blend'), link=False) as (src, dst):
            dst.meshes = ['P50  ·  Skin']
        donor = dst.meshes[0]
        if not donor:
            raise ValueError('Rebuild the library to load the P50 boot material.')
        try:
            prepare(mesh, donor)
        finally:
            bpy.data.meshes.remove(donor)
    slot, rows = json.loads(mesh[MAPPING])
    layer = mesh.uv_layers.get('Atlas')
    if (not layer or len(mesh.polygons) != 656 or slot >= len(mesh.materials)
            or any(list(mesh.polygons[i].vertices) != indices or old >= len(mesh.materials)
                   for i, indices, old, _, _ in rows)):
        raise ValueError('The Guardian mesh or its materials have changed.')
    for i, _, old, original, corrected in rows:
        face = mesh.polygons[i]
        face.material_index = slot if enabled else old
        for loop, uv in zip(face.loop_indices, corrected if enabled else original):
            layer.data[loop].uv = uv
    mesh.update()
    mesh[ENABLED] = enabled
