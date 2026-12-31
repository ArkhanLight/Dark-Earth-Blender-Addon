"""Fetch the stable GitHub package in a helper process. No Blender imports."""
import ast
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys
import os
import urllib.error
import urllib.parse
import urllib.request
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED

REPO = 'ArkhanLight/Dark-Earth-Blender-Addon'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
MAX_SIZE = 32 * 1024 * 1024
REQUIRED = {'__init__.py', 'setup.py', 'rig_controls.py', 'motions.py',
            'cameras.py', 'build_library.py', 'formats.py', 'thumbnails.py',
            'bindings.json', 'catalog.json', 'boot.json', 'cameras.json',
            'groups.json', 'controls.blend', 'updater.py', 'updates.py', 'guardians.py',
            'equipment.py', 'shoulders.py', 'feet.py', 'follow.py', 'contact.py',
            'item_frames.py', 'item_fits.json'}


def version(text):
    if not re.fullmatch(r'v?\d{1,5}\.\d{1,5}(?:\.\d{1,5})?', text):
        raise ValueError('Expected a stable version number.')
    parts = [int(n) for n in text.removeprefix('v').split('.')]
    return tuple((parts + [0])[:3])


def label(number):
    if len(number) == 3 and number[2] == 0:
        number = number[:2]
    return '.'.join(map(str, number))


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if url.scheme != 'https' or url.hostname not in (
                'github.com', 'api.github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com'):
            raise ValueError('Unrecognized release download location.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    request = urllib.request.Request(url, headers={'User-Agent': 'Dark-Earth-Studio-Blender'})
    with urllib.request.build_opener(GitHubRedirect()).open(request, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('The release exceeds the download size limit.')
    return data


def package_info(source):
    for stmt in ast.parse(source).body:
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'bl_info'
                                                for t in stmt.targets):
            return ast.literal_eval(stmt.value)
    raise ValueError('Missing add-on information.')


def unpack(blob, destination, expected, blender):
    """Check all files before writing. Never import code from the release here."""
    with ZipFile(io.BytesIO(blob)) as archive:
        entries = archive.infolist()
        if len(entries) > 128 or sum(f.file_size for f in entries) > MAX_SIZE:
            raise ValueError('Unexpected package size.')
        files = {}
        for entry in entries:
            if entry.filename == 'dark_earth/' and entry.is_dir():
                continue
            match = re.fullmatch(r'dark_earth/([A-Za-z0-9_][A-Za-z0-9_ -]*\.(?:py|txt|json|blend))',
                                 entry.filename)
            if (not match or stat.S_ISLNK(entry.external_attr >> 16)
                    or match[1].casefold() in {key.casefold() for key in files}):
                raise ValueError('Unexpected file in the release ZIP.')
            name = match[1]
            data = archive.read(entry)
            if name.endswith('.py'):
                compile(data, name, 'exec')
            elif name.endswith('.json'):
                json.loads(data)
            files[name] = data
    if not REQUIRED.issubset(files) or not files['controls.blend']:
        raise ValueError('The new package is incomplete.')
    info = package_info(files['__init__.py'])
    if info.get('name') != 'Dark Earth Studio' or tuple(info.get('version', ())) != expected:
        raise ValueError('The package does not match the release version.')
    minimum = tuple(info['blender'])
    if minimum > blender:
        raise ValueError(f'This update needs Blender {label(minimum)} or later.')
    destination.mkdir()
    for name, data in files.items():
        (destination/name).write_bytes(data)


def check(folder, running, blender):
    release = json.loads(fetch(API, 1024 * 1024))
    tag = release['tag_name']
    latest = version(tag)
    if release['draft'] or release['prerelease']:
        raise ValueError('No stable release is available.')
    if latest <= running:
        return {'state': 'current', 'version': label(latest)}
    names = {f'Dark-Earth-Studio-{tag.removeprefix("v")}.zip'}
    if latest[2] == 0:
        names.add(f'Dark-Earth-Studio-{latest[0]}.{latest[1]}.zip')
    assets = [a for a in release['assets'] if a['name'] in names and a['state'] == 'uploaded']
    if len(assets) != 1:
        raise ValueError('No matching Blender ZIP on the latest release.')
    asset = assets[0]
    url = f'https://github.com/{REPO}/releases/download/{tag}/{asset["name"]}'
    if asset.get('browser_download_url') != url or not 0 < asset['size'] <= MAX_SIZE:
        raise ValueError('Unexpected GitHub release asset.')
    digest = asset.get('digest') or ''
    if not re.fullmatch('sha256:[0-9a-f]{64}', digest):
        raise ValueError('GitHub did not supply a SHA-256 checksum.')
    (folder/'download').write_text(label(latest), encoding='utf8')
    data = fetch(url, asset['size'])
    if len(data) != asset['size'] or digest != 'sha256:' + hashlib.sha256(data).hexdigest():
        raise ValueError('Download verification failed. Please retry.')
    unpack(data, folder/'dark_earth', latest, blender)
    return {'state': 'ready', 'version': label(latest)}


def install(folder, live, config, running, target):
    """Keep the live tree intact until the validated replacement is complete."""
    if live.name != 'dark_earth' or live.is_symlink() or live.parent != folder.parent:
        raise ValueError('Unexpected add-on installation path.')
    old = folder/'previous'
    staged = folder/'dark_earth'
    if (package_info((live/'__init__.py').read_bytes())['version'] != running
            or package_info((staged/'__init__.py').read_bytes())['version'] != target
            or target <= running):
        raise ValueError('Installed version changed. Restart Blender and check again.')
    source = [p for p in live.iterdir() if p.name != '__pycache__']
    if any(not p.is_file() or p.is_symlink() or p.suffix not in
           {'.py', '.json', '.blend', '.txt'} for p in source):
        raise ValueError('Extra files in the add-on folder. Use Install from Disk.')
    # This backup lives outside the scripts folder and the cached game library.
    backup = config/'previous-addon.zip'
    with ZipFile(folder/'backup.zip','w',compression=ZIP_DEFLATED) as z:
        for path in source:
            z.write(path, 'dark_earth/'+path.name)
    os.replace(folder/'backup.zip',backup)
    live.rename(old)
    try:
        staged.rename(live)
    except OSError:
        old.rename(live)
        raise


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    try:
        result = check(folder, version(sys.argv[2]), version(sys.argv[3]))
    except urllib.error.HTTPError as exc:
        msg = ('GitHub request limit reached. Try later.' if exc.code in (403, 429)
               else f'GitHub returned HTTP {exc.code}. Please retry later.')
        result = {'error': msg}
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        result = {'error': 'Could not reach GitHub. Check your connection.'}
    except (ValueError, KeyError, TypeError, BadZipFile, OSError, SyntaxError) as exc:
        result = {'error': str(exc)[:160] or 'Could not verify the release.'}
    (folder/'result.json').write_text(json.dumps(result), encoding='utf8')
