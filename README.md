# Dark Earth Studio 1.0

A Blender add-on for exploring, posing and animating the cast of *Dark Earth* (1997). Drag a character into a scene, apply a motion, then frame the shot with a matching background and camera.

Feel free to join the Dark Earth Discord: https://discord.gg/jnpa9mYfhR

**[Download the Blender add-on](https://github.com/ArkhanLight/Dark-Earth-Blender-Addon/releases/download/v1.0.0/Dark-Earth-Studio-1.0.zip)** · [Full guide](dark_earth/Read%20me.txt) · [Releases](https://github.com/ArkhanLight/Dark-Earth-Blender-Addon/releases)

## Install

You need **Blender 5.3** and a complete **English PC 1.1** installation of Dark Earth. Tested on Windows with Blender 5.3.1.

1. Download **Dark-Earth-Studio-1.0.zip** from the release. Leave it zipped.
2. In Blender, open **Edit → Preferences → Add-ons**. Choose **Install from Disk** in the top-right menu, select the ZIP and enable **Dark Earth Studio**.
3. In the 3D Viewport, switch to **Object Mode**, press **N** and open the **Dark Earth** tab.
4. Click **Choose game folder** and select the main folder containing `persos`, `objets`, `anm` and `datas`. Keep the second disc under `Disk 2` if its files are separate.
5. Keep Blender open while it creates your local library. You can continue working. When the thumbnails appear, drag one into the viewport.

The game can stay closed. Setup runs locally with Blender's bundled Python and leaves your game files unchanged. Once built, the library works offline. To use another folder or rebuild, expand **Dark Earth Studio** in Add-ons preferences.

## What's included

| Browser | With a complete game installation |
| --- | --- |
| Characters | 103 rigs with editable meshes, custom controls and packed textures |
| Items | 119 weapons, props, doors and other objects |
| Textures | 1,240 sheets, portraits, video stills and other image planes |
| Backgrounds | 407 scenes with matching perspective cameras |
| Animations | 5,855 selectable clips with editable keyframes |

- **Posing** · Switch between FK and IK while matching the pose. Optional shoulder controls start hidden. P92's tail starts in FK with four rotation rings. Switch to IK for a movable tip.
- **Animation** · Search by actor, clip ID or motion type. Clear **Selected character only** to transfer a clip using shared bones. Use **Restore pose** to return to the previous action and rig settings.
- **Cameras** · Drop a background to create its camera. Select **Set background & camera** for a fitted 4:3 shot. The background is a flat plate. Three camera matches use a substitute or an estimate.
- **Sharing** · Imported images are packed into the Blender file. Save the actions you want to keep. Motion labels are inferred from game codes. Clips reproduce joint motion in place and may need adjustments on a different character.

## Local data

This repository provides the add-on, custom rig controls, binding instructions and catalog metadata. The meshes, artwork, motion keys and thumbnails come from your own game files. Setup stores the generated library and chosen path under `dark_earth_studio` in Blender's user configuration directory. If setup fails, check `last_error.log` there and verify that both discs are available.

## Building the installable ZIP

Run `python package.py` from the repository root with Python 3.10 or later. The script packages only the listed add-on files. GitHub's automatic source archives have a different folder structure.

Dark Earth Studio is an unofficial fan project. Dark Earth and its assets belong to their respective owners.
