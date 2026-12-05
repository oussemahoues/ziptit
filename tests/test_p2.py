"""Desktop boundary tests without requiring a real Windows desktop."""
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

import zipit
import zipit_desktop as desktop


class P2Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / 'config.json'
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.cfg)})
        env.start()
        self.addCleanup(env.stop)
        self.src = self.root / 'source.txt'
        self.src.write_bytes(b'hello world')
        self.dest = self.root / 'out.zip'

    def invoke(self, *args, expected=0, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = zipit.main(list(map(str, args)), **kwargs)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def make_zip(self, name, data=None):
        path = self.root / name
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('item.txt', data if data is not None else b'hello')
        return path

    def assert_clean(self):
        self.assertFalse(list(self.root.glob('.zipit-stage-*.partial')))

    def test_copy_file_copies_published_archive_not_text(self):
        self.invoke('settings', 'set', 'copy', 'true')
        def copied(paths):
            self.assertEqual(paths, [self.dest])
            with zipfile.ZipFile(paths[0]) as z:
                self.assertEqual(z.read(self.src.name), self.src.read_bytes())
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit, 'copy_files', side_effect=copied) as files, patch.object(zipit, 'copy_path') as text:
            out, err = self.invoke(self.src, '-o', self.dest, '--copy-file', '--quiet')
        self.assertEqual(out.strip(), str(self.dest))
        files.assert_called_once()
        text.assert_not_called()
        self.assert_clean()

    def test_copy_file_failure_does_not_invalidate_output(self):
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit, 'copy_files', side_effect=RuntimeError('clipboard unavailable')):
            out, err = self.invoke(self.src, '-o', self.dest, '--copy-file', '--quiet')
        self.assertEqual(out.strip(), str(self.dest))
        self.assertIn('file clipboard copy failed', err)
        self.assertTrue(self.dest.is_file())

    def test_copy_file_no_dry_run_or_failed_creation_side_effect(self):
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit, 'copy_files') as files:
            self.invoke(self.src, '-o', self.dest, '--copy-file', '--dry-run')
            with patch.object(zipit, 'validate_staged_manifest', side_effect=ValueError('bad manifest')):
                self.invoke(self.src, '-o', self.dest, '--copy-file', expected=1)
        files.assert_not_called()
        self.assertFalse(self.dest.exists())
        self.assert_clean()

    def test_copy_file_rejects_conflicting_or_readonly_modes(self):
        with patch.object(sys, 'platform', 'win32'):
            self.invoke(self.src, '--copy-file', '--copy', expected=2)
            self.invoke('--list', self.dest, '--copy-file', expected=2)
        with patch.object(sys, 'platform', 'linux'):
            self.invoke(self.src, '--copy-file', expected=2)
        self.assertFalse(self.dest.exists())

    def test_batch_file_clipboard_contains_only_successful_results(self):
        a = self.make_zip('a.zip')
        b = self.root / 'b.zip'
        b.write_bytes(b'not a zip')
        c = self.make_zip('c.zip')
        native_platform = sys.platform
        publish = zipit.publish_noreplace
        def native_publish(*args, **kwargs):
            with patch.object(sys, 'platform', native_platform):
                return publish(*args, **kwargs)
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit, 'copy_files') as files, patch.object(zipit, 'publish_noreplace', side_effect=native_publish):
            out, _ = self.invoke('--extract', a, b, c, '--copy-file', '-q', expected=1)
        self.assertEqual(out.splitlines(), [str(self.root / 'a'), str(self.root / 'c')])
        files.assert_called_once_with([self.root / 'a', self.root / 'c'])
        self.assertFalse((self.root / 'b').exists())
        self.assert_clean()

    def test_file_clipboard_uses_sta_and_encoded_literal_paths(self):
        src = self.root / "caf\u00e9 & 'quoted.txt"
        src.write_bytes(b'ok')
        with patch.object(sys, 'platform', 'win32'), patch.object(desktop.shutil, 'which', return_value='powershell.exe'), patch.object(desktop.subprocess, 'run') as run:
            desktop.copy_files([src, self.src])
        argv = run.call_args.args[0]
        self.assertIn('-STA', argv)
        self.assertNotIn('shell', run.call_args.kwargs)
        script = base64.b64decode(argv[-1]).decode('utf-16-le')
        self.assertIn('SetFileDropList', script)
        encoded = re.search(r"FromBase64String\('([^']+)'\)", script).group(1)
        self.assertEqual(json.loads(base64.b64decode(encoded)), [str(src), str(self.src)])
        self.assertNotIn(str(src), script)

    def test_doctor_does_not_create_config_or_modify_files(self):
        with patch.object(sys, 'platform', 'linux'), patch.object(zipit, 'aes_backend', side_effect=RuntimeError('missing')), patch.object(desktop, 'command_candidates', return_value=['/bin/zipit', '/opt/zipit']):
            out, _ = self.invoke('doctor')
        self.assertIn('multiple command locations', out)
        self.assertIn('optional', out)
        self.assertIn('ziptit', out)
        self.assertFalse(self.cfg.exists())
        self.assertEqual(list(self.root.iterdir()), [self.src])

    def test_doctor_redacts_invalid_settings_and_no_repair(self):
        raw = '{"unknown-secret-key": "never-print-secret-value"}'
        self.cfg.write_text(raw)
        with patch.object(sys, 'platform', 'linux'), patch.object(zipit, 'aes_backend', side_effect=RuntimeError('missing')):
            out, err = self.invoke('doctor', expected=1)
        self.assertIn('INVALID', out)
        self.assertNotIn('secret', out + err)
        self.assertEqual(self.cfg.read_text(), raw)

    def test_doctor_reports_required_backend_and_stale_shortcuts(self):
        self.invoke('settings', 'set', 'encrypt', 'true')
        with patch.object(sys, 'platform', 'win32'), patch.object(zipit, 'aes_backend', side_effect=RuntimeError('missing')), patch.object(zipit, 'explorer_command', return_value=1) as explorer:
            out, _ = self.invoke('doctor', expected=1)
        self.assertIn('encryption is enabled', out)
        self.assertIn('stale', out)
        explorer.assert_called_once_with(['status'])
        self.assertTrue(zipit.load_settings()['encrypt'])

    def test_progress_streamed_compression_and_verification_roundtrip(self):
        self.src.write_bytes(os.urandom(2 * 1024 * 1024 + 33))
        state = desktop.ProgressState()
        observed = []
        original = state.checkpoint
        def observe(phase=None, done=None, total=None):
            if done:
                observed.append((state.snapshot()[0], done, total))
            original(phase, done, total)
        state.checkpoint = observe
        with desktop.using_progress(state):
            self.invoke(self.src, '-o', self.dest, '--verify')
        self.assertTrue(any(0 < done < total for _, done, total in observed if total))
        with zipfile.ZipFile(self.dest) as z:
            self.assertEqual(z.read(self.src.name), self.src.read_bytes())
        self.assert_clean()
        self.assertIsNone(desktop.active())

    def test_cancel_during_single_large_file_compression_leaves_no_final(self):
        self.src.write_bytes(os.urandom(2 * 1024 * 1024))
        state = desktop.ProgressState()
        original = state.checkpoint
        def cancel(phase=None, done=None, total=None):
            if phase and phase.startswith('Compressing') and done and done < total:
                state.cancel()
            original(phase, done, total)
        state.checkpoint = cancel
        with desktop.using_progress(state):
            _, err = self.invoke(self.src, '-o', self.dest, expected=1)
        self.assertIn('cancelled', err.lower())
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.src.stat().st_size, 2 * 1024 * 1024)
        self.assert_clean()

    def test_cancel_during_verification_never_publishes(self):
        state = desktop.ProgressState()
        original = state.checkpoint
        def cancel(phase=None, done=None, total=None):
            if phase and phase.startswith('Verifying archive'):
                state.cancel()
            original(phase, done, total)
        state.checkpoint = cancel
        with desktop.using_progress(state):
            self.invoke(self.src, '-o', self.dest, '--verify', expected=1)
        self.assertFalse(self.dest.exists())
        self.assert_clean()

    def test_cancel_extraction_preserves_previous_batch_output(self):
        a = self.make_zip('a.zip')
        b = self.make_zip('b.zip', os.urandom(2 * 1024 * 1024))
        c = self.make_zip('c.zip')
        state = desktop.ProgressState()
        original = state.checkpoint
        def cancel(phase=None, done=None, total=None):
            if state.snapshot()[0].startswith('Extracting b.zip:') and done and done < total:
                state.cancel()
            original(phase, done, total)
        state.checkpoint = cancel
        with desktop.using_progress(state):
            self.invoke('--extract', a, b, c, expected=1)
        self.assertTrue((self.root / 'a/item.txt').is_file())
        self.assertFalse((self.root / 'b').exists())
        self.assertFalse((self.root / 'c').exists())
        self.assert_clean()

    def test_progress_prompt_bridge_and_cancel(self):
        state = desktop.ProgressState()
        result = []
        worker = threading.Thread(target=lambda: result.append(state.request('confirm', 'intent?')))
        worker.start()
        kind, msg, response = state.requests.get(timeout=2)
        self.assertEqual((kind, msg), ('confirm', 'intent?'))
        response.put(False)
        worker.join(timeout=2)
        self.assertEqual(result, [False])
        state.cancel()
        with self.assertRaises(desktop.OperationCancelled):
            state.checkpoint()

    def test_progress_password_cancel_is_stop_signal(self):
        state = desktop.ProgressState()
        result = []
        def work():
            try:
                state.request('password', 'hidden')
            except desktop.OperationCancelled:
                result.append('cancelled')
        worker = threading.Thread(target=work)
        worker.start()
        kind, msg, response = state.requests.get(timeout=2)
        self.assertEqual(kind, 'password')
        response.put(None)
        worker.join(timeout=2)
        self.assertEqual(result, ['cancelled'])

    def test_gui_password_prompt_is_masked_and_cancellable(self):
        dialog = Mock()
        dialog.askstring.return_value = None
        parent = object()
        self.assertIsNone(desktop.ask_prompt('password', 'enter passphrase', parent, Mock(), dialog))
        self.assertEqual(dialog.askstring.call_args.kwargs['show'], '*')
        self.assertIs(dialog.askstring.call_args.kwargs['parent'], parent)

    def test_explorer_gui_unavailable_fails_before_processing(self):
        import ctypes
        with patch.object(sys, 'platform', 'win32'), patch.object(desktop, 'run_progress', side_effect=RuntimeError('Tcl/Tk missing')), patch.object(zipit, 'main') as main, patch.object(ctypes, 'windll', create=True):
            self.assertEqual(zipit.explorer_selection('--explorer-zip', [str(self.src)]), 1)
        main.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_help_discloses_common_workflows_and_overrides(self):
        out, _ = self.invoke('--help')
        self.assertIn('Common workflows', out)
        self.assertIn('One-off saved preference overrides', out)
        self.assertIn('--copy-file', out)
        self.assertIn('zipit doctor', out)


if __name__ == '__main__':
    unittest.main()
