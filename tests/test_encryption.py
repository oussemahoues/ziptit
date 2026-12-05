"""Encryption policy tests and optional real-backend interoperability tests."""
import contextlib
import getpass
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import zipit

# Fixed public test fixture, never an actual user password.
SECRET = 'test-only-passphrase-2026'
try:
    BACKEND = zipit.aes_backend()
except RuntimeError:
    BACKEND = None


class EncryptionFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / 'input.txt'
        self.file.write_bytes(b'hello world')
        self.target = self.root / 'output.zip'
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.root / 'config.json')})
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, prompt=None, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = zipit.main([str(a) for a in args], password_prompt=prompt)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected, out.getvalue() + err.getvalue())
        self.assertNotIn(SECRET, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()


class EncryptionPolicyTests(EncryptionFixture):
    def test_implicit_home_refused_before_scan(self):
        with patch.object(Path, 'home', return_value=Path.cwd()), \
                patch.object(sys, 'stdin', io.StringIO('')), \
                patch.object(zipit, 'manifest') as scan:
            _, err = self.invoke('--dry-run', expected=1)
        self.assertIn('entire home/profile directory', err)
        scan.assert_not_called()

    def test_explicit_source_from_home_allowed(self):
        with patch.object(Path, 'home', return_value=Path.cwd()):
            self.invoke(self.file, '-o', self.target)
        self.assertTrue(self.target.is_file())

    def test_missing_backend_fails_closed(self):
        with patch.object(zipit, 'aes_backend', side_effect=RuntimeError('Install optional AES backend')), \
                patch.object(zipit, 'terminal_password') as prompt:
            self.invoke('--encrypt', self.file, '-o', self.target, expected=1)
        self.assertFalse(self.target.exists())
        prompt.assert_not_called()

    def test_old_backend_rejected(self):
        with patch.object(zipit.metadata, 'version', return_value='0.3.6'):
            with self.assertRaisesRegex(RuntimeError, 'pyzipper==0.4.0'):
                zipit.aes_backend()

    def test_plain_zip_never_loads_backend(self):
        with patch.object(zipit, 'aes_backend', side_effect=AssertionError('Unexpected AES')):
            self.invoke(self.file, '-o', self.target, '--verify')
            self.invoke('--check', self.target)
            self.invoke('--extract', self.target)
        self.assertEqual((self.root / 'output/input.txt').read_bytes(), b'hello world')

    def test_dry_run_never_prompts_or_loads_backend(self):
        with patch.object(zipit, 'aes_backend') as backend, patch.object(zipit, 'terminal_password') as prompt:
            out, _ = self.invoke('--encrypt', self.file, '-o', self.target, '--dry-run')
        self.assertIn('AES-256', out)
        self.assertFalse(self.target.exists())
        backend.assert_not_called()
        prompt.assert_not_called()

    def test_no_files_cannot_claim_encryption(self):
        empty = self.root / 'empty'
        empty.mkdir()
        with patch.object(zipit, 'aes_backend') as backend:
            self.invoke('--encrypt', empty, '-o', self.target, expected=1)
        self.assertFalse(self.target.exists())
        backend.assert_not_called()

    def test_password_mismatch_and_short_password_leave_no_archive(self):
        for answers in ([SECRET, 'different-test-passphrase'], ['short']):
            with self.subTest(answers=len(answers)), patch.object(zipit, 'aes_backend'):
                self.invoke('--encrypt', self.file, '-o', self.target, prompt=lambda _: answers.pop(0), expected=1)
            self.assertFalse(self.target.exists())

    def test_cancelled_prompt_leaves_no_archive(self):
        def cancel(_):
            raise KeyboardInterrupt
        with patch.object(zipit, 'aes_backend'):
            self.invoke('--encrypt', self.file, '-o', self.target, prompt=cancel, expected=1)
        self.assertFalse(self.target.exists())

    def test_echo_fallback_is_refused(self):
        def fallback(_):
            warnings.warn('Password input may echo', getpass.GetPassWarning)
            return SECRET
        with patch.object(zipit.getpass, 'getpass', side_effect=fallback):
            with self.assertRaisesRegex(ValueError, 'Hidden password entry'):
                zipit.terminal_password('test')

    def test_encryption_preference_never_stores_password(self):
        self.invoke('settings', 'set', 'encrypt', 'true')
        cfg = (self.root / 'config.json').read_text()
        self.assertIn('"encrypt": true', cfg)
        # An unknown settings key is rejected by argparse. Do not pass real secrets as argv.
        self.invoke('settings', 'set', 'password', 'dummy', expected=2)
        self.assertEqual((self.root / 'config.json').read_text(), cfg)
        with patch.object(zipit, 'aes_backend', side_effect=AssertionError('Unexpected AES')):
            self.invoke(self.file, '-o', self.target, '--no-encrypt')
            self.invoke('--extract', self.target)

    def test_legacy_or_malformed_encryption_refused(self):
        info = zipfile.ZipInfo('a.txt')
        info.flag_bits = 1
        with self.assertRaisesRegex(ValueError, 'not ZipCrypto'):
            zipit.aes_details(info)
        info.compress_type = 99
        with self.assertRaisesRegex(zipfile.BadZipFile, 'Invalid WinZip AES'):
            zipit.aes_details(info)

    def test_explorer_shortcut_present(self):
        script = zipit.explorer_script('install')
        self.assertIn('zipit - ZIP selection (password protected).lnk', script)
        self.assertIn('--explorer-encrypt', script)
        self.assertNotIn(SECRET, script)

    def test_no_password_arguments(self):
        self.invoke('--password', 'dummy', expected=2)
        self.assertFalse(self.target.exists())


@unittest.skipUnless(BACKEND is not None, 'optional AES backend unavailable')
class RealAESTests(EncryptionFixture):
    def create_encrypted(self, source=None, target=None):
        return self.invoke('--encrypt', source or self.file, '-o', target or self.target,
                           '--no-verify', prompt=lambda _: SECRET)

    def test_aes_roundtrip_unicode_empty_and_large(self):
        directory = self.root / 'r\u00e9sum\u00e9'
        directory.mkdir()
        (directory / 'empty').mkdir()
        (directory / 'zero.txt').touch()
        (directory / 'large.bin').write_bytes(os.urandom(3 * 1024 * 1024))
        (directory / 'small.txt').write_bytes(b'hi')
        out, err = self.create_encrypted(directory)
        self.assertIn('AES-256 AE-2 ZIP verified', out)
        self.assertIn('not filenames', err)
        with zipfile.ZipFile(self.target) as z:
            for info in z.infolist():
                if not info.is_dir():
                    self.assertEqual(zipit.aes_details(info), (2, 3))
                    self.assertEqual(info.CRC, 0)
                    with self.assertRaises(RuntimeError):
                        z.read(info)
        with patch.object(zipit, 'terminal_password', side_effect=AssertionError('List prompted')):
            self.invoke('--list', self.target)
            self.invoke('--extract', self.target, '--dry-run')
        self.invoke('--check', self.target, prompt=lambda _: SECRET)
        self.invoke('--extract', self.target, prompt=lambda _: SECRET)
        for source in directory.rglob('*'):
            extracted = self.root / 'output' / directory.name / source.relative_to(directory)
            if source.is_dir():
                self.assertTrue(extracted.is_dir())
            else:
                self.assertEqual(source.read_bytes(), extracted.read_bytes())

    def test_password_retry_and_wrong_password_cleanup(self):
        self.create_encrypted()
        attempts = ['incorrect', 'incorrect', SECRET]
        self.invoke('--check', self.target, prompt=lambda _: attempts.pop(0))
        self.assertFalse(attempts)
        self.invoke('--extract', self.target, prompt=lambda _: 'incorrect', expected=1)
        self.assertFalse(self.root.joinpath('output').exists())
        self.invoke('--extract', self.target, prompt=lambda _: SECRET)

    def test_ciphertext_and_empty_file_tag_tamper_detected(self):
        for content in (b'', b'hello world'):
            with self.subTest(size=len(content)):
                self.file.write_bytes(content)
                self.create_encrypted()
                with zipfile.ZipFile(self.target) as z:
                    info = z.infolist()[0]
                data = bytearray(self.target.read_bytes())
                name_size, extra_size = struct.unpack_from('<HH', data, info.header_offset + 26)
                start = info.header_offset + 30 + name_size + extra_size
                data[start + info.compress_size - 1] ^= 0x01
                self.target.write_bytes(data)
                self.invoke('--check', self.target, prompt=lambda _: SECRET, expected=1)
                self.invoke('--extract', self.target, prompt=lambda _: SECRET, expected=1)
                self.assertFalse(self.root.joinpath('output').exists())
                self.target.unlink()

    def test_encrypted_traversal_rejected_before_prompt(self):
        with BACKEND.AESZipFile(str(self.target), 'w', compression=BACKEND.ZIP_DEFLATED) as z:
            z.setpassword(SECRET.encode())
            z.setencryption(BACKEND.WZ_AES, nbits=256, force_wz_aes_version=2)
            z.writestr('../escape.txt', b'bad')
        with patch.object(zipit, 'terminal_password', side_effect=AssertionError('Unsafe archive prompted')):
            self.invoke('--extract', self.target, expected=1)
        self.assertFalse(self.root.joinpath('output').exists())

    def test_mandatory_verification_rejects_plaintext_fallback(self):
        with zipfile.ZipFile(self.target, 'w') as z:
            z.write(self.file, self.file.name)
        with self.assertRaisesRegex(zipfile.BadZipFile, 'AES-256'):
            zipit.verify_encrypted_archive(self.target, [(self.file, self.file.name, 11)], SECRET.encode())

    def test_mandatory_verification_failure_cleans_output(self):
        with patch.object(zipit, 'verify_encrypted_archive', side_effect=zipfile.BadZipFile('authentication failed')), \
                patch.object(zipit, 'copy_path') as copy:
            self.invoke('--encrypt', self.file, '-o', self.target, '--copy', '--no-verify',
                        prompt=lambda _: SECRET, expected=1)
        self.assertFalse(self.target.exists())
        copy.assert_not_called()

    def test_aes_understated_uncompressed_size_rejected(self):
        self.create_encrypted()
        # AE-2 authenticates ciphertext, not the declared uncompressed size.
        # Modify metadata only; authentication of the ciphertext is unchanged.
        data = bytearray(self.target.read_bytes())
        central = data.rfind(b'PK\x01\x02')
        struct.pack_into('<I', data, 22, 5)
        struct.pack_into('<I', data, central + 24, 5)
        self.target.write_bytes(data)
        self.invoke('--check', self.target, prompt=lambda _: SECRET, expected=1)
        self.invoke('--extract', self.target, prompt=lambda _: SECRET, expected=1)
        self.assertFalse(self.root.joinpath('output').exists())
        self.assertFalse(list(self.root.glob('.zipit-stage-*.partial')))

    def test_batch_mixed_archives(self):
        self.create_encrypted()
        plain = self.root / 'plain.zip'
        with zipfile.ZipFile(plain, 'w') as z:
            z.writestr('ordinary.txt', b'ok')
        calls = []
        self.invoke('--extract', self.target, plain, prompt=lambda label: calls.append(label) or SECRET)
        self.assertEqual(len(calls), 1)
        self.assertEqual((self.root / 'plain/ordinary.txt').read_bytes(), b'ok')
        self.assertEqual((self.root / 'output/input.txt').read_bytes(), b'hello world')

    def test_explorer_encrypted_selection_dispatch(self):
        with patch.object(sys, 'platform', 'linux'), patch.object(zipit, 'terminal_password', return_value=SECRET):
            self.invoke('--explorer-encrypt', self.file)
        with zipfile.ZipFile(self.file.with_name('input.txt.zip')) as z:
            self.assertEqual(zipit.aes_details(z.infolist()[0]), (2, 3))

    def test_desktop_streamed_aes_roundtrip_and_cancel(self):
        # Exercise the same bounded-chunk write path as the Explorer worker.
        import zipit_desktop as desktop
        self.file.write_bytes(os.urandom(2 * 1024 * 1024))
        state = desktop.ProgressState()
        with desktop.using_progress(state):
            self.invoke(self.file, '-o', self.target, '--encrypt', prompt=lambda _: SECRET)
        self.invoke('--extract', self.target, prompt=lambda _: SECRET)
        self.assertEqual((self.root / 'output/input.txt').read_bytes(), self.file.read_bytes())
        self.target.unlink()
        state = desktop.ProgressState()
        original = state.checkpoint
        def cancel(phase=None, done=None, total=None):
            if phase and phase.startswith('Compressing') and done and done < total:
                state.cancel()
            original(phase, done, total)
        state.checkpoint = cancel
        with desktop.using_progress(state):
            self.invoke(self.file, '-o', self.target, '--encrypt', prompt=lambda _: SECRET, expected=1)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob('.zipit-stage-*.partial')))

    def test_independent_7zip_interoperability(self):
        # Password on argv here is an intentionally public test fixture, not user data.
        tool = shutil.which('7z') or shutil.which('7zz') or shutil.which('7za')
        if not tool:
            if os.environ.get('ZIPIT_REQUIRE_7ZIP') == '1':
                self.fail('Independent 7-Zip tool required by CI')
            self.skipTest('independent 7-Zip executable unavailable')
        self.create_encrypted()
        proc = subprocess.run([tool, 't', '-p' + SECRET, str(self.target)], capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors='replace'))
        independent = self.root / 'independent.zip'
        proc = subprocess.run([tool, 'a', '-tzip', '-mem=AES256', '-p' + SECRET,
                               str(independent), self.file.name], cwd=self.root, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors='replace'))
        self.invoke('--extract', independent, prompt=lambda _: SECRET)
        self.assertEqual((self.root / 'independent/input.txt').read_bytes(), self.file.read_bytes())



if __name__ == '__main__':
    unittest.main()
