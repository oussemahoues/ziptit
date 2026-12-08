"""Boundary regressions for the v1.5 lifecycle audit."""
from pathlib import PureWindowsPath
import shutil
import os
import subprocess
from unittest.mock import patch
import zipfile
import unittest

import zipit
import zipit_backup as backup
import test_v15 as fixtures


class LifecycleAuditTests(unittest.TestCase):
    setUp = fixtures.LifecycleTests.setUp
    invoke = fixtures.LifecycleTests.invoke
    snapshot = fixtures.LifecycleTests.snapshot
    put = fixtures.LifecycleTests.put
    pair = fixtures.LifecycleTests.pair
    no_stage = fixtures.LifecycleTests.no_stage
    def test_invalid_archive_work_is_charged(self):
        for n in ('1', '2'):
            with zipfile.ZipFile(self.repo / backup.filename(n * 64), 'w') as z:
                z.writestr('wrong.txt', b'x' * 10)
        with patch.object(zipit, 'MAX_READ_BYTES', 15):
            out, err = self.invoke('backup', 'list', self.repo, '--confirm-large', expected=1)
        self.assertIn('Hard archive read limit', err)
        self.assertNotIn('Snapshots:', out)

    def test_stage_replacement_is_not_published_or_deleted(self):
        _, second = self.pair()
        original = backup.inspect_snapshot
        replacement = []
        def swap(core, path, identity, *args, **kwargs):
            if path.parent == self.out and path.name.startswith('.zipit-stage-'):
                saved = self.root / 'original-stage.zip'
                path.rename(saved)
                shutil.copyfile(saved, path)
                replacement.append(path)
            return original(core, path, identity, *args, **kwargs)
        with patch.object(backup, 'inspect_snapshot', side_effect=swap):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('Stage identity changed', err)
        self.assertEqual(len(replacement), 1)
        self.assertTrue(replacement[0].is_file())
        self.assertEqual(list(self.out.glob('snapshot-*.zip')), [])

    def test_last_checkpoint_cannot_invalidate_source_observation(self):
        first, second = self.pair()
        checkpoint = zipit.desktop.checkpoint
        def change(message=None, *args, **kwargs):
            if message == 'Publishing verified independent baseline':
                with first.open('ab') as stream:
                    stream.write(b'changed at checkpoint')
            return checkpoint(message, *args, **kwargs)
        with patch.object(zipit.desktop, 'checkpoint', side_effect=change):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('Source changed', err)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_nonlocal_windows_path_refused_before_resolution(self):
        # PureWindowsPath makes the lexical boundary test platform-independent.
        for path in (r'\\server\share\repo', r'\\?\C:\repo', r'C:repo'):
            with self.subTest(path=path), patch.object(backup, 'Path', PureWindowsPath):
                with self.assertRaisesRegex(ValueError, 'local absolute'):
                    backup.lifecycle_path(path, 'dir')


    @unittest.skipUnless(os.name == 'nt', 'native Windows lifecycle junction test')
    def test_windows_lifecycle_junction_refusal(self):
        first = self.snapshot()
        junction = self.root / 'redirect'
        result = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(junction), str(self.repo)],
                                capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        try:
            with patch.object(backup, 'inspect_snapshot', side_effect=AssertionError('followed junction')) as read:
                self.invoke('backup', 'check', junction / first.name, expected=1)
                self.invoke('backup', 'list', junction, expected=1)
                self.invoke('backup', 'consolidate', first, '--to', junction, expected=1)
                read.assert_not_called()
        finally:
            os.rmdir(junction)
