"""Create the Blender package from an explicit list of distributable files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parent
FILES=(
    '__init__.py', 'cameras.py', 'motions.py', 'rig_controls.py',
    'build_library.py', 'formats.py', 'thumbnails.py', 'setup.py',
    'bindings.json', 'boot.json', 'cameras.json', 'catalog.json',
    'groups.json', 'controls.blend', 'Read me.txt',
)

def package():
    output=ROOT/'dist'/'Dark-Earth-Studio-1.0.zip'
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output,'w',compression=ZIP_DEFLATED,compresslevel=9) as archive:
        for name in FILES:
            source=ROOT/'dark_earth'/name
            if name.endswith('.py'):
                compile(source.read_bytes(),name,'exec')
            archive.write(source,'dark_earth/'+name)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('Invalid ZIP')
    print(output)

if __name__=='__main__':
    package()
