"""Regression tests for v1.3 reusable exclusions and immutable backup chains."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import zipit
import zipit_backup as backup


class V13Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.src = self.root / 'Project'
        self.repo = self.root / 'Backups'
        self.src.mkdir()
        self.repo.mkdir()
        self.settings = self.root / 'settings.json'
        self.config = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.settings)})
        self.config.start()
        self.addCleanup(self.config.stop)
        self.put('a.txt', b'alpha')
        self.put('sub/b.txt', b'bravo')

    def put(self, name, data):
        target = self.src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def invoke(self, *args, expected=0, prompt=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = zipit.main([str(x) for x in args], confirmation_prompt=prompt)
        self.assertEqual(code, expected, (out.getvalue(), err.getvalue()))
        return out.getvalue(), err.getvalue()

    def snapshot(self, *args, previous=None, expected=0, prompt=None):
        prev = [] if previous is None else ['--previous', previous]
        out, err = self.invoke('backup', self.src, '--to', self.repo, '-q', *prev, *args,
                               expected=expected, prompt=prompt)
        return Path(out.strip()) if expected == 0 and '--dry-run' not in args else (out, err)

    def restore(self, snapshot, name='restored', *args, expected=0, prompt=None):
        target = self.root / name
        self.invoke('restore', snapshot, '-o', target, *args, expected=expected, prompt=prompt)
        return target

    def members(self, path):
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read(backup.MANIFEST)), archive.namelist()

    def stages(self):
        return list(self.root.rglob('.zipit-stage-*.partial'))

    def rewrite(self, snapshot, mutate, files=None, rehash=True):
        with zipfile.ZipFile(snapshot) as archive:
            doc = json.loads(archive.read(backup.MANIFEST))
            payload = {n: archive.read(n) for n in archive.namelist() if n != backup.MANIFEST}
        mutate(doc)
        raw = backup.canonical(doc)
        dest = self.repo / backup.filename(backup.digest(raw)) if rehash else snapshot
        if files is not None:
            payload = files
        with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(backup.MANIFEST, raw, compress_type=zipfile.ZIP_STORED)
            for name, data in payload.items():
                archive.writestr(name, data)
        return dest

    def test_exclusions_bom_comments_multiple_files_and_preview(self):
        self.put('sub/drop.log', b'x')
        self.put('tmp/cache.txt', b'x')
        self.put('keep.bak', b'x')
        self.put('.env', b'x')
        p1, p2 = self.root / 'one.txt', self.root / 'two.txt'
        p1.write_bytes(b'\xef\xbb\xbf  # comments\n\n *.log \n')
        p2.write_text('tmp/\n', encoding='utf-8')
        target = self.root / 'bundle.zip'
        args = [self.src, '-o', target, '--exclude-from', p1, '--exclude-from', p2,
                '--exclude', '*.bak', '--share']
        preview, _ = self.invoke(*args, '--dry-run')
        self.assertFalse(target.exists())
        self.invoke(*args, '--verify')
        with zipfile.ZipFile(target) as archive:
            names = archive.namelist()
        self.assertEqual(set(names), {'Project/', 'Project/a.txt', 'Project/sub/', 'Project/sub/b.txt'})
        self.assertEqual(set(n for n in names), {l[4:] for l in preview.splitlines() if l.startswith('  + ')})
        self.assertIn('  - Project/tmp', preview)

    def test_invalid_exclusion_files_no_output(self):
        invalid = self.root / 'bad.txt'
        invalid.write_bytes(b'\xff\xfe\x01')
        for path in (self.root / 'missing.txt', invalid, self.repo):
            with self.subTest(path=path):
                target = self.root / 'bundle.zip'
                _, err = self.invoke(self.src, '-o', target, '--exclude-from', path, expected=1)
                self.assertIn('Cannot read exclusion file', err)
                self.assertFalse(target.exists())
        self.assertFalse(self.stages())

    def test_unreadable_exclusion_file(self):
        patterns = self.root / 'patterns.txt'
        patterns.write_text('*.txt', encoding='utf-8')
        with patch.object(Path, 'open', side_effect=PermissionError('denied')):
            with self.assertRaisesRegex(ValueError, 'Cannot read exclusion file'):
                zipit.exclusion_patterns([], [patterns])

    def test_empty_and_literal_patterns(self):
        p = self.root / 'patterns.txt'
        p.write_text('# ignored\n\n', encoding='utf-8')
        self.put('#literal', b'x')
        target = self.root / 'bundle.zip'
        self.invoke(self.src, '-o', target, '--exclude-from', p, '--exclude', '#literal')
        with zipfile.ZipFile(target) as archive:
            self.assertNotIn('Project/#literal', archive.namelist())

    def test_baseline_round_trip_empty_unicode_and_hashes(self):
        (self.src / 'empty').mkdir()
        self.put('sub/caf\u00e9.txt', b'')
        snapshot = self.snapshot()
        doc, names = self.members(snapshot)
        self.assertIsNone(doc['parent'])
        self.assertIsNone(doc['baseline'])
        self.assertEqual(doc['payload'], ['a.txt', 'sub/b.txt', 'sub/caf\u00e9.txt'])
        self.assertEqual(names[0], 'manifest.json')
        with zipfile.ZipFile(snapshot) as archive:
            self.assertEqual(backup.snapshot_id(snapshot), backup.digest(archive.read('manifest.json')))
        restored = self.restore(snapshot)
        self.assertTrue((restored / 'empty').is_dir())
        self.assertEqual((restored / 'sub/caf\u00e9.txt').read_bytes(), b'')
        self.assertEqual((restored / 'a.txt').read_bytes(), b'alpha')
        self.assertFalse(self.stages())

    def test_increment_same_size_and_timestamp_rename_delete_type_changes(self):
        self.put('gone.txt', b'delete')
        self.put('switch', b'file')
        (self.src / 'empty').mkdir()
        first = self.snapshot()
        old_bytes = first.read_bytes()
        a = self.src / 'a.txt'
        stamp = a.stat()
        a.write_bytes(b'ALPHA')
        os.utime(a, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        (self.src / 'sub/b.txt').rename(self.src / 'sub/new.txt')
        (self.src / 'gone.txt').unlink()
        (self.src / 'switch').unlink()
        self.put('switch/child', b'new')
        (self.src / 'empty').rmdir()
        second = self.snapshot(previous=first)
        doc, names = self.members(second)
        self.assertEqual(doc['parent'], backup.snapshot_id(first))
        self.assertEqual(doc['baseline'], backup.snapshot_id(first))
        self.assertEqual(doc['payload'], ['a.txt', 'sub/new.txt', 'switch/child'])
        self.assertEqual(doc['deleted'], ['empty', 'gone.txt', 'sub/b.txt'])
        self.assertEqual(first.read_bytes(), old_bytes)
        restored = self.restore(second)
        self.assertEqual((restored / 'a.txt').read_bytes(), b'ALPHA')
        self.assertEqual((restored / 'sub/new.txt').read_bytes(), b'bravo')
        self.assertEqual((restored / 'switch/child').read_bytes(), b'new')
        self.assertFalse((restored / 'empty').exists())
        self.assertFalse((restored / 'gone.txt').exists())
        self.assertFalse((restored / 'sub/b.txt').exists())
        baseline = self.restore(first, 'old-restore')
        self.assertEqual((baseline / 'a.txt').read_bytes(), b'alpha')
        self.assertTrue((baseline / 'empty').is_dir())
        self.assertEqual((baseline / 'switch').read_bytes(), b'file')

    def test_unchanged_file_not_stored_and_no_change_returns_previous(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        b = self.snapshot(previous=a)
        self.assertEqual(self.members(b)[1], ['manifest.json', 'data/a.txt'])
        self.assertEqual(self.snapshot(previous=b), b)
        self.assertEqual(len(list(self.repo.glob('*.zip'))), 2)
        restored = self.restore(b)
        self.assertEqual((restored / 'sub/b.txt').read_bytes(), b'bravo')

    def test_directory_only_changes_and_delete_all(self):
        a = self.snapshot()
        shutil.rmtree(self.src / 'sub')
        (self.src / 'a.txt').unlink()
        (self.src / 'empty').mkdir()
        b = self.snapshot(previous=a)
        self.assertEqual(self.members(b)[1], ['manifest.json'])
        self.assertTrue((self.restore(b) / 'empty').is_dir())
        (self.src / 'empty').rmdir()
        c = self.snapshot(previous=b)
        self.assertEqual(list(self.restore(c, 'empty-restore').iterdir()), [])

    def test_initial_empty_source(self):
        shutil.rmtree(self.src)
        self.src.mkdir()
        a = self.snapshot()
        self.assertEqual(self.members(a)[1], ['manifest.json'])
        self.assertEqual(list(self.restore(a).iterdir()), [])

    def test_branch_from_older_snapshot(self):
        a = self.snapshot()
        self.put('a.txt', b'one')
        b = self.snapshot(previous=a)
        self.put('a.txt', b'two')
        c = self.snapshot(previous=a)
        self.assertNotEqual(b, c)
        self.assertEqual(self.members(b)[0]['parent'], self.members(c)[0]['parent'])
        self.assertEqual((self.restore(b, 'one') / 'a.txt').read_bytes(), b'one')
        self.assertEqual((self.restore(c, 'two') / 'a.txt').read_bytes(), b'two')

    def test_filter_change_requires_new_baseline(self):
        p = self.root / 'rules.txt'
        p.write_text('*.log\n', encoding='utf-8')
        a = self.snapshot('--exclude-from', p, '--exclude', '*.bak')
        p.write_text('*.bak\n*.log\n', encoding='utf-8')
        self.assertEqual(self.snapshot('--exclude-from', p, previous=a), a)
        p.write_text('*.txt\n', encoding='utf-8')
        _, err = self.snapshot('--exclude-from', p, previous=a, expected=1)
        self.assertIn('new baseline', err)
        self.assertEqual(len(list(self.repo.glob('*.zip'))), 1)
        b = self.snapshot('--exclude-from', p)
        self.assertIsNone(self.members(b)[0]['parent'])

    def test_preview_does_not_write_and_reports_deletions(self):
        a = self.snapshot()
        (self.src / 'a.txt').unlink()
        self.put('new.txt', b'new')
        out, _ = self.snapshot('--dry-run', previous=a)
        self.assertIn("+ 'new.txt'", out)
        self.assertIn("- 'a.txt'", out)
        self.assertEqual(len(list(self.repo.glob('*.zip'))), 1)
        target = self.restore(a, 'preview', '--dry-run')
        self.assertFalse(target.exists())
        self.assertFalse(self.stages())

    def test_missing_predecessor_refuses_backup_and_restore(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        b = self.snapshot(previous=a)
        a.unlink()
        target = self.restore(b, expected=1)
        self.assertFalse(target.exists())
        self.snapshot(previous=b, expected=1)
        self.assertEqual(len(list(self.repo.glob('*.zip'))), 1)
        self.assertFalse(self.stages())

    def test_corrupt_payload_with_valid_zip_crc_is_rejected(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        b = self.snapshot(previous=a)
        self.rewrite(a, lambda doc: None, {'data/a.txt': b'wrong', 'data/sub/b.txt': b'bravo'}, rehash=False)
        with zipfile.ZipFile(a) as archive:
            self.assertIsNone(archive.testzip())
        self.assertFalse(self.restore(b, expected=1).exists())
        _, err = self.snapshot(previous=b, expected=1)
        self.assertIn('hash mismatch', err)

    def test_manifest_identity_and_delta_tamper(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        b = self.snapshot(previous=a)
        forged = self.rewrite(b, lambda doc: doc['deleted'].append('nonexistent'))
        self.assertFalse(self.restore(forged, expected=1).exists())
        forged = self.rewrite(b, lambda doc: doc.update(baseline='a'*64))
        self.assertFalse(self.restore(forged, expected=1).exists())
        wrong_name = self.repo / backup.filename('0'*64)
        shutil.copyfile(b, wrong_name)
        self.assertFalse(self.restore(wrong_name, expected=1).exists())

    def test_path_traversal_and_extra_payload_refused(self):
        a = self.snapshot()
        def corrupt(doc):
            doc['entries'][0]['path'] = '../outside'
            doc['payload'][0] = '../outside'
        forged = self.rewrite(a, corrupt)
        self.assertFalse(self.restore(forged, expected=1).exists())
        self.rewrite(a, lambda doc: None, {'data/a.txt': b'alpha', 'data/sub/b.txt': b'bravo',
                                            'data/extra': b'x'}, rehash=False)
        self.assertFalse(self.restore(a, expected=1).exists())
        self.assertFalse((self.root / 'outside').exists())

    def test_saved_encryption_fails_closed_and_explicit_plaintext(self):
        self.settings.write_text('{"encrypt":true}', encoding='utf-8')
        _, err = self.snapshot(expected=1)
        self.assertIn('Saved encryption preference', err)
        self.assertFalse(list(self.repo.iterdir()))
        snapshot = self.snapshot('--no-encrypt')
        self.assertTrue(snapshot.exists())
        self.assertEqual(json.loads(self.settings.read_text()), {'encrypt': True})

    def test_overlap_and_existing_restore_refused(self):
        a = self.snapshot()
        existing = self.root / 'restored'
        existing.mkdir()
        (existing / 'keep').write_bytes(b'keep')
        self.restore(a, expected=1)
        self.assertEqual((existing / 'keep').read_bytes(), b'keep')
        self.invoke('restore', a, '-o', self.repo / 'restore', expected=1)
        child = self.src / 'backup'
        child.mkdir()
        self.invoke('backup', self.src, '--to', child, expected=1)
        self.assertFalse(list(child.iterdir()))

    def test_guard_before_scan_and_non_bypassable_budget(self):
        with patch.object(zipit, 'broad_sources', return_value=[(self.src, 'protected')]), \
             patch.object(backup, 'scan') as scan:
            self.snapshot(expected=1, prompt=lambda _: False)
            scan.assert_not_called()
        with patch.object(zipit, 'MAX_READ_BYTES', 4):
            self.snapshot('--confirm-large', expected=1)
        self.assertFalse(list(self.repo.iterdir()))
        a = self.snapshot()
        with patch.object(zipit, 'LARGE_BYTES', 1):
            self.assertFalse(self.restore(a, expected=1, prompt=lambda _: False).exists())
            self.assertTrue(self.restore(a, 'approved', '--confirm-large').exists())

    def test_chain_length_and_manifest_limit(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        with patch.object(backup, 'MAX_CHAIN', 1):
            self.snapshot(previous=a, expected=1)
        with patch.object(backup, 'MAX_CHAIN_MANIFESTS', 1):
            self.assertFalse(self.restore(a, expected=1).exists())
        self.assertEqual(len(list(self.repo.glob('*.zip'))), 1)

    def test_aggregate_chain_budget(self):
        a = self.snapshot()
        self.put('a.txt', b'new')
        b = self.snapshot(previous=a)
        limits = []
        for path in (a, b):
            with zipfile.ZipFile(path) as archive:
                limits.append(archive.getinfo('manifest.json').file_size + 10)
        limit = max(limits)
        with patch.object(zipit, 'MAX_READ_BYTES', limit):
            self.assertFalse(self.restore(b, 'limited', '--confirm-large', expected=1).exists())
        self.assertFalse(self.stages())

    def test_space_failure_no_stage(self):
        with patch.object(shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(1,1,0)):
            self.snapshot(expected=1)
        a = self.snapshot()
        with patch.object(shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(1,1,0)):
            self.assertFalse(self.restore(a, expected=1).exists())
        self.assertFalse(self.stages())

    def test_stage_cleanup_on_verification_failure_and_interrupt(self):
        with patch.object(backup, 'verify_payload', side_effect=ValueError('corrupt stage')):
            self.snapshot(expected=1)
        self.assertFalse(list(self.repo.iterdir()))
        with patch.object(backup, 'recheck_source', side_effect=KeyboardInterrupt):
            self.snapshot(expected=1)
        self.assertFalse(list(self.repo.iterdir()))
        a = self.snapshot()
        original = backup.verify_payload
        def interrupt(core, record, budget, destinations=None):
            if destinations is not None:
                raise KeyboardInterrupt
            return original(core, record, budget, destinations)
        with patch.object(backup, 'verify_payload', side_effect=interrupt):
            self.assertFalse(self.restore(a, expected=1).exists())
        self.assertFalse(self.stages())

    def test_concurrent_destination_preserved(self):
        original = zipit.publish_noreplace
        def compete(stage, target, directory=False):
            if directory:
                target.mkdir()
                (target / 'other').write_bytes(b'other')
            else:
                target.write_bytes(b'other')
            return original(stage, target, directory)
        with patch.object(zipit, 'publish_noreplace', side_effect=compete):
            self.snapshot(expected=1)
        competing = list(self.repo.glob('*.zip'))
        self.assertEqual(len(competing), 1)
        self.assertEqual(competing[0].read_bytes(), b'other')
        a = self.snapshot()
        with patch.object(zipit, 'publish_noreplace', side_effect=compete):
            restored = self.restore(a, expected=1)
        self.assertEqual((restored / 'other').read_bytes(), b'other')
        self.assertFalse(self.stages())

    def test_source_namespace_change_detected_before_publish(self):
        original = backup.verify_payload
        def change(core, record, budget, destinations=None):
            result = original(core, record, budget, destinations)
            self.put('late.txt', b'late')
            return result
        with patch.object(backup, 'verify_payload', side_effect=change):
            _, err = self.snapshot(expected=1)
        self.assertIn('Source tree changed', err)
        self.assertFalse(list(self.repo.iterdir()))

    def test_permission_failure_cleans_restore(self):
        a = self.snapshot()
        original = backup.verify_payload
        def deny(core, record, budget, destinations=None):
            if destinations:
                raise PermissionError('destination denied')
            return original(core, record, budget, destinations)
        with patch.object(backup, 'verify_payload', side_effect=deny):
            self.assertFalse(self.restore(a, expected=1).exists())
        self.assertFalse(self.stages())


if __name__ == '__main__':
    unittest.main()
