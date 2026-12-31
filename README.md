# Dark Earth Studio 1.2

A Blender add-on for exploring, posing and animating the cast of *Dark Earth* (1997). Drag a character into a scene, apply a motion, then frame the shot with a matching background and camera.

Feel free to join the Dark Earth Discord: https://discord.gg/jnpa9mYfhR

![Phedoria, Arkhan and Zed in Blender beside the Dark Earth character browser and Arkhan’s idle animation](docs/screenshots/character-browser.png)

## Install

You need **Blender 5.3** and a complete **English PC 1.1** installation of Dark Earth. Tested on Windows with Blender 5.3.1.

1. Download the **Dark-Earth-Studio** ZIP from the release assets. Leave it zipped.
2. In Blender, open **Edit → Preferences → Add-ons**. Choose **Install from Disk** in the top-right menu, select the ZIP and enable **Dark Earth Studio**.
3. In the 3D Viewport, switch to **Object Mode**, press **N** and open the **Dark Earth Studio** tab.
4. Click **Choose game folder** and select the main folder containing `persos`, `objets`, `anm` and `datas`. Keep the second disc under `Disk 2` if its files are separate.
5. Keep Blender open while it creates your local library. You can continue working. When the thumbnails appear, drag one into the viewport.

The game can stay closed. Setup runs locally with Blender's bundled Python and leaves your game files unchanged. Once built, the library works offline. To use another folder or rebuild, click **Settings** in the Asset browser header. Click **Assets** to go back without making changes.

## Inside Blender

Select a screenshot to see the controls at full size.

| Play a creature’s animation | Pose the Builders’ guard |
| :---: | :---: |
| [![The palace hall creature with Guard 01 selected in the animation browser](docs/screenshots/creature-animation.png)](docs/screenshots/creature-animation.png) | [![The guard mid-gesture with a dialogue clip selected and IK controls for both arms and legs](docs/screenshots/guard-pose.png)](docs/screenshots/guard-pose.png) |
| **Adjust fins, wings and tail** | **Frame a scene with the matching camera** |
| [![The underwater creature with IK controls for the fins and wings and FK rings along the tail](docs/screenshots/underwater-rig.png)](docs/screenshots/underwater-rig.png) | [![Arkhan and Zed in the palace corridor with the room’s 22.12 mm camera and background thumbnails](docs/screenshots/palace-camera.png)](docs/screenshots/palace-camera.png) |

## Updating

In Object Mode, open **Updates** above **Asset browser** and click **Check for updates** to check GitHub and automatically install a newer stable release. The button is also in Add-ons preferences. Blender needs **Allow Online Access** enabled for this action. There are no scheduled checks.

The updater checks the release ZIP against GitHub's SHA-256 digest and checks Blender compatibility before installation. It backs up the old add-on as `previous-addon.zip` in the local configuration folder. Save your work and restart Blender to activate an installed update. Your game folder setting and local library carry over.

## What's included

| Browser | With a complete game installation |
| --- | --- |
| Characters | 103 rigs spanning 84 humans, 5 animals and 14 creatures, including P03 |
| Items | 118 browsable weapons, props, doors and other objects |
| Textures | 1,240 sheets, portraits, video stills and other image planes |
| Backgrounds | 407 scenes with matching perspective cameras |
| Animations | 5,855 selectable clips with editable keyframes |

- **Hand equipment** · In Object Mode, select a character and an item together. Choose a hand in the Asset browser. Each hand has its own attachment checkbox and keyframe diamond. Clear the checkbox to release the item in place. Check it again to pick it up.
- **Item placement** · Browse full item names and clearer previews. New drops sit on the ground with their own orientation. Weapons and doors keep their original pivots. Other objects rotate around their centers.
- **Posing** · Use the FK and IK buttons to switch while matching the pose. Foot controls fit each boot or claw individually. Shoulder controls start visible on supported rigs. P92's tail starts in FK with four rotation rings. Switch to IK for a movable tip.
- **Physics** · Adjust hair, tail or clothing motion in Rig controls. Each slider starts at 0% and reaches full motion at 100%. Use the keyframe controls to animate strength and collision independently.
- **Body contact** · Enable **Hair collision** or **Clothing collision** under its strength slider to reduce clipping against the character’s body. No baking is needed. Tight bends and attachment seams can still intersect.
- **Guardian boots** · P52, P54 and P55 use the matching boot material from P50 on their shins. Select **Rig controls → Restore original shins** for the game materials, or **Use Guardian boots** to reapply the correction.
- **Animation** · Search by actor, clip ID or motion type. Clear **Selected character only** to transfer a clip using shared bones. Use **Restore pose** to return to the previous action and rig settings.
- **Cameras** · Drop a background to create its camera. Select **Set background & camera** for a fitted 4:3 shot. The background is a flat plate. Three camera matches use a substitute or an estimate.
- **Sharing** · Imported images are packed into the Blender file. Save the actions you want to keep. Motion labels are inferred from game codes. Clips reproduce joint motion in place and may need adjustments on a different character.

## Local data

This repository provides the add-on, custom rig controls, binding instructions and catalog metadata. The meshes, artwork, motion keys and thumbnails come from your own game files. Setup stores the generated library and chosen path under `dark_earth_studio` in Blender's user configuration directory. If setup fails, check `last_error.log` there and verify that both discs are available.

## Building the installable ZIP

Run `python package.py` from the repository root with Python 3.10 or later. The script packages only the listed add-on files. GitHub's automatic source archives have a different folder structure.

Use two-part release numbers for updates. For 1.2, the Git tag is `v1.2` and the package is `Dark-Earth-Studio-1.2.zip`. Keep `(1, 2, 0)` in Blender's add-on metadata so earlier updaters can verify the package.

Dark Earth Studio is an unofficial fan project. Dark Earth and its assets belong to their respective owners.
