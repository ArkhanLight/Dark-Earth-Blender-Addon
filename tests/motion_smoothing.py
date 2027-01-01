"""Sampled hair and garment motion under irregular viewport and playback timing."""
import sys
from pathlib import Path
import bpy
from mathutils import Matrix, Vector

assert bpy.app.background
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dark_earth as de
from dark_earth import contact, follow

de.register()

# Constant speed must give the same lag regardless of timer intervals.
velocity = Vector((.21, -.18, .07))
tip = Vector((.11, -.04, 1.65))
history = []
time = 0.
for i in range(60):
    time += (.016, .031, .019, .025, .02)[i % 5]
    history.append((None, time, time, {'base':Matrix.Translation(velocity*time)}))
    if time < .5:
        continue
    for delay in (.068, .088, .128, .136):
        def sample(t):
            assert 0. <= t <= .37
            return follow._recent_pose(history, 'base', time - t)
        offset = follow._trail(sample, tip, delay)
        assert (offset + velocity * (.45 * delay)).length < 1e-6
assert follow._trail(lambda _: Matrix.Identity(4), tip, .088).length == 0.
assert follow._recent_pose(history, 'base', -1.) == history[0][-1]['base']
# Alternating noise at consecutive sample ticks cancels.
def alternating(t):
    x = (-1)**round(t / (.45 * .068))
    return Matrix.Translation((x, 0, 0))
assert follow._trail(alternating, tip, .068).length < 1e-6

# Upgrading old collision graphs doesn't move the modifier in the stack,
# change visibility, touch keyframes or recreate the graphs every frame.
c = bpy.context
rig = de.append_asset(c, 'P02', (0,0,0))
rig.de_hair_collision = True
rig.de_clothing_collision = True
skin = rig['DE skin']
mods = [m for m in skin.modifiers if m.type == 'NODES']
mods[0].node_group['solver'] = 'Hair contact 2'
mods[1].node_group['solver'] = 'Contact solver 1'
mods[0].show_render = False
mods[1].show_viewport = False
original = [m.as_pointer() for m in skin.modifiers]
follow._upgrade_strengths()
trees = [m.node_group for m in mods]
assert [t['solver'] for t in trees] == [contact.HAIR_SOLVER, contact.SOLVER]
assert [m.as_pointer() for m in skin.modifiers] == original
assert not mods[0].show_render and not mods[1].show_viewport
follow._upgrade_strengths()
assert trees == [m.node_group for m in mods]
de.unregister()
print("Verified continuous drag sampling, motion filtering and stable contact upgrades.")
