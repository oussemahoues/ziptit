"""P1 hardening regression tests; resource limits use tiny synthetic fixtures."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile
import zlib

import zipit


class HardeningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.root / 'settings.json')})
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / 'input.txt'
        self.source.write_bytes(b'hello world')
        self.target = self.root / 'out.zip'

    def invoke(self, *args, expected=0, prompt=None, password=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = zipit.main(list(map(str, args)), confirmation_prompt=prompt,
                                  password_prompt=password)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def make_zip(self, name='bundle.zip', entries=None, compression=zipfile.ZIP_DEFLATED):
        path = self.root / name
        with zipfile.ZipFile(path, 'w', compression=compression) as archive:
            for key, value in entries if entries is not None else [('a.txt', b'hello')]:
                archive.writestr(key, value)
        return path

    def stages(self):
        return sorted(self.root.glob('.zipit-stage-*.partial'))

    def test_final_name_not_visible_during_verification(self):
        original = zipit.verify_archive
        def observe(stage, entries):
            self.assertFalse(self.target.exists())
            self.assertTrue(stage.is_file())
            self.assertTrue(zipit.staging_name(stage.name))
            original(stage, entries)
        with patch.object(zipit, 'verify_archive', side_effect=observe):
            self.invoke(self.source, '-o', self.target, '--verify')
        self.assertTrue(self.target.is_file())
        self.assertFalse(self.stages())

    def test_creation_failure_cleans_stage_and_never_publishes(self):
        with patch.object(zipit, 'validate_staged_manifest', side_effect=ValueError('bad manifest')):
            self.invoke(self.source, '-o', self.target, expected=1)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.stages())

    def test_source_change_during_creation_is_rejected(self):
        original = zipfile.ZipFile.write
        def change(archive, path, *args, **kwargs):
            original(archive, path, *args, **kwargs)
            self.source.write_bytes(b'changed length after read')
        with patch.object(zipfile.ZipFile, 'write', new=change):
            self.invoke(self.source, '-o', self.target, expected=1)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.stages())
        self.assertEqual(self.source.read_bytes(), b'changed length after read')

    def test_atomic_file_race_explicit_preserves_other_writer(self):
        original = zipit.publish_noreplace
        def competitor(stage, target, directory=False):
            target.write_bytes(b'other writer')
            return original(stage, target, directory)
        with patch.object(zipit, 'publish_noreplace', side_effect=competitor):
            self.invoke(self.source, '-o', self.target, expected=1)
        self.assertEqual(self.target.read_bytes(), b'other writer')
        self.assertFalse(self.stages())

    def test_atomic_file_race_default_numbers_without_overwrite(self):
        original = zipit.publish_noreplace
        calls = []
        def competitor(stage, target, directory=False):
            if not calls:
                target.write_bytes(b'other writer')
            calls.append(target)
            return original(stage, target, directory)
        with patch.object(zipit, 'publish_noreplace', side_effect=competitor):
            out, _ = self.invoke(self.source, '-q')
        first, second = self.root / 'input.txt.zip', self.root / 'input.txt-2.zip'
        self.assertEqual(calls, [first, second])
        self.assertEqual(first.read_bytes(), b'other writer')
        self.assertEqual(out.strip(), str(second))
        self.assertFalse(self.stages())
        with zipfile.ZipFile(second) as z:
            self.assertEqual(z.read('input.txt'), b'hello world')

    def test_extraction_final_name_not_visible_during_read(self):
        archive = self.make_zip()
        dest = self.root / 'bundle'
        original = zipit.read_entry
        def observe(*args, **kwargs):
            self.assertFalse(dest.exists())
            self.assertEqual(len(self.stages()), 1)
            return original(*args, **kwargs)
        with patch.object(zipit, 'read_entry', side_effect=observe):
            self.invoke('--extract', archive)
        self.assertEqual((dest / 'a.txt').read_bytes(), b'hello')
        self.assertFalse(self.stages())

    def test_atomic_directory_race_explicit_preserves_other_writer(self):
        archive = self.make_zip()
        dest = self.root / 'unpacked'
        original = zipit.publish_noreplace
        def competitor(stage, target, directory=False):
            target.mkdir()
            # An empty competing directory must not be replaced either.
            return original(stage, target, directory)
        with patch.object(zipit, 'publish_noreplace', side_effect=competitor):
            self.invoke('--extract', archive, '-o', dest, expected=1)
        self.assertTrue(dest.is_dir())
        self.assertEqual(list(dest.iterdir()), [])
        self.assertFalse(self.stages())

    def test_atomic_directory_race_default_numbers_without_overwrite(self):
        archive = self.make_zip()
        original = zipit.publish_noreplace
        calls = []
        def competitor(stage, target, directory=False):
            if not calls:
                target.mkdir()
                (target / 'keep.txt').write_bytes(b'other writer')
            calls.append(target)
            return original(stage, target, directory)
        with patch.object(zipit, 'publish_noreplace', side_effect=competitor):
            out, _ = self.invoke('--extract', archive, '-q')
        self.assertEqual(out.strip(), str(self.root / 'bundle-2'))
        self.assertEqual((self.root / 'bundle/keep.txt').read_bytes(), b'other writer')
        self.assertEqual((self.root / 'bundle-2/a.txt').read_bytes(), b'hello')
        self.assertFalse(self.stages())

    def test_publish_unsupported_fails_closed(self):
        archive = self.make_zip()
        with patch.object(zipit, 'publish_noreplace', side_effect=OSError('unsupported filesystem')):
            self.invoke(self.source, '-o', self.target, expected=1)
            self.invoke('--extract', archive, expected=1)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.root / 'bundle').exists())
        self.assertFalse(self.stages())

    def test_abrupt_termination_leaves_only_reportable_stage(self):
        # Terminate a child from inside the actual write path; never touch user files.
        code = '''import os, sys, zipfile, zipit
original = zipfile.ZipFile.write
def interrupted(self, *args, **kwargs):
    original(self, *args, **kwargs)
    os._exit(77)
zipfile.ZipFile.write = interrupted
zipit.main(sys.argv[1:])'''
        result = subprocess.run([sys.executable, '-c', code, str(self.source), '-o', str(self.target)],
                                cwd=Path(zipit.__file__).parent, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertFalse(self.target.exists())
        residuals = self.stages()
        self.assertEqual(len(residuals), 1)
        _, err = self.invoke(self.source, '-o', self.target)
        self.assertIn('Existing staging path', err)
        self.assertTrue(residuals[0].exists())
        self.assertTrue(self.target.is_file())

    def test_abrupt_extraction_termination_never_publishes_partial_tree(self):
        archive = self.make_zip()
        code = '''import os, sys, zipit
original = zipit.read_entry
def interrupted(*args, **kwargs):
    original(*args, **kwargs)
    os._exit(77)
zipit.read_entry = interrupted
zipit.main(sys.argv[1:])'''
        result = subprocess.run([sys.executable, '-c', code, '--extract', str(archive)],
                                cwd=Path(zipit.__file__).parent, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertFalse((self.root / 'bundle').exists())
        self.assertEqual(len(self.stages()), 1)
        _, err = self.invoke('--extract', archive)
        self.assertIn('Existing staging path', err)
        self.assertTrue((self.root / 'bundle/a.txt').is_file())
        self.assertEqual(len(self.stages()), 1)

    def test_batch_threshold_requires_one_confirmation_before_writes(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip')
        def cancel(message):
            self.assertIn('2 archive(s)', message)
            self.assertFalse((self.root / 'a').exists())
            self.assertFalse((self.root / 'b').exists())
            self.assertFalse(self.stages())
            return False
        prompt = Mock(side_effect=cancel)
        with patch.object(zipit, 'LARGE_BYTES', 9):
            self.invoke('--extract', a, b, expected=1, prompt=prompt)
            prompt.assert_called_once()
            self.invoke('--extract', a, b, '--confirm-large', '-q')
        self.assertTrue((self.root / 'a/a.txt').is_file())
        self.assertTrue((self.root / 'b/a.txt').is_file())

    def test_suspicious_ratio_confirmed_even_in_quiet_headless_mode(self):
        archive = self.make_zip(entries=[('compressible', b'0' * 4096)])
        with patch.object(zipit, 'LARGE_RATIO', 10), patch.object(sys, 'stdin', io.StringIO('YES\n')):
            _, err = self.invoke('--extract', archive, '-q', expected=1)
            self.assertIn('Interactive confirmation unavailable', err)
            self.invoke('--check', archive, expected=1)
            self.invoke('--list', archive)
            self.invoke('--extract', archive, '--confirm-large')
        self.assertTrue((self.root / 'bundle/compressible').is_file())

    def test_hard_batch_byte_limit_cannot_be_overridden(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip')
        with patch.object(zipit, 'MAX_READ_BYTES', 9):
            _, err = self.invoke('--extract', a, b, '--confirm-large', expected=1)
        self.assertIn('Hard archive read limit exceeded', err)
        self.assertFalse((self.root / 'a').exists())
        self.assertFalse((self.root / 'b').exists())
        self.assertFalse(self.stages())

    def test_hard_limit_creation_fails_before_output(self):
        with patch.object(zipit, 'MAX_READ_BYTES', 10):
            self.invoke(self.source, '-o', self.target, '--confirm-large', expected=1)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.stages())

    def test_hard_node_limit_counts_implicit_directories(self):
        archive = self.make_zip(entries=[('a/b/c.txt', b'x')])
        with patch.object(zipit, 'MAX_READ_ENTRIES', 2):
            _, err = self.invoke('--extract', archive, '--confirm-large', expected=1)
        self.assertIn('Hard extraction node limit', err)
        self.assertFalse((self.root / 'bundle').exists())

    def test_hard_central_directory_limit(self):
        archive = self.make_zip()
        with patch.object(zipit, 'MAX_CENTRAL_BYTES', 16):
            _, err = self.invoke('--list', archive, expected=1)
        self.assertIn('Hard ZIP metadata limit', err)

    def test_forged_central_entry_count_rejected(self):
        archive = self.make_zip(entries=[('a', b'x'), ('b', b'y')])
        data = bytearray(archive.read_bytes())
        offset = data.rfind(b'PK\x05\x06')
        struct.pack_into('<HH', data, offset + 8, 1, 1)
        archive.write_bytes(data)
        _, err = self.invoke('--extract', archive, expected=1)
        self.assertIn('Declared and actual ZIP entry counts differ', err)
        self.assertFalse((self.root / 'bundle').exists())

    def test_forged_smaller_deflate_size_and_matching_prefix_crc_rejected(self):
        archive = self.make_zip(entries=[('a', b'hello world')])
        data = bytearray(archive.read_bytes())
        central = data.index(b'PK\x01\x02')
        for offset, crc_pos, size_pos in [(0, 14, 22), (central, 16, 24)]:
            struct.pack_into('<I', data, offset + crc_pos, zlib.crc32(b'hello'))
            struct.pack_into('<I', data, offset + size_pos, 5)
        archive.write_bytes(data)
        self.invoke('--check', archive, expected=1)
        self.invoke('--extract', archive, expected=1)
        self.assertFalse((self.root / 'bundle').exists())
        self.assertFalse(self.stages())

    def test_free_space_combines_batch_members(self):
        a, b = self.make_zip('a.zip'), self.make_zip('b.zip')
        usage = type(shutil.disk_usage(self.root))(100, 94, 6)
        with patch.object(zipit.shutil, 'disk_usage', return_value=usage):
            _, err = self.invoke('--extract', a, b, expected=1)
        self.assertIn('combined declared extraction size', err)
        self.assertFalse((self.root / 'a').exists())
        self.assertFalse((self.root / 'b').exists())

    def test_runtime_budget_charged_before_writing(self):
        archive = self.make_zip(entries=[('a', b'hello'), ('b', b'world')])
        with zipfile.ZipFile(archive) as z, patch.object(zipit, 'MAX_READ_BYTES', 9):
            budget = zipit.ReadBudget()
            a, b = io.BytesIO(), io.BytesIO()
            zipit.read_entry(z, z.infolist()[0], a, budget)
            with self.assertRaises(zipit.ResourceLimitError):
                zipit.read_entry(z, z.infolist()[1], b, budget)
            self.assertEqual(a.getvalue(), b'hello')
            self.assertEqual(b.getvalue(), b'')

    def test_shared_portable_policy_rejects_case_and_unicode_collision(self):
        left, right = self.root / 'left', self.root / 'right'
        left.mkdir(); right.mkdir()
        for names in [('Report.txt', 'report.txt'), ('caf\u00e9.txt', 'cafe\u0301.txt')]:
            first, second = left / names[0], right / names[1]
            first.write_bytes(b'a'); second.write_bytes(b'b')
            self.invoke(first, second, '-o', self.target, expected=1)
            self.assertFalse(self.target.exists())
            first.unlink(); second.unlink()
        self.assertFalse(self.stages())

    def test_shared_policy_rejects_nonportable_components(self):
        for name in ('NUL.txt', 'x/a:stream', 'trailing. ', 'a//b', 'a/../b',
                     'x\\y', 'com\u00b9.dat', 'a/' * zipit.MAX_ENTRY_DEPTH + 'b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                zipit.EntryPolicy().add(name, False)
        if os.name != 'nt':
            src = self.root / 'NUL.txt'
            src.write_bytes(b'x')
            self.invoke(src, '-o', self.target, expected=1)
            self.assertFalse(self.target.exists())

    def test_successful_roundtrip_portable_unicode_and_empty_directory(self):
        directory = self.root / 'Dossier'
        directory.mkdir()
        (directory / 'caf\u00e9.txt').write_bytes(b'hello')
        (directory / 'empty').mkdir()
        self.invoke(directory, '-o', self.target, '--verify')
        dest = self.root / 'restored'
        self.invoke('--extract', self.target, '-o', dest)
        self.assertEqual((dest / 'Dossier/caf\u00e9.txt').read_bytes(), b'hello')
        self.assertTrue((dest / 'Dossier/empty').is_dir())


if __name__ == '__main__':
    unittest.main()
