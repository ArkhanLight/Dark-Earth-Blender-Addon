"""Item-local axes for new drops and the browser. Cached meshes stay in game space."""
import json
from pathlib import Path

from mathutils import Matrix, Quaternion, Vector

# Each profile stores independent drop and grip rotations in Blender WXYZ order.
# Contact and the optional original OME marker are in source mesh coordinates.
# View contains the preview camera's yaw, elevation and screen roll in degrees.
FITS = json.loads(Path(__file__).with_name('item_fits.json').read_bytes())
FRAME = 'DE item frame'
PREVIEW_MARKER = '.item-views-v2'
IDENTITY = (1, 0, 0, 0)


def drop_rotation(key):
    return Quaternion(FITS[key].get('drop', IDENTITY)).normalized().to_matrix()


def place(item):
    """Apply a rigid change of basis exactly once, without changing scale or UVs."""
    if FRAME in item or item['DE category'] == 'Doors':
        return
    turn = drop_rotation(item['DE asset'])
    frame = turn.to_4x4()
    if item['DE category'] != 'Weapons':
        points = [turn @ v.co for v in item.data.vertices]
        low = Vector(tuple(map(min, zip(*points))))
        high = Vector(tuple(map(max, zip(*points))))
        frame.translation = -(low + high) / 2
    if item.data.users > 1:
        item.data = item.data.copy()
    item.data.transform(frame)
    item.data.update()
    item.rotation_euler = (0, 0, 0)
    # Save the actual frame on this object so older drops and future changes of
    # display orientation can coexist in a scene and use the same hand poses.
    item[FRAME] = [*turn.to_quaternion(), *frame.translation]


def source_to_item(item):
    values = item.get(FRAME)
    if values is not None:
        frame = Quaternion(values[:4]).normalized().to_matrix().to_4x4()
        frame.translation = values[4:]
        return frame
    if 'Review ID' in item and 'Original pivot' in item:
        return Matrix.Translation(-Vector(item['Original pivot']))
    return Matrix.Identity(4)
