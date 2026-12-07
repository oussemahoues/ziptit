"""Regular-file identity regression: Windows path vs open-handle semantics."""
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import zipit


class FileIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve() / 'input.exe'
        self.path.write_bytes(b'first')
        self.path.write_bytes(b'other')

    @staticmethod
    def fake_stat(**changes):
        fields = dict(st_dev=11, st_ino=2**80 + 17, st_mode=stat.S_IFREG | 0o666,
                      st_size=5, st_mtime_ns=200, st_ctime_ns=100)
        fields.update(changes)
        return SimpleNamespace(**fields)

    def simulated(self, before, opened, after=None, final=None):
        # Keep the actual open/close lifecycle; model the two metadata APIs.
        with patch.object(Path, 'lstat', return_value=after or before), \
                patch.object(zipit.os, 'fstat', side_effect=[opened, final or opened]), \
                patch.object(zipit, 'kind', return_value='file'), \
                patch.object(Path, 'resolve', return_value=self.path):
            return zipit.windows_file_identity(self.path, before)

    def test_windows_path_creation_time_and_executable_mode_not_compared_to_handle(self):
        before = self.fake_stat(st_mode=stat.S_IFREG | 0o777)
        opened = self.fake_stat(st_ctime_ns=300)
        self.assertNotEqual(zipit.file_identity(before), zipit.file_identity(opened))
        self.assertEqual(self.simulated(before, opened), zipit.file_identity(opened))

    def test_windows_replaced_file_same_size_and_mtime_rejected(self):
        before = self.fake_stat()
        for changes in (dict(st_ino=19), dict(st_dev=12), dict(st_ino=0),
                        dict(st_mode=stat.S_IFDIR | 0o777)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.simulated(before, self.fake_stat(**changes))

    def test_windows_missing_path_identity_rejected(self):
        before = self.fake_stat(st_ino=0)
        with self.assertRaises(ValueError):
            self.simulated(before, before)

    def test_windows_content_metadata_mismatch_rejected(self):
        before = self.fake_stat()
        for changes in (dict(st_size=6), dict(st_mtime_ns=201)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.simulated(before, self.fake_stat(**changes))

    def test_windows_path_changes_while_opening_rejected(self):
        before = self.fake_stat()
        with self.assertRaises(ValueError):
            self.simulated(before, before, after=self.fake_stat(st_ino=18))

    def test_windows_handle_change_time_not_discarded(self):
        before = self.fake_stat()
        opened = self.fake_stat(st_ctime_ns=300)
        with self.assertRaises(ValueError):
            self.simulated(before, opened, final=self.fake_stat(st_ctime_ns=301))

    def test_real_path_and_open_handle_agree_after_rewrite(self):
        # Runs on the native test host, including Windows. Exercise a name
        # with an extension that can affect path-derived st_mode.
        stamp = zipit.source_identity(self.path)
        with self.path.open('rb') as source:
            self.assertEqual(stamp, zipit.file_identity(os.fstat(source.fileno())))
        zipit.check_source(self.path, stamp)
        self.path.write_bytes(b'changed length')
        with self.assertRaises(ValueError):
            zipit.check_source(self.path, stamp)


if __name__ == '__main__':
    unittest.main()
