import base64
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import zipit


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.root / 'settings.json')})
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / 'report.txt'
        self.source.write_bytes(b'original bytes')
        self.target = self.root / 'out.zip'

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = zipit.main([str(self.source), '-o', str(self.target), *args])
        return code, out.getvalue(), err.getvalue()

    def test_verified_archive(self):
        code, out, err = self.invoke('--verify')
        self.assertEqual(code, 0, err)
        self.assertIn('ZIP verified', out)
        with zipfile.ZipFile(self.target) as archive:
            self.assertEqual(archive.read('report.txt'), b'original bytes')

    def test_crc_corruption(self):
        with zipfile.ZipFile(self.target, 'w', compression=zipfile.ZIP_STORED) as archive:
            archive.writestr('report.txt', b'original bytes')
        data = self.target.read_bytes().replace(b'original bytes', b'corrupt! bytes', 1)
        self.target.write_bytes(data)
        with self.assertRaises(zipfile.BadZipFile):
            zipit.verify_archive(self.target, [(self.source, 'report.txt', 14)])

    def test_manifest_size_mismatch(self):
        with zipfile.ZipFile(self.target, 'w') as archive:
            archive.writestr('report.txt', b'original bytes')
        with self.assertRaises(zipfile.BadZipFile):
            zipit.verify_archive(self.target, [(self.source, 'report.txt', 15)])

    def test_verification_failure_removes_output_and_skips_actions(self):
        with patch.object(zipit, 'verify_archive', side_effect=zipfile.BadZipFile('bad CRC')), \
                patch.object(zipit, 'copy_path') as copy, patch.object(zipit, 'reveal') as reveal:
            code, out, err = self.invoke('--verify', '--copy', '--reveal', '-q')
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('bad CRC', err)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.source.read_bytes(), b'original bytes')
        copy.assert_not_called()
        reveal.assert_not_called()

    def test_quiet_stdout_path_and_no_success_noise(self):
        with patch.object(zipit, 'copy_path') as copy, patch.object(zipit, 'reveal') as reveal:
            code, out, err = self.invoke('--quiet', '--verify', '--copy', '--reveal')
        self.assertEqual((code, out, err), (0, str(self.target) + '\n', ''))
        copy.assert_called_once_with(self.target)
        reveal.assert_called_once_with(self.target)

    def test_copy_failure_preserves_archive_and_quiet_path(self):
        with patch.object(zipit, 'copy_path', side_effect=RuntimeError('no desktop')):
            code, out, err = self.invoke('--copy', '--quiet', '--verify')
        self.assertEqual((code, out), (0, str(self.target) + '\n'))
        self.assertIn('clipboard copy failed', err)
        self.assertTrue(self.target.is_file())

    def test_dry_run_never_calls_post_actions(self):
        with patch.object(zipit, 'verify_archive') as verify, patch.object(zipit, 'copy_path') as copy, \
                patch.object(zipit, 'reveal') as reveal:
            code, out, err = self.invoke('--dry-run', '--quiet', '--copy', '--reveal', '--verify')
        self.assertEqual(code, 0, err)
        self.assertIn('Would create:', out)
        self.assertFalse(self.target.exists())
        for action in (verify, copy, reveal):
            action.assert_not_called()

    def test_windows_clipboard_unicode_and_metacharacters(self):
        path = str(self.root / "r\u00e9sum\u00e9 & $' report.zip")
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit.shutil, 'which', return_value='available'), \
                patch.object(zipit.subprocess, 'run') as run:
            zipit.copy_path(path)
        command = run.call_args.args[0]
        self.assertEqual(command[:4], ['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand'])
        script = base64.b64decode(command[4]).decode('utf-16-le')
        self.assertIn('Set-Clipboard -Value', script)
        self.assertIn(base64.b64encode(path.encode('utf-8')).decode('ascii'), script)
        self.assertNotIn(path, script)
        self.assertNotIn('shell', run.call_args.kwargs)

    def test_macos_clipboard(self):
        with patch.object(sys, 'platform', 'darwin'), patch.object(zipit.shutil, 'which', return_value='available'), \
                patch.object(zipit.subprocess, 'run') as run:
            zipit.copy_path(self.target)
        self.assertEqual(run.call_args.args[0], ['pbcopy'])
        self.assertEqual(run.call_args.kwargs['input'], str(self.target).encode('utf-8'))

    def test_linux_wayland_failure_falls_back_to_x11(self):
        with patch.object(sys, 'platform', 'linux'), patch.dict(os.environ, {'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0'}, clear=True), \
                patch.object(zipit.shutil, 'which', return_value='available'), \
                patch.object(zipit.subprocess, 'run', side_effect=[subprocess.TimeoutExpired('wl-copy', 10), None]) as run:
            zipit.copy_path(self.target)
        self.assertEqual([c.args[0][0] for c in run.call_args_list], ['wl-copy', 'xclip'])

    def test_headless_copy_is_actionable(self):
        with patch.object(sys, 'platform', 'linux'), patch.dict(os.environ, {}, clear=True), \
                patch.object(zipit.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Copy the archive path manually'):
                zipit.copy_path(self.target)
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
