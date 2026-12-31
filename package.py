"""Create the Blender package from an explicit list of distributable files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parent
FILES=(
    '__init__.py', 'updates.py', 'updater.py', 'cameras.py', 'motions.py', 'rig_controls.py',
    'build_library.py', 'guardians.py', 'formats.py', 'thumbnails.py', 'setup.py', 'equipment.py',
    'shoulders.py', 'feet.py', 'follow.py', 'contact.py', 'bindings.json', 'boot.json', 'cameras.json', 'catalog.json',
    'groups.json', 'controls.blend', 'Read me.txt', 'item_frames.py', 'item_fits.json',
)

def package(output=None):
    import sys
    sys.path.insert(0,str(ROOT/'dark_earth'))
    from updater import package_info
    version='.'.join(map(str,package_info((ROOT/'dark_earth/__init__.py').read_bytes())['version']))
    if output is None:
        output=ROOT/'dist'/f'Dark-Earth-Studio-{version}.zip'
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
