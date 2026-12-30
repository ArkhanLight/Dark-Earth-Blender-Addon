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
    global current,game,error,callback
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
    global error,job,progress,current,game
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
    if job:
        label,value=progress
        layout.label(text='Building the local library',icon='TIME')
        layout.progress(factor=max(0.,min(value,1.)),text=label if value>=0 else 'Checking files')
        layout.label(text='You can keep working in Blender.')
        layout.operator('de.cancel_setup',text='Cancel')
        return
    if current:
        layout.label(text='Local library ready',icon='CHECKMARK')
        layout.label(text=game,icon='FILE_FOLDER')
    else:
        layout.label(text='Choose your Dark Earth folder',icon='FILE_FOLDER')
        layout.label(text='English PC 1.1 with both discs.')
        layout.label(text='Keep Disk 2 inside the main folder')
        layout.label(text='if the discs are separate.')
    if error:
        warning=layout.column(align=True)
        warning.alert=True
        for line in textwrap.wrap(error,32):
            warning.label(text=line)
    layout.operator('de.setup',text='Change or rebuild library' if current else 'Choose game folder',icon='FILE_FOLDER')

class DE_OT_setup(bpy.types.Operator):
    bl_idname='de.setup'
    bl_label='Use Dark Earth folder'
    bl_description='Build a local library from the game files. Your game and open scene stay unchanged'
    directory:bpy.props.StringProperty(subtype='DIR_PATH')
    filter_folder:bpy.props.BoolProperty(default=True,options={'HIDDEN'})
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
