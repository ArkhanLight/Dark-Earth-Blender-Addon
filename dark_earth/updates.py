"""One-click, user-initiated updates. Blender only touches the staged result."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time

import bpy
from . import setup, updater

HERE = Path(__file__).parent
running = ()
job = None
status = ''
state = 'idle'


def start(version):
    global running, state, status
    running = version
    state, status = 'idle', ''


def request():
    global job, state, status
    if job or state == 'installed' or setup.job:
        return
    if not bpy.app.online_access:
        raise ValueError('Enable Allow Online Access in Blender preferences to check GitHub.')
    if HERE.parent.resolve() != Path(bpy.utils.user_resource('SCRIPTS',path='addons')).resolve():
        raise ValueError('Use Install from Disk to update this copy.')
    folder = Path(tempfile.mkdtemp(prefix='.de-update-', dir=HERE.parent))
    try:
        process = subprocess.Popen(
            [sys.executable, '-I', '-B', str(HERE/'updater.py'), str(folder),
             updater.label(running), updater.label(bpy.app.version)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    job = process, folder, time.monotonic()
    state, status = 'busy', 'Checking GitHub…'
    bpy.app.timers.register(poll, first_interval=.2, persistent=True)
    setup.redraw()


def poll():
    global job, state, status
    if not job:
        return None
    proc, folder, started = job
    if proc.poll() is None:
        if time.monotonic()-started > 90 or not bpy.app.online_access:
            cancel()
            state, status = 'error', 'Update check stopped. Please retry.'
            setup.redraw()
            return None
        if (folder/'download').is_file() and status.startswith('Checking'):
            status = 'Downloading and verifying…'
            setup.redraw()
        return .25
    job = None
    try:
        if proc.returncode or not (folder/'result.json').is_file():
            raise ValueError('Update check failed. Please retry.')
        result = json.loads((folder/'result.json').read_text('utf8'))
        if 'error' in result:
            raise ValueError(result['error'])
        if result['state'] == 'current':
            state, status = 'current', 'No newer release available.'
        elif result['state'] == 'ready':
            if not bpy.app.online_access or setup.job:
                raise ValueError('Installation paused. Check again when ready.')
            updater.install(folder, HERE, setup.config(), running, updater.version(result['version']))
            state = 'installed'
            status = f"Installed {result['version']}. Restart Blender to activate it."
        else:
            raise ValueError('Unexpected update status.')
    except (OSError, ValueError, KeyError) as exc:
        state, status = 'error', str(exc)[:180]
    finally:
        # If both installation and rollback fail, preserve the original tree.
        if HERE.exists() or not (folder/'previous').exists():
            shutil.rmtree(folder, ignore_errors=True)
        else:
            status = 'Restore previous-addon.zip from the Dark Earth configuration folder.'
    setup.redraw()
    return None


def cancel():
    global job
    if bpy.app.timers.is_registered(poll):
        bpy.app.timers.unregister(poll)
    if job:
        proc, folder, _ = job
        job = None
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        shutil.rmtree(folder, ignore_errors=True)


class DE_OT_check_updates(bpy.types.Operator):
    bl_idname = 'de.check_updates'
    bl_label = 'Check for updates'
    bl_description = 'Check GitHub and automatically install a newer stable release. Restart Blender to activate it'

    @classmethod
    def poll(cls, context):
        return not job and not setup.job and state != 'installed'

    def execute(self, context):
        global state, status
        try:
            request()
        except (OSError, ValueError) as exc:
            state, status = 'error', str(exc)
            setup.redraw()
            return {'CANCELLED'}
        return {'FINISHED'}


def draw(layout, *, compact=False):
    box = layout.column(align=True) if compact else layout.box()
    if state != 'installed':
        box.operator('de.check_updates', icon='FILE_REFRESH')
    if not compact:
        box.label(text='Dark Earth Studio  ' + updater.label(running), icon='INFO')
    elif not status:
        return
    info = box.column(align=True)
    info.alert = state == 'error'
    info.active = bool(status)
    message = status or 'Automatically installs a newer release if available.'
    for line in textwrap.wrap(message, 33):
        info.label(text=line)
