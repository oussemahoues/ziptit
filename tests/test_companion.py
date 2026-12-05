import base64
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import zipit


class CompanionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / 'config' / 'settings.json'
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.cfg)})
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = zipit.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def make_zip(self, name='bundle.zip', entries=None):
        path = self.root / name
        with zipfile.ZipFile(path, 'w') as z:
            for member, data in entries if entries is not None else [('docs/a.txt', b'hello'), ('empty/', b'')]:
                z.writestr(member, data)
        return path

    def test_list_and_check_read_only(self):
        path = self.make_zip()
        out, _ = self.invoke('--list', path)
        self.assertIn('docs/a.txt', out)
        out, _ = self.invoke('--check', path, '-q')
        self.assertEqual(out.strip(), str(path))
        self.assertEqual(set(self.root.iterdir()), {path})

    def test_extract_new_folder_and_numbering(self):
        path = self.make_zip()
        out, _ = self.invoke('--extract', path, '-q')
        first = Path(out.strip())
        self.assertEqual(first, self.root / 'bundle')
        self.assertEqual((first / 'docs/a.txt').read_bytes(), b'hello')
        self.assertTrue((first / 'empty').is_dir())
        out, _ = self.invoke('--extract', path, '-q')
        self.assertEqual(Path(out.strip()), self.root / 'bundle-2')
        self.assertTrue(path.is_file())

    def test_extract_explicit_destination_and_preview(self):
        path = self.make_zip()
        dest = self.root / 'chosen'
        self.invoke('--extract', path, '-o', dest, '--dry-run')
        self.assertFalse(dest.exists())
        self.invoke('--extract', path, '-o', dest)
        self.invoke('--extract', path, '-o', dest, expected=1)
        self.assertEqual((dest / 'docs/a.txt').read_bytes(), b'hello')

    def test_batch_extract_and_clipboard(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip')
        with patch.object(zipit, 'copy_path') as copy, patch.object(zipit, 'reveal') as reveal:
            out, _ = self.invoke('--extract', a, b, a, '--copy', '--reveal', '-q')
        self.assertEqual(out.splitlines(), [str(a.with_suffix('')), str(b.with_suffix(''))])
        copy.assert_called_once_with(str(a.with_suffix('')) + '\n' + str(b.with_suffix('')))
        reveal.assert_called_once_with(a.with_suffix(''))
        self.assertFalse((self.root / 'a-2').exists())

    def test_batch_partial_failure_and_single_output_rule(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip', [('../escape', b'bad')])
        self.invoke('--extract', a, b, '-o', self.root / 'both', expected=2)
        self.invoke('--extract', b, a, expected=1)
        self.assertFalse(b.with_suffix('').exists())
        self.assertTrue((a.with_suffix('') / 'docs/a.txt').exists())
        self.assertFalse((self.root / 'escape').exists())

    def test_unsafe_names_and_conflicts(self):
        cases = [[('../escape', b'x')], [('/absolute', b'x')], [('C:/escape', b'x')],
                 [('NUL.txt', b'x')], [('a:stream', b'x')],
                 [('trailing. ', b'x')], [('a/../b', b'x')], [('a', b'x'), ('a/b', b'x')],
                 [('Dir/a', b'x'), ('dir/b', b'x')], [('a//b', b'x')],
                 [('caf\u00e9/a', b'x'), ('cafe\u0301/b', b'x')]]
        for i, members in enumerate(cases):
            with self.subTest(members=members):
                path = self.make_zip(f'bad{i}.zip', members)
                self.invoke('--extract', path, expected=1)
                self.assertFalse(path.with_suffix('').exists())

    def test_raw_backslash_entry_rejected(self):
        path = self.make_zip(entries=[('a/b', b'x')])
        path.write_bytes(path.read_bytes().replace(b'a/b', b'a\\b'))
        self.invoke('--extract', path, expected=1)
        self.assertFalse(path.with_suffix('').exists())

    def test_symlink_entry_rejected(self):
        info = zipfile.ZipInfo('link')
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        path = self.make_zip(entries=[(info, b'../outside')])
        self.invoke('--extract', path, expected=1)
        self.assertFalse(path.with_suffix('').exists())

    def test_crc_failure_cleans_partial_output(self):
        path = self.make_zip(entries=[('good', b'good'), ('bad', b'original bytes')])
        path.write_bytes(path.read_bytes().replace(b'original bytes', b'corrupt! bytes', 1))
        self.invoke('--check', path, expected=1)
        self.invoke('--extract', path, expected=1)
        self.assertFalse(path.with_suffix('').exists())
        self.assertTrue(path.is_file())

    def test_settings_defaults_set_unset_reset_and_validation(self):
        out, _ = self.invoke('settings')
        self.assertIn('Built-in', out)
        self.assertFalse(self.cfg.exists())
        self.invoke('settings', 'set', 'share', 'true')
        self.invoke('settings', 'set', 'level', '0')
        self.invoke('settings', 'set', 'level', '10', expected=1)
        self.invoke('settings', 'set', 'share', '1', expected=1)
        self.assertEqual(json.loads(self.cfg.read_text()), {'share': True, 'level': 0})
        self.invoke('settings', 'unset', 'share')
        self.assertEqual(json.loads(self.cfg.read_text()), {'level': 0})
        self.invoke('settings', 'reset')
        self.assertEqual(json.loads(self.cfg.read_text()), {})

    def test_settings_override_and_compression_level(self):
        src = self.root / 'project'
        src.mkdir()
        (src / 'file.txt').write_text('A' * 3000)
        (src / '.env').write_text('secret')
        self.invoke('settings', 'set', 'share', 'true')
        self.invoke('settings', 'set', 'quiet', 'true')
        self.invoke('settings', 'set', 'level', '0')
        out, err = self.invoke(src)
        with zipfile.ZipFile(out.strip()) as z:
            self.assertNotIn('project/.env', z.namelist())
            self.assertEqual(z.getinfo('project/file.txt').compress_size, 3005)
        out, _ = self.invoke(src, '--no-share', '--level', '9')
        with zipfile.ZipFile(out.strip()) as z:
            self.assertIn('project/.env', z.namelist())
            self.assertLess(z.getinfo('project/file.txt').compress_size, 100)
        self.invoke('--extract', out.strip())

    def test_invalid_config_recovery(self):
        self.cfg.parent.mkdir()
        self.cfg.write_text('{bad')
        self.invoke('--version')
        self.invoke(self.root, expected=1)
        self.invoke('settings', 'reset')
        self.assertEqual(zipit.load_settings(), {})

    def test_explorer_dispatch_mixed_selection(self):
        folder = self.root / 'Folder & x'
        folder.mkdir()
        file = self.root / 'a b.txt'
        file.write_text('content')
        with patch.object(sys, 'platform', 'linux'):
            self.invoke('--explorer-zip', folder, file)
        with zipfile.ZipFile(self.root / 'archive.zip') as z:
            self.assertEqual(set(z.namelist()), {'Folder & x/', 'a b.txt'})

    def test_explorer_dispatch_batch_extract(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip')
        with patch.object(sys, 'platform', 'linux'):
            self.invoke('--explorer-extract', a, b)
            self.invoke('--explorer-zip', expected=1)
        self.assertTrue((self.root / 'a/docs/a.txt').is_file())
        self.assertTrue((self.root / 'b/docs/a.txt').is_file())

    def test_explorer_registration_uses_owned_shortcuts_and_encoded_arguments(self):
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit.subprocess, 'run') as run:
            run.return_value.returncode = 0
            self.invoke('explorer', 'install')
        cmd = run.call_args.args[0]
        script = base64.b64decode(cmd[-1]).decode('utf-16-le')
        self.assertIn('zipit - ZIP selection.lnk', script)
        self.assertIn('zipit - Extract ZIPs.lnk', script)
        self.assertIn('Refusing to modify an unrelated shortcut', script)
        self.assertIn('GetFolderPath(\'SendTo\')', script)
        self.assertNotIn('shell', run.call_args.kwargs)


if __name__ == '__main__':
    unittest.main()
