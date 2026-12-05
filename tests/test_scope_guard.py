"""Tests for per-invocation broad and large archive confirmation."""
import contextlib
import io
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import zipit


class ScopeGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base / 'project'
        self.source.mkdir()
        self.file = self.source / 'data.txt'
        self.file.write_bytes(b'1234567890')
        self.target = self.base / 'out.zip'
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.base / 'settings.json')})
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, prompt=None, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = zipit.main(list(map(str, args)), confirmation_prompt=prompt)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_ordinary_folder_does_not_prompt(self):
        prompt = Mock(side_effect=AssertionError('unexpected confirmation'))
        self.invoke(self.source, '-o', self.target, prompt=prompt)
        prompt.assert_not_called()
        self.assertTrue(self.target.is_file())

    def test_explicit_home_cancelled_before_scan(self):
        prompt = Mock(return_value=False)
        with patch.object(Path, 'home', return_value=self.source), \
                patch.object(zipit, 'manifest') as scan:
            _, err = self.invoke(self.source, '-o', self.target, prompt=prompt, expected=1)
        scan.assert_not_called()
        self.assertIn('cancelled', err)
        self.assertIn('home/profile', prompt.call_args.args[0])
        self.assertFalse(self.target.exists())

    def test_implicit_and_dot_home_require_confirmation(self):
        old = Path.cwd()
        try:
            os.chdir(self.source)
            with patch.object(Path, 'home', return_value=self.source):
                for args in [[], ['.'], ['--quiet'], ['--dry-run']]:
                    with self.subTest(args=args):
                        prompt = Mock(return_value=False)
                        self.invoke(*args, '-o', self.target, prompt=prompt, expected=1)
                        prompt.assert_called_once()
                        self.assertFalse(self.target.exists())
        finally:
            os.chdir(old)

    def test_home_acceptance_does_not_double_prompt(self):
        prompt = Mock(return_value=True)
        with patch.object(Path, 'home', return_value=self.source), patch.object(zipit, 'LARGE_BYTES', 1):
            self.invoke(self.source, '-o', self.target, prompt=prompt)
        prompt.assert_called_once()
        self.assertTrue(self.target.is_file())

    def test_known_system_directory_before_scan(self):
        prompt = Mock(return_value=False)
        with patch.object(zipit, 'protected_paths', return_value={self.source: 'system container'}), \
                patch.object(zipit, 'manifest') as scan:
            self.invoke(self.source, '-o', self.target, prompt=prompt, expected=1)
        scan.assert_not_called()
        self.assertIn('system container', prompt.call_args.args[0])

    def test_known_path_subfolder_not_automatically_blocked(self):
        prompt = Mock(side_effect=AssertionError('unexpected confirmation'))
        with patch.object(zipit, 'protected_paths', return_value={self.source: 'system container'}):
            self.invoke(self.file, '-o', self.target, prompt=prompt)
        prompt.assert_not_called()

    def test_bytes_threshold_cancel_before_writing(self):
        prompt = Mock(return_value=False)
        with patch.object(zipit, 'LARGE_BYTES', 10), patch.object(zipfile, 'ZipFile') as writer:
            _, err = self.invoke(self.source, '-o', self.target, '--quiet', prompt=prompt, expected=1)
        writer.assert_not_called()
        prompt.assert_called_once()
        self.assertIn('10 B', prompt.call_args.args[0])
        self.assertIn('cancelled', err)
        self.assertFalse(self.target.exists())

    def test_entry_threshold_preview_cancelled(self):
        with patch.object(zipit, 'LARGE_ENTRIES', 2):
            prompt = Mock(return_value=False)
            out, _ = self.invoke(self.source, '-o', self.target, '--dry-run', prompt=prompt, expected=1)
        self.assertEqual(out, '')
        self.assertIn('2 entries', prompt.call_args.args[0])
        self.assertFalse(self.target.exists())

    def test_large_multi_file_aggregate_and_acceptance(self):
        other = self.base / 'other.txt'
        other.write_bytes(b'1234567890')
        prompt = Mock(return_value=True)
        with patch.object(zipit, 'LARGE_BYTES', 20):
            self.invoke(self.file, other, '-o', self.target, prompt=prompt)
        prompt.assert_called_once()
        with zipfile.ZipFile(self.target) as archive:
            self.assertEqual(set(archive.namelist()), {'data.txt', 'other.txt'})

    def test_exclusions_do_not_count_pruned_files(self):
        self.file.rename(self.source / 'data.log')
        (self.source / 'keep.txt').write_bytes(b'a')
        prompt = Mock(side_effect=AssertionError('unexpected confirmation'))
        with patch.object(zipit, 'LARGE_BYTES', 2):
            self.invoke(self.source, '-o', self.target, '--exclude', '*.log', prompt=prompt)
        prompt.assert_not_called()

    def test_noninteractive_refuses_even_quiet_mode(self):
        with patch.object(zipit, 'LARGE_BYTES', 1), patch.object(sys, 'stdin', io.StringIO('YES\n')):
            out, err = self.invoke(self.source, '-o', self.target, '-q', expected=1)
        self.assertEqual(out, '')
        self.assertIn('Interactive confirmation unavailable', err)
        self.assertIn('--confirm-large', err)
        self.assertFalse(self.target.exists())

    def test_one_shot_override_is_not_persisted(self):
        with patch.object(zipit, 'LARGE_BYTES', 1), patch.object(sys, 'stdin', io.StringIO('')):
            out, _ = self.invoke(self.source, '-o', self.target, '--confirm-large', '-q')
            self.assertEqual(out.strip(), str(self.target))
            self.invoke(self.source, '-o', self.base / 'second.zip', expected=1)
            self.invoke('settings', 'set', 'confirm-large', 'true', expected=2)
        self.assertFalse((self.base / 'second.zip').exists())
        self.assertFalse(zipit.config_path().exists())

    def test_terminal_requires_exact_yes(self):
        with patch.object(sys.stdin, 'isatty', return_value=True), contextlib.redirect_stderr(io.StringIO()):
            for value, expected in [('YES', True), ('yes', False), ('', False), ('y', False), ('NO', False)]:
                with self.subTest(value=value), patch('builtins.input', return_value=value):
                    self.assertEqual(zipit.terminal_confirmation('warning'), expected)
            with patch('builtins.input', side_effect=EOFError):
                self.assertFalse(zipit.terminal_confirmation('warning'))

    def test_windows_root_classification_and_names(self):
        roots = [PureWindowsPath('D:/'), PureWindowsPath('//server/share/')]
        self.assertTrue(all(zipit.volume_root(p) for p in roots))
        self.assertEqual(zipit.root_archive_name(roots[0]), 'drive-D')
        self.assertEqual(zipit.root_archive_name(roots[1]), 'share-server-share')
        prompt = Mock(return_value=False)
        with patch.object(zipit, 'protected_paths', return_value={}):
            guard = zipit.ArchiveScopeGuard(prompt=prompt)
            with self.assertRaisesRegex(ValueError, 'cancelled'):
                guard.before_scan(roots, PureWindowsPath('E:/backup.zip'))
        prompt.assert_called_once()
        for root in roots:
            with self.assertRaisesRegex(ValueError, 'explicit -o'):
                zipit.destination([root], None)

    def test_windows_system_container_on_other_drive(self):
        paths = [PureWindowsPath('D:/Windows'), PureWindowsPath('D:/Users'),
                 PureWindowsPath('D:/projects/Windows')]
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(zipit, 'protected_paths', return_value={}), \
                patch.object(zipit.os.path, 'ismount', return_value=False):
            self.assertEqual([path for path, _ in zipit.broad_sources(paths)], paths[:2])

    def test_guard_cancels_before_password_or_backend(self):
        with patch.object(zipit, 'LARGE_BYTES', 1), \
                patch.object(zipit, 'aes_backend') as backend, \
                patch.object(zipit, 'terminal_password') as password:
            self.invoke(self.source, '-o', self.target, '--encrypt',
                        prompt=Mock(return_value=False), expected=1)
        backend.assert_not_called()
        password.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_root_without_name_cannot_use_default_destination(self):
        with self.assertRaisesRegex(ValueError, 'POSIX filesystem root'):
            zipit.destination([PurePosixPath('/')], None)

    @unittest.skipUnless(sys.platform == 'win32', 'native Windows drive destination test')
    def test_windows_root_output_on_same_drive_rejected(self):
        root = Path(self.base.anchor)
        with self.assertRaisesRegex(ValueError, 'outside every selected root'):
            zipit.destination([root], self.target)

    def test_explorer_routes_confirmation_to_gui(self):
        # The desktop boundary marshals these callbacks to the UI thread.
        import ctypes
        confirm = Mock(return_value=False)
        password = Mock()
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(zipit, 'main', return_value=0) as main, \
                patch.object(zipit.desktop, 'run_progress', side_effect=lambda op: op(password, confirm)), \
                patch.object(ctypes, 'windll', create=True):
            self.assertEqual(zipit.explorer_selection('--explorer-zip', [str(self.source)]), 0)
        self.assertIs(main.call_args.kwargs['confirmation_prompt'], confirm)
        self.assertIs(main.call_args.kwargs['password_prompt'], password)
        self.assertNotIn('--confirm-large', main.call_args.args[0])

    def test_gui_defaults_to_no_and_checks_explicit_yes(self):
        box, dialog, parent = Mock(), Mock(), object()
        box.NO = 'no'
        box.askyesno.return_value = False
        self.assertFalse(zipit.desktop.ask_prompt('confirm', 'warning', parent, box, dialog))
        self.assertEqual(box.askyesno.call_args.kwargs['default'], 'no')
        self.assertIs(box.askyesno.call_args.kwargs['parent'], parent)
        box.askyesno.return_value = True
        self.assertTrue(zipit.desktop.ask_prompt('confirm', 'warning', parent, box, dialog))


if __name__ == '__main__':
    unittest.main()
