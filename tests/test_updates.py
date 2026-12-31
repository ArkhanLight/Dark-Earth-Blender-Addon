"""Local release fixtures, with no network or installed Blender required."""
from pathlib import Path
import hashlib
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'dark_earth'))
import updater

OLD = (1, 0, 0)
NEW = (1, 0, 1)
BLENDER = (5, 3, 1)


def release(extra=None, tag='v1.0.1'):
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name in sorted(updater.REQUIRED):
            data = (ROOT/'dark_earth'/name).read_bytes()
            if name == '__init__.py':
                info = updater.package_info(data)
                info.update(version=updater.version(tag), blender=BLENDER)
                data = ('bl_info = ' + repr(info)).encode()
            archive.writestr('dark_earth/'+name, data)
        if extra:
            archive.writestr(extra, b'')
    data = stream.getvalue()
    name = f'Dark-Earth-Studio-{tag.removeprefix("v")}.zip'
    asset = dict(state='uploaded', name=name, size=len(data),
                 digest='sha256:'+hashlib.sha256(data).hexdigest(),
                 browser_download_url=f'https://github.com/{updater.REPO}/releases/download/{tag}/{name}')
    return dict(tag_name=tag, draft=False, prerelease=False, assets=[asset]), data


class Updates(unittest.TestCase):
    def setUp(self):
        env = tempfile.TemporaryDirectory()
        self.addCleanup(env.cleanup)
        base = Path(env.name)
        self.live = base/'dark_earth'
        self.stage = base/'.update'
        self.config = base/'config'
        for path in (self.live, self.stage, self.config):
            path.mkdir()
        (self.live/'__init__.py').write_text('bl_info={"version":(1,0,0)}')
        (self.config/'location.json').write_text('test library')

    def check(self, info, blob, running=OLD, blender=BLENDER):
        with patch.object(updater, 'fetch', side_effect=[json.dumps(info).encode(), blob]):
            return updater.check(self.stage, running, blender)

    def test_install_and_backup(self):
        self.assertEqual(self.check(*release())['state'], 'ready')
        updater.install(self.stage, self.live, self.config, OLD, NEW)
        result = updater.package_info((self.live/'__init__.py').read_bytes())
        self.assertEqual(result['version'], NEW)
        with ZipFile(self.config/'previous-addon.zip') as archive:
            self.assertEqual(updater.package_info(archive.read('dark_earth/__init__.py'))['version'], OLD)
        self.assertEqual((self.config/'location.json').read_text(), 'test library')

    def test_rollback(self):
        self.check(*release())
        real = Path.rename
        def fail_second_move(src, dst):
            if src == self.stage/'dark_earth':
                raise PermissionError('File in use')
            return real(src, dst)
        with patch.object(Path, 'rename', fail_second_move), self.assertRaises(PermissionError):
            updater.install(self.stage, self.live, self.config, OLD, NEW)
        self.assertEqual(updater.package_info((self.live/'__init__.py').read_bytes())['version'], OLD)

    def test_first_release(self):
        self.assertEqual(updater.label(OLD), '1.0')
        self.assertEqual(updater.version('v1.0.0'), updater.version('1.0'))

    def test_two_part_release(self):
        result = self.check(*release(tag='v1.2'), running=(1, 1, 0))
        self.assertEqual(result, {'state': 'ready', 'version': '1.2'})
        self.assertEqual(updater.version(result['version']), (1, 2, 0))
        self.assertEqual(self.check(*release(tag='v1.2'), running=(1, 2, 0))['state'], 'current')

    def test_no_downgrade(self):
        for current in (NEW, (1, 0, 10)):
            self.assertEqual(self.check(*release(), running=current)['state'], 'current')
        self.assertFalse((self.stage/'dark_earth').exists())

    def test_validation(self):
        info, data = release()
        with self.assertRaises(ValueError):
            self.check(info, data, blender=(5, 2, 0))
        with self.assertRaises(ValueError):
            self.check(info, bytes(len(data)))
        with self.assertRaises(ValueError):
            self.check(*release('dark_earth/../outside.py'))
        for key in ('draft','prerelease'):
            with self.assertRaises(ValueError):
                self.check({**info,key:True}, data)
        info['assets'][0]['browser_download_url'] = 'https://example.com/other.zip'
        with self.assertRaises(ValueError):
            self.check(info, data)
        self.assertFalse((self.stage/'dark_earth').exists())


if __name__ == '__main__':
    unittest.main()
