"""Choose a game folder and build a private offline library in a second Blender."""
import bpy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap

HERE=Path(__file__).parent
VERSION=1
current=None
show_settings=False
game=''
error=''
job=None
callback=None
progress=('Checking game files',0.)

def config():
    return Path(bpy.utils.user_resource('CONFIG',path='dark_earth_studio',create=True))

def validate(path):
    required=['library/'+x+'.blend' for x in 'CITBA']
    required+=['clips.json','motion.bin','timing.bin','previews/P92.png']
    if not all((path/f).is_file() for f in required):
        raise ValueError('The local library is incomplete. Select the game folder again.')

def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D','PREFERENCES'}:
                area.tag_redraw()

def start(on_ready):
    global current,game,error,callback,show_settings
    show_settings=False
    callback=on_ready
    current=None
    game=error=''
    settings=config()/'location.json'
    if not settings.is_file():
        return
    try:
        info=json.loads(settings.read_text('utf8'))
        game=info['game']
        name=info['cache']
        if info.get('version')!=VERSION or not name.startswith('library_') or Path(name).name!=name:
            raise ValueError('Select your game folder to update the library.')
        folder=config()/name
        validate(folder)
        callback(folder)
        current=folder
    except (ValueError,TypeError,KeyError,OSError) as exc:
        error=str(exc)

def begin(path):
    global error,job,progress
    if job is not None:
        return
    root=Path(bpy.path.abspath(path)).expanduser().resolve()
    if not path or not root.is_dir():
        raise ValueError('Choose the main Dark Earth game folder.')
    stage=Path(tempfile.mkdtemp(prefix='library_',dir=config()))
    command=[bpy.app.binary_path,'--background','--factory-startup','--disable-autoexec',
             '--python-exit-code','1','--python',str(HERE/'build_library.py'),'--',str(root),str(stage)]
    try:
        with (stage/'build.log').open('wb') as log:
            process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except OSError:
        shutil.rmtree(stage,ignore_errors=True)
        raise
    job=process,stage,str(root)
    error=''
    progress=('Checking game files',0.)
    bpy.app.timers.register(poll,first_interval=.3,persistent=True)
    redraw()

def poll():
    global error,job,progress,current,game,show_settings
    if not job:
        return None
    proc,stage,source=job
    code=proc.poll()
    try:
        progress=json.loads((stage/'progress.json').read_text('utf8'))
    except (OSError,ValueError):
        pass
    if code is None:
        redraw()
        return .4
    job=None
    try:
        if code!=0 or progress[1]!=1.:
            raise ValueError(progress[0] if progress[1]<0 else 'Setup stopped before the library was ready.')
        validate(stage)
        settings=config()/'location.json'
        temp=stage/'location.tmp'
        temp.write_text(json.dumps(dict(cache=stage.name,game=source,version=VERSION)),'utf8')
        callback(stage)
        temp.replace(settings)
        old=current
        current,game=stage,source
        show_settings=False
        if old and old!=stage and old.parent==config() and old.name.startswith('library_') and (old/'progress.json').is_file():
            shutil.rmtree(old,ignore_errors=True)
    except Exception as exc:
        if current:
            callback(current)
        error=str(exc)
        try:
            shutil.copyfile(stage/'build.log',config()/'last_error.log')
        except OSError:
            pass
        shutil.rmtree(stage,ignore_errors=True)
    redraw()
    return None

def cancel():
    global job
    if bpy.app.timers.is_registered(poll):
        bpy.app.timers.unregister(poll)
    if job:
        proc,stage,_=job
        job=None
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        shutil.rmtree(stage,ignore_errors=True)

def draw(layout):
    from . import updates
    updates.draw(layout, compact=bool(job))
    if job:
        label,value=progress
        layout.label(text='Building the local library',icon='TIME')
        layout.progress(factor=max(0.,min(value,1.)),text=label if value>=0 else 'Checking files')
        layout.label(text='You can keep working in Blender.')
        layout.operator('de.cancel_setup',text='Cancel')
        return
    box=layout.box()
    box.label(text='Game folder',icon='FILE_FOLDER')
    if game:
        box.label(text=game,icon='CHECKMARK' if current else 'ERROR')
    hint=box.column(align=True)
    hint.label(text='Choose the main PC 1.1 folder with')
    hint.label(text='persos, objets, anm and datas.')
    hint.label(text='Keep Disk 2 inside if separate.')
    if error:
        warning=box.column(align=True)
        warning.alert=True
        for line in textwrap.wrap(error,32):
            warning.label(text=line)
    box.operator('de.setup',text='Choose game folder',icon='FILE_FOLDER')


class DE_OT_settings(bpy.types.Operator):
    bl_idname='de.settings'
    bl_label='Settings'
    bl_description='Switch between assets and the game folder and update settings'
    def execute(self,context):
        global show_settings
        show_settings=not show_settings
        redraw()
        return {'FINISHED'}


class DE_OT_setup(bpy.types.Operator):
    bl_idname='de.setup'
    bl_label='Use Dark Earth folder'
    bl_description='Build a local library from the game files. Your game and open scene stay unchanged'
    directory:bpy.props.StringProperty(subtype='DIR_PATH')
    filter_folder:bpy.props.BoolProperty(default=True,options={'HIDDEN'})
    @classmethod
    def poll(cls,context):
        from . import updates
        return not job and not updates.job and updates.state!='installed'

    def invoke(self,context,event):
        if game:
            self.directory=game+os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    def execute(self,context):
        try:
            begin(self.directory)
        except (OSError,ValueError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

class DE_OT_cancel_setup(bpy.types.Operator):
    bl_idname='de.cancel_setup'
    bl_label='Cancel library setup'
    def execute(self,context):
        cancel()
        redraw()
        return {'FINISHED'}

class DE_Preferences(bpy.types.AddonPreferences):
    bl_idname=__package__
    def draw(self,context):
        draw(self.layout)
