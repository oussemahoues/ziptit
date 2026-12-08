"""Backup lifecycle acceptance: immutable schema-1 state and bounded inspection."""
import contextlib
import hashlib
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


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src, self.repo, self.out = [self.root / n for n in ('source', 'repo', 'out')]
        for p in (self.src, self.repo, self.out):
            p.mkdir()
        self.settings = self.root / 'config.json'
        config = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.settings)})
        config.start()
        self.addCleanup(config.stop)

    def invoke(self, *args, expected=0, prompt=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = zipit.main([str(a) for a in args], confirmation_prompt=prompt)
        self.assertEqual(code, expected, (out.getvalue(), err.getvalue()))
        return out.getvalue(), err.getvalue()

    def snapshot(self, previous=None):
        args = [] if previous is None else ['--previous', previous]
        return Path(self.invoke('backup', self.src, '--to', self.repo, '-q', *args)[0].strip())

    def put(self, name, data):
        p = self.src / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def state(self, directory):
        return {p.relative_to(directory).as_posix(): None if p.is_dir() else p.read_bytes()
                for p in directory.rglob('*')}

    def no_stage(self):
        self.assertEqual(list(self.root.rglob('.zipit-stage-*.partial')), [])

    def pair(self):
        self.put('a.txt', b'one')
        self.put('remove.txt', b'old')
        self.put('same.txt', b'same')
        first = self.snapshot()
        self.put('a.txt', b'two')
        (self.src / 'remove.txt').unlink()
        self.put('new/sub.txt', b'new')
        (self.src / 'empty').mkdir()
        return first, self.snapshot(first)

    def test_list_empty_and_unrelated_names(self):
        (self.repo / 'other.zip').write_bytes(b'not zip')
        (self.repo / 'folder').mkdir()
        before = self.state(self.repo)
        out, _ = self.invoke('backup', 'list', self.repo)
        self.assertIn('Snapshots: 0', out)
        self.assertEqual(self.state(self.repo), before)
        self.assertFalse(self.settings.exists())

    def test_list_metadata_only_and_branch_cache(self):
        first, second = self.pair()
        self.put('branch.txt', b'branch')
        third = self.snapshot(first)
        before = self.state(self.repo)
        with patch.object(backup, 'inspect_snapshot', wraps=backup.inspect_snapshot) as inspect, patch.object(backup, 'verify_payload', side_effect=AssertionError('read payload')):
            out, _ = self.invoke('backup', 'list', self.repo)
        self.assertEqual(inspect.call_count, 3)
        self.assertEqual(out.count('METADATA_VALID '), 3)
        self.assertIn('depth=2', out)
        self.assertIn('NOT VERIFIED', out)
        self.assertIn(backup.snapshot_id(third), out)
        self.assertEqual(self.state(self.repo), before)

    def test_missing_and_invalid_snapshots_are_distinct(self):
        first, second = self.pair()
        first.unlink()
        (self.repo / 'snapshot-bad.zip').write_bytes(b'bad')
        out, _ = self.invoke('backup', 'list', self.repo, expected=1)
        self.assertIn('INCOMPLETE ', out)
        self.assertIn('INVALID ', out)
        self.invoke('backup', 'check', second, expected=1)
        self.no_stage()

    def test_corrupt_old_payload_not_detected_by_list_but_check_fails(self):
        first, second = self.pair()
        with zipfile.ZipFile(first) as z:
            entries = [(i, z.read(i)) for i in z.infolist()]
        with zipfile.ZipFile(first, 'w') as z:
            for info, data in entries:
                z.writestr(info, b'bad' if info.filename == 'data/a.txt' else data)
        out, _ = self.invoke('backup', 'list', self.repo)
        self.assertEqual(out.count('METADATA_VALID '), 2)
        _, err = self.invoke('backup', 'check', second, expected=1)
        self.assertIn('content hash mismatch', err)
        self.no_stage()

    def test_check_quiet_read_only(self):
        first, second = self.pair()
        before = self.state(self.repo)
        out, err = self.invoke('backup', 'check', second, '-q')
        self.assertEqual(out, '')
        self.assertIn('Verified snapshot:', err)
        self.assertIn('Chain: 2 archives', err)
        self.assertEqual(self.state(self.repo), before)
        self.assertFalse(self.settings.exists())

    def test_diff_uses_complete_hash_states_and_shared_verification(self):
        first, second = self.pair()
        before = self.state(self.repo)
        with patch.object(backup, 'verify_payload', wraps=backup.verify_payload) as read:
            out, _ = self.invoke('backup', 'diff', first, second)
        self.assertEqual(read.call_count, 2)
        self.assertIn("MODIFIED 'a.txt'", out)
        self.assertIn("REMOVED 'remove.txt'", out)
        self.assertIn("ADDED 'new/sub.txt'", out)
        self.assertIn('UNCHANGED: 1', out)
        self.assertEqual(self.state(self.repo), before)

    def test_diff_same_snapshot_and_type_changes(self):
        self.put('a', b'a')
        first = self.snapshot()
        (self.src / 'a').unlink()
        (self.src / 'a').mkdir()
        second = self.snapshot(first)
        out, _ = self.invoke('backup', 'diff', first, second)
        self.assertIn("MODIFIED 'a'", out)
        with patch.object(backup, 'verify_payload', wraps=backup.verify_payload) as read:
            out, _ = self.invoke('backup', 'diff', second, second)
        self.assertIn('ADDED: 0 | MODIFIED: 0 | REMOVED: 0 | UNCHANGED: 1', out)
        self.assertEqual(read.call_count, 2)

    def test_diff_rejects_scope_mismatch(self):
        first = self.snapshot()
        other = Path(self.invoke('backup', self.src, '--to', self.repo, '--exclude', '*.txt', '-q')[0].strip())
        _, err = self.invoke('backup', 'diff', first, other, expected=1)
        self.assertIn('scopes differ', err)

    def test_consolidate_preview_and_independent_restore(self):
        first, second = self.pair()
        before = self.state(self.repo)
        expected = self.state(self.src)
        out, _ = self.invoke('backup', 'consolidate', second, '--to', self.out, '--dry-run', '-q')
        self.assertIn('Would consolidate', out)
        self.assertEqual(list(self.out.iterdir()), [])
        # The live source is not consulted by consolidation.
        shutil.rmtree(self.src)
        consolidated = Path(self.invoke('backup', 'consolidate', second, '--to', self.out, '-q')[0].strip())
        self.assertEqual(self.state(self.repo), before)
        with zipfile.ZipFile(consolidated) as z:
            raw = z.read(backup.MANIFEST)
            doc = json.loads(raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), backup.snapshot_id(consolidated))
            self.assertIsNone(doc['parent'])
            self.assertIsNone(doc['baseline'])
            self.assertEqual(doc['deleted'], [])
            self.assertEqual(z.namelist(), [backup.MANIFEST] + [backup.PREFIX + p for p in doc['payload']])
        shutil.rmtree(self.repo)
        restored = self.root / 'restored'
        self.invoke('restore', consolidated, '-o', restored)
        self.assertEqual(self.state(restored), expected)
        self.no_stage()

    def test_consolidate_empty_tree_same_repository(self):
        first = self.snapshot()
        before = first.read_bytes()
        result = Path(self.invoke('backup', 'consolidate', first, '--to', self.repo, '-q')[0].strip())
        self.assertNotEqual(first, result)
        self.assertEqual(first.read_bytes(), before)
        self.invoke('backup', 'check', result)
        restored = self.root / 'restored'
        self.invoke('restore', result, '-o', restored)
        self.assertEqual(list(restored.iterdir()), [])

    def test_encryption_saved_refusal_and_read_only_allowed(self):
        first, second = self.pair()
        self.settings.write_text('{"encrypt": true}', encoding='utf-8')
        before = self.settings.read_bytes()
        self.invoke('backup', 'check', second)
        with patch.object(backup, 'inspect_snapshot', side_effect=AssertionError('read before authorization')) as read:
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        read.assert_not_called()
        self.assertIn('plaintext', err)
        self.invoke('backup', 'consolidate', second, '--to', self.out, '--no-encrypt')
        self.assertEqual(self.settings.read_bytes(), before)

    def test_list_aggregate_budgets_and_consent(self):
        first, second = self.pair()
        with patch.object(zipit, 'MAX_BATCH_ARCHIVES', 1):
            _, err = self.invoke('backup', 'list', self.repo, '--confirm-large', expected=1)
        self.assertIn('archive count', err)
        with patch.object(zipit, 'LARGE_ENTRIES', 1):
            _, err = self.invoke('backup', 'list', self.repo, expected=1, prompt=lambda _: False)
        self.assertIn('cancelled', err)
        central = sum(1 for _ in self.repo.iterdir())
        with patch.object(zipit, 'MAX_CENTRAL_BYTES', central):
            _, err = self.invoke('backup', 'list', self.repo, '--confirm-large', expected=1)
        self.assertIn('central directory limit', err)

    def test_aggregate_manifests_and_diff_union(self):
        first, second = self.pair()
        with zipfile.ZipFile(first) as z:
            n1 = len(z.read(backup.MANIFEST))
        with zipfile.ZipFile(second) as z:
            n2 = len(z.read(backup.MANIFEST))
        with patch.object(backup, 'MAX_CHAIN_MANIFESTS', n1 + n2 - 1):
            _, err = self.invoke('backup', 'diff', first, second, '--confirm-large', expected=1)
        self.assertIn('aggregate lifecycle manifest', err)

    def test_consolidate_disk_failure_and_cancel(self):
        first, second = self.pair()
        before = self.state(self.repo)
        with patch.object(backup.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(1, 1, 0)):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('free space', err)
        with patch.object(zipit, 'LARGE_BYTES', 1):
            self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1, prompt=lambda _: False)
        self.assertEqual(self.state(self.repo), before)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_consolidate_readback_failure_and_interrupt_cleanup(self):
        first, second = self.pair()
        before = self.state(self.repo)
        original = backup.verify_payload
        def fail(core, record, budget, destinations=None):
            if record['path'].parent == self.out:
                raise KeyboardInterrupt()
            return original(core, record, budget, destinations)
        with patch.object(backup, 'verify_payload', side_effect=fail):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('Interrupted', err)
        self.assertEqual(self.state(self.repo), before)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_consolidate_concurrent_target_preserved(self):
        first, second = self.pair()
        def race(stage, target, directory=False):
            target.write_bytes(b'other writer')
            raise FileExistsError('concurrent target')
        with patch.object(zipit, 'publish_noreplace', side_effect=race):
            self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertEqual([p.read_bytes() for p in self.out.iterdir()], [b'other writer'])
        self.no_stage()

    def test_consolidate_rechecks_source_and_settings(self):
        first, second = self.pair()
        original = backup.verify_payload
        def change(core, record, budget, destinations=None):
            result = original(core, record, budget, destinations)
            if record['path'].parent == self.out:
                self.settings.write_text('{"encrypt": true}', encoding='utf-8')
            return result
        with patch.object(backup, 'verify_payload', side_effect=change):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('Settings changed', err)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_consolidate_detects_predecessor_mutation_before_publish(self):
        first, second = self.pair()
        original = backup.verify_payload
        def change(core, record, budget, destinations=None):
            result = original(core, record, budget, destinations)
            if record['path'].parent == self.out:
                with first.open('ab') as f:
                    f.write(b'changed')
            return result
        with patch.object(backup, 'verify_payload', side_effect=change):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('Source changed', err)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_consolidate_stage_write_error(self):
        first, second = self.pair()
        before = self.state(self.repo)
        original = zipfile.ZipFile.open
        def fail(z, name, mode='r', *args, **kwargs):
            if mode == 'w' and isinstance(name, zipfile.ZipInfo) and name.filename.startswith('data/'):
                raise OSError('synthetic stage disk failure')
            return original(z, name, mode, *args, **kwargs)
        with patch.object(zipfile.ZipFile, 'open', new=fail):
            _, err = self.invoke('backup', 'consolidate', second, '--to', self.out, expected=1)
        self.assertIn('stage disk failure', err)
        self.assertEqual(self.state(self.repo), before)
        self.assertEqual(list(self.out.iterdir()), [])
        self.no_stage()

    def test_repository_scan_counts_unrelated_names(self):
        for i in range(3):
            (self.repo / str(i)).mkdir()
        with patch.object(zipit, 'MAX_READ_ENTRIES', 2):
            _, err = self.invoke('backup', 'list', self.repo, '--confirm-large', expected=1)
        self.assertIn('Hard archive read limit', err)

    def test_aggregate_central_budget_across_individually_valid_archives(self):
        first, second = self.pair()
        sizes = []
        for p in (first, second):
            with p.open('rb') as f:
                sizes.append(zipfile._EndRecData(f)[zipfile._ECD_SIZE])
        with patch.object(zipit, 'MAX_CENTRAL_BYTES', max(sizes)):
            _, err = self.invoke('backup', 'diff', first, second, '--confirm-large', expected=1)
        self.assertIn('aggregate lifecycle central', err)

    def test_lifecycle_refuses_redirected_ancestor(self):
        first = self.snapshot()
        redirect = self.root / 'redirect'
        try:
            redirect.symlink_to(self.repo, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        self.addCleanup(redirect.unlink)
        with patch.object(backup, 'inspect_snapshot', side_effect=AssertionError('followed link')) as read:
            _, err = self.invoke('backup', 'check', redirect / first.name, expected=1)
        self.assertIn('reparse point', err)
        read.assert_not_called()
        self.invoke('backup', 'list', redirect, expected=1)
        self.invoke('backup', 'consolidate', first, '--to', redirect, expected=1)

    def test_noncanonical_parent_path_refused(self):
        first = self.snapshot()
        with patch.object(backup, 'inspect_snapshot', side_effect=AssertionError('read path')) as read:
            _, err = self.invoke('backup', 'check', self.repo / '..' / self.repo.name / first.name, expected=1)
        self.assertIn('parent-directory', err)
        read.assert_not_called()

    def test_reserved_source_and_help(self):
        source = self.root / 'list'
        source.mkdir()
        # Absolute path remains an ordinary backup input.
        path = Path(self.invoke('backup', source, '--to', self.repo, '-q')[0].strip())
        self.assertTrue(path.is_file())
        for op in backup.LIFECYCLE:
            with patch.object(backup, 'inspect_snapshot', side_effect=AssertionError('unexpected access')), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    zipit.main(['backup', op, '--help'])
                self.assertEqual(cm.exception.code, 0)


if __name__ == '__main__':
    unittest.main()
