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

SCRIPT = Path(zipit.__file__).resolve()


class ZipitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.base / 'settings.json')})
        env.start()
        self.addCleanup(env.stop)
        self.project = self.base / 'My Project'
        self.project.mkdir()
        (self.project / 'doc.txt').write_text('hello' * 1000)
        (self.project / '.hidden').write_text('hidden')
        (self.project / 'empty').mkdir()
        (self.project / '.git').mkdir()
        (self.project / '.git' / 'config').write_text('metadata')
        (self.project / '.env').write_text('SECRET=x')
        (self.project / 'debug.log').write_text('log')

    def run_zipit(self, *args, cwd=None, expected=0):
        p = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                           cwd=cwd or self.project, capture_output=True, text=True)
        self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
        return p

    def entries(self, path):
        with zipfile.ZipFile(path) as z:
            self.assertIsNone(z.testzip())
            return set(z.namelist())

    def test_default_and_numbering(self):
        self.run_zipit()
        self.run_zipit('.')
        first = self.base / 'My Project.zip'
        self.assertTrue((self.base / 'My Project-2.zip').is_file())
        self.assertEqual(self.entries(first), {'My Project/', 'My Project/doc.txt',
            'My Project/.hidden', 'My Project/empty/', 'My Project/.git/',
            'My Project/.git/config', 'My Project/.env', 'My Project/debug.log'})

    def test_share(self):
        self.run_zipit('--share')
        self.assertEqual(self.entries(self.base / 'My Project.zip'),
                         {'My Project/', 'My Project/doc.txt', 'My Project/.hidden', 'My Project/empty/'})

    def test_contents_and_custom_filters(self):
        self.run_zipit('--contents', '--exclude', '*.log', '--exclude', '.git', '-o', 'out.ZIP')
        path = self.project / 'out.ZIP'
        self.assertEqual(self.entries(path), {'doc.txt', '.hidden', 'empty/', '.env'})

    def test_date_and_explicit_output(self):
        self.run_zipit('--date', '-o', 'snapshot')
        files = list(self.project.glob('snapshot_*.zip'))
        self.assertEqual(len(files), 1)
        self.assertRegex(files[0].name, r'^snapshot_\d{4}-\d{2}-\d{2}_\d{6}\.zip$')

    def test_dry_run_no_write_or_reveal(self):
        p = self.run_zipit('--share', '--dry-run', '--reveal')
        self.assertIn('- My Project/.env', p.stdout)
        self.assertIn('+ My Project/doc.txt', p.stdout)
        self.assertFalse(list(self.base.rglob('*.zip')))

    def test_never_overwrite(self):
        dest = self.project / 'existing.zip'
        dest.write_bytes(b'unchanged')
        self.run_zipit('-o', dest, expected=1)
        self.assertEqual(dest.read_bytes(), b'unchanged')

    def test_mixed_and_glob(self):
        (self.base / 'other.pdf').write_text('pdf')
        self.run_zipit('*.pdf', 'My Project', cwd=self.base)
        self.assertIn('other.pdf', self.entries(self.base / 'archive.zip'))
        self.assertIn('My Project/doc.txt', self.entries(self.base / 'archive.zip'))

    def test_single_file_name(self):
        self.run_zipit('doc.txt')
        self.assertEqual(self.entries(self.project / 'doc.txt.zip'), {'doc.txt'})

    def test_contents_rejects_multiple(self):
        self.run_zipit('--contents', 'doc.txt', '.hidden', expected=1)

    def test_all_excluded(self):
        self.run_zipit('debug.log', '--share', expected=1)
        self.assertFalse((self.project / 'debug.log.zip').exists())

    def test_empty_folder(self):
        self.run_zipit('empty', '--contents')
        self.assertEqual(self.entries(self.project / 'empty.zip'), set())

    def test_conflicting_names(self):
        d = self.base / 'other'
        d.mkdir()
        (d / 'doc.txt').write_text('different')
        self.run_zipit('doc.txt', d / 'doc.txt', expected=1)
        self.assertFalse((self.project / 'archive.zip').exists())

    def test_symlink_rejected(self):
        try:
            (self.project / 'link').symlink_to(self.project / 'doc.txt')
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        self.run_zipit(expected=1)
        self.assertFalse((self.base / 'My Project.zip').exists())

    def test_help_and_version(self):
        self.assertIn('--share', self.run_zipit('--help').stdout)
        self.assertEqual(self.run_zipit('--version').stdout.strip(), 'zipit 1.1.0')

    def test_cleanup_after_failure(self):
        dest = self.base / 'failed.zip'
        with patch.object(zipfile.ZipFile, 'write', side_effect=OSError('simulated failure')):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(zipit.main([str(self.project), '-o', str(dest)]), 1)
        self.assertFalse(dest.exists())

    def test_reveal_failure_keeps_archive(self):
        dest = self.base / 'ok.zip'
        with patch.object(zipit, 'reveal', side_effect=OSError('unavailable')):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(zipit.main([str(self.project), '-o', str(dest), '--reveal']), 0)
        self.assertIn('My Project/doc.txt', self.entries(dest))

    def test_reveal_command_dispatch(self):
        path = self.base / 'a b.zip'
        for platform, command in [('win32', ['explorer.exe', '/select,' + str(path)]),
                                  ('darwin', ['open', '-R', str(path)]),
                                  ('linux', ['xdg-open', str(path.parent)])]:
            with self.subTest(platform=platform), patch.object(sys, 'platform', platform), patch.object(zipit.subprocess, 'Popen') as popen:
                zipit.reveal(path)
                self.assertEqual(popen.call_args.args[0], command)


if __name__ == '__main__':
    unittest.main()
