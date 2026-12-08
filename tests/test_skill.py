"""v1.4 Standard/Studio contract tests; no host import/activation inference."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import zipit
import zipit_skill as skill

SCRIPT = Path(zipit.__file__).resolve()
ROOT = SCRIPT.parent
VALID = b'---\nname: sample\ndescription: Test Skill.\n---\n# Instructions\nDo the authorized task.\n'
FIXTURE_BLOBS = {
    'SKILL.md': '776beffb17a530646bf417af495fa0f9ceaa8d8f',
    'agents/openai.yaml': 'd27191109fddf88a2c7f7f53256d1a383edb7a45',
    'references/backup.md': '5e36ceefa72371ac9a72e9aa6bd9b10cc7374b65',
    'references/cli-contract.md': '92cf2bb4eec03620fa5a3867be9dc23b2bd14033',
    'references/framework.md': '39cd4e1e917f5acdb5c25adc04df40f1532fa427',
    'references/host.md': '0f3ad729bdf529bfe2e7b33d3df2eefae1749ae5',
    'tests/trigger-eval.json': '78fb08606f524e6e79d997261b2a4fc1c5479657',
}


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


class DependencyTests(unittest.TestCase):
    def test_help_without_backend(self):
        for argv in (['skill', '--help'], ['skill', 'pack', '--help'], ['skill', 'check', '--help']):
            with self.subTest(argv=argv), patch.object(skill, 'yaml_backend', side_effect=AssertionError('backend imported')), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    zipit.main(argv)
                self.assertEqual(cm.exception.code, 0)

    def test_missing_backend_before_source_access(self):
        with patch.object(skill, 'yaml_backend', side_effect=skill.SkillError('missing backend')), patch.object(skill, 'safe_path', side_effect=AssertionError('source accessed')) as access, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(zipit.main(['skill', 'pack', 'not-selected']), 1)
            access.assert_not_called()

    def test_mismatched_backend(self):
        with patch.object(skill.importlib.metadata, 'version', return_value='6.0.0'):
            with self.assertRaisesRegex(skill.SkillError, 'PyYAML==6.0.3'):
                skill.yaml_backend()

    def test_deferred_profiles_rejected_before_reads(self):
        for profile in ('chatgpt', 'claude'):
            with self.subTest(profile=profile), patch.object(skill, 'yaml_backend', side_effect=AssertionError('backend imported')), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    zipit.main(['skill', 'pack', '.', '--profile', profile])
                self.assertEqual(cm.exception.code, 2)


class MetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.backend = skill.yaml_backend()
        except skill.SkillError as exc:
            raise unittest.SkipTest(str(exc))

    def validate(self, raw=VALID, extra=None, profile='standard', root='sample'):
        documents = {'SKILL.md': raw}
        inventory = {'SKILL.md': False}
        for name, value in (extra or {}).items():
            inventory[name] = value is None
            if value is not None and name.lower().endswith('.md'):
                documents[name] = value
        return skill.validate_inventory(root, inventory, documents, profile, self.backend)

    def with_metadata(self, body, suffix='Do the task.'):
        return ('---\n' + body + '\n---\n' + suffix + '\n').encode()

    def test_minimal_and_optional_fields(self):
        meta, warnings_ = self.validate()
        self.assertEqual(meta['name'], 'sample')
        raw = self.with_metadata('name: sample\ndescription: >-\n  Test description.\nlicense: MIT\ncompatibility: Python 3.8+\nmetadata:\n  author: example\n  version: "1.0"\nallowed-tools: Bash Read')
        meta, _ = self.validate(raw)
        self.assertEqual(meta['metadata']['version'], '1.0')
        self.assertEqual(meta['license'], 'MIT')

    def test_bom_crlf_and_unicode(self):
        raw = b'\xef\xbb\xbf' + VALID.replace(b'Test Skill.', 'Vérification'.encode()).replace(b'\n', b'\r\n')
        self.assertEqual(self.validate(raw)[0]['description'], 'Vérification')

    def test_bad_slugs(self):
        for name in ('Sample', 'a--b', '-a', 'a-', 'a_b', 'é', 'a' * 65, ''):
            with self.subTest(name=name), self.assertRaises(skill.SkillError):
                self.validate(self.with_metadata('name: ' + json.dumps(name) + '\ndescription: test'), root=name)
        self.validate(self.with_metadata('name: "true"\ndescription: test'), root='true')
        with self.assertRaises(skill.SkillError):
            self.validate(self.with_metadata('name: true\ndescription: test'), root='true')
        with self.assertRaises(skill.SkillError):
            self.validate(root='other')

    def test_invalid_required_fields(self):
        for raw in (b'no frontmatter', b'---\nname: sample\n', self.with_metadata('description: x'),
                    self.with_metadata('name: sample'), self.with_metadata('name: sample\ndescription: ""'),
                    self.with_metadata('name: sample\ndescription: true'),
                    self.with_metadata('name: sample\ndescription: ' + 'x' * 1025),
                    self.with_metadata('name: sample\ndescription: x', suffix=' '),
                    VALID + b'\xff', VALID + b'\0'):
            with self.subTest(raw=raw[:80]), self.assertRaises(skill.SkillError):
                self.validate(raw)

    def test_invalid_optional_fields(self):
        for field in ('license: 123', 'compatibility: []', 'compatibility: ' + 'x' * 501,
                      'metadata: [x]', 'metadata: {version: 1}', 'allowed-tools: [Bash]', 'unknown: x'):
            with self.subTest(field=field[:80]), self.assertRaises(skill.SkillError):
                self.validate(self.with_metadata('name: sample\ndescription: x\n' + field))

    def test_duplicate_yaml_keys_including_nested(self):
        for text in ('name: sample\nname: sample\ndescription: x',
                     'name: sample\ndescription: x\nmetadata: {a: x, a: y}',
                     'name: sample\ndescription: x\nmetadata: {1: x}'):
            with self.subTest(text=text), self.assertRaises(skill.SkillError):
                self.validate(self.with_metadata(text))

    def test_yaml_alias_anchor_tag_merge_multidoc(self):
        for text in ('name: &a sample\ndescription: *a',
                     'name: sample\ndescription: !!str x',
                     'name: sample\ndescription: !!python/object/apply:os.system [bad]',
                     'name: sample\ndescription: x\nmetadata: {<<: {a: x}}',
                     'name: sample\ndescription: [x',
                     'name: sample\ndescription: x\n...\n---\nname: sample'):
            with self.subTest(text=text), self.assertRaises(skill.SkillError):
                # Use direct YAML parse for embedded document delimiters.
                skill.parse_yaml(text, self.backend)

    def test_yaml_limits_before_construct(self):
        with patch.object(skill, 'MAX_YAML_DEPTH', 4), self.assertRaisesRegex(skill.SkillError, 'limit'):
            skill.parse_yaml('x: ' + '[' * 10 + '0' + ']' * 10, self.backend)
        with patch.object(skill, 'MAX_YAML_NODES', 8), self.assertRaisesRegex(skill.SkillError, 'limit'):
            skill.parse_yaml('x: [1,2,3,4,5,6,7,8,9]', self.backend)
        with patch.object(skill, 'MAX_FRONTMATTER', 32), self.assertRaisesRegex(skill.SkillError, 'limit'):
            self.validate()
        with patch.object(skill, 'MAX_DOCUMENT', 32), self.assertRaisesRegex(skill.SkillError, 'limit'):
            self.validate()

    def test_aggregate_document_budget(self):
        with patch.object(skill, 'MAX_DOCUMENT_TOTAL', len(VALID) + 1), self.assertRaisesRegex(skill.SkillError, 'Aggregate'):
            self.validate(extra={'notes.md': b'text'})

    def test_explicit_license_reference(self):
        raw = self.with_metadata('name: sample\ndescription: x\nlicense: LICENSE.txt')
        with self.assertRaises(skill.SkillError):
            self.validate(raw)
        self.validate(raw, {'LICENSE.txt': b'license notice'})
        with self.assertRaises(skill.SkillError):
            self.validate(self.with_metadata('name: sample\ndescription: x\nlicense: ../outside.txt'))

    def test_long_instruction_warning_not_failure(self):
        _, w = self.validate(VALID + b'line\n' * 501)
        self.assertTrue(any('500' in line for line in w))

    def test_nonempty_framework_and_explicit_link(self):
        raw = VALID + b'\n[Framework](references/framework.md)\n'
        self.validate(raw, {'references': None, 'references/framework.md': b'Framework'}, 'studio')
        for doc, extra in ((VALID, {'references/framework.md': b'Framework'}),
                           (raw, {'references/framework.md': b'  '}), (raw, {}),
                           (VALID + b'\n[unused]: references/framework.md\n', {'references/framework.md': b'Framework'})):
            with self.subTest(doc=doc[-70:]), self.assertRaises(skill.SkillError):
                self.validate(doc, extra, 'studio')

    def test_reference_forms_and_nested_document(self):
        raw = VALID + b'\n[Guide](references/guide.md#section "title")\n![Asset](<assets/my file.png>)\n[Other][id]\n[id]: assets/a%20b.png\n`scripts/do.py`\n[External](https://example.invalid/doc)\n[Heading](#title)\n'
        extra = {'references/guide.md': b'[Root](../SKILL.md)\n', 'assets/my file.png': b'png',
                 'assets/a b.png': b'png', 'scripts/do.py': b'raise RuntimeError("not executed")'}
        self.validate(raw, extra)

    def test_reference_preserves_angle_bracket_path_spelling(self):
        raw = VALID + b'\n[File](< leading.txt>)\n'
        self.validate(raw, {' leading.txt': b'file'})
        with self.assertRaises(skill.SkillError):
            self.validate(raw, {'leading.txt': b'wrong file'})
        with self.assertRaises(skill.SkillError):
            self.validate(VALID + b'\n[Directory](file.txt/)\n', {'file.txt': b'file'})

    def test_reference_examples_ignored(self):
        raw = VALID + b'\n```md\n[example](missing.md)\n```\n    [example](missing.md)\n`[literal](missing.md)`\n'
        self.validate(raw)

    def test_reference_escapes_and_missing_case(self):
        for target in ('../outside.txt', '%2e%2e/outside.txt', '/etc/passwd', '%2fetc/passwd',
                       'C:/secret.txt', 'file:///etc/passwd', '//server/share', 'a%ZZ',
                       '%252e%252e/x', 'missing.txt', 'references/Guide.md', 'a\\b', 'x?query'):
            with self.subTest(target=target), self.assertRaises(skill.SkillError):
                self.validate(VALID + ('\n[link](' + target + ')\n').encode(), {'references/guide.md': b'guide'})

    def test_reference_to_pruned_resource_rejected(self):
        with self.assertRaises(skill.SkillError):
            self.validate(VALID + b'\n[Fixture](tests/data.json)\n', profile='studio')

    def test_malformed_recognized_reference(self):
        for text in ('[x](file.md', '[x](<file.md)', '[x](file.md unexpected title)', '[x](file.md "missing)'):
            with self.subTest(text=text), self.assertRaises(skill.SkillError):
                self.validate(VALID + ('\n' + text).encode(), {'file.md': b'doc'})

    def test_policy_rejects_second_entrypoint_and_credentials(self):
        for name in ('nested/SKILL.md', 'skill.md', 'SKILL.MD', '.env', 'assets/id_rsa', 'foo.PEM', 'context.md'):
            with self.subTest(name=name), self.assertRaises(skill.SkillError):
                self.validate(extra={name: b'not a secret'})

    def test_standard_no_implicit_exclusion(self):
        self.validate(extra={'misc/custom.bin': b'file', 'notes.log': b'log', 'tests/example.json': b'fixture'})
        with self.assertRaises(skill.SkillError):
            self.validate(extra={'.git/config': b'dev'})


class SkillOperations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.backend = skill.yaml_backend()
        except skill.SkillError as exc:
            raise unittest.SkipTest(str(exc))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='zipit-skill-test-')
        self.addCleanup(self.temp.cleanup)
        # Some hosts expose a symlinked temp parent; use the resolved fixture.
        self.base = Path(self.temp.name).resolve()
        self.source = self.base / 'sample'
        self.source.mkdir()
        (self.source / 'SKILL.md').write_bytes(VALID)
        self.config = self.base / 'settings.json'
        env = patch.dict(os.environ, {'ZIPIT_CONFIG': str(self.config)})
        env.start()
        self.addCleanup(env.stop)
        self.target = self.base / 'sample.skill'
        self.guard = zipit.ArchiveScopeGuard(True)

    def invoke(self, *argv, expected=0, subprocess_run=False):
        args = [str(a) for a in argv]
        if subprocess_run:
            r = subprocess.run([sys.executable, str(SCRIPT)] + args, cwd=str(self.base), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
            self.assertEqual(r.returncode, expected, r.stdout + r.stderr)
            return r.stdout, r.stderr
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = zipit.main(args)
            except SystemExit as exc:
                rc = exc.code
        self.assertEqual(rc, expected, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def no_output(self):
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.base.glob('.zipit-stage-*.partial')), [])

    def framework(self):
        (self.source / 'references').mkdir()
        (self.source / 'references/framework.md').write_bytes(b'# Framework\n')
        (self.source / 'SKILL.md').write_bytes(VALID + b'\n[Framework](references/framework.md)\n')

    def plan(self, profile='standard'):
        return skill.source_plan(zipit, self.source, profile, self.backend, self.guard, self.target)

    def pack(self, plan):
        return skill.pack(zipit, self.source, self.target, plan, 'standard', self.backend, self.guard, 6)

    def test_actual_cli_preview_pack_check_hash_parity(self):
        (self.source / 'assets').mkdir()
        (self.source / 'assets/a.bin').write_bytes(b'\x00\x01\x02')
        (self.source / 'empty').mkdir()
        preview, _ = self.invoke('skill', 'pack', self.source, '--dry-run', '-q', subprocess_run=True)
        self.no_output()
        expected = self.plan()
        self.assertIn(expected.digest, preview)
        self.assertIn('sample/assets/a.bin', preview)
        self.assertIn('sample/empty/', preview)
        out, err = self.invoke('skill', 'pack', self.source, '-q', subprocess_run=True)
        self.assertEqual(out, str(self.target) + '\n')
        self.assertIn('plaintext', err)
        checked, _ = self.invoke('skill', 'check', self.target, subprocess_run=True)
        self.assertIn(expected.digest, checked)
        actual, names = skill.archive_plan(zipit, self.target, 'standard', self.backend, self.guard)
        self.assertEqual(actual.content, expected.content)
        self.assertEqual(set(names), {'sample/', 'sample/SKILL.md', 'sample/assets/', 'sample/assets/a.bin', 'sample/empty/'})
        self.assertFalse(self.config.exists())
        self.assertEqual((self.source / 'assets/a.bin').read_bytes(), b'\x00\x01\x02')

    def test_read_only_check_no_output(self):
        out, err = self.invoke('skill', 'check', self.source, '-q')
        self.assertEqual(out, '')
        self.assertIn('Content SHA-256:', err)
        self.no_output()
        self.assertFalse(self.config.exists())

    def test_studio_prunes_development_and_preserves_resources(self):
        self.framework()
        (self.source / 'tests').mkdir()
        (self.source / 'tests/trigger-eval.json').write_bytes(b'{}')
        (self.source / 'PLAN.md').write_bytes(b'private plan')
        (self.source / 'LICENSE').write_bytes(b'license notice')
        preview, _ = self.invoke('skill', 'pack', self.source, '--profile', 'studio', '--dry-run')
        self.assertIn("'tests' (studio-development-material)", preview)
        self.assertIn("'PLAN.md' (studio-development-material)", preview)
        self.no_output()
        self.invoke('skill', 'pack', self.source, '--profile', 'studio')
        with zipfile.ZipFile(self.target) as z:
            self.assertEqual(set(z.namelist()), {'sample/', 'sample/LICENSE', 'sample/SKILL.md', 'sample/references/', 'sample/references/framework.md'})
            self.assertEqual(z.read('sample/LICENSE'), b'license notice')
        self.assertTrue((self.source / 'tests/trigger-eval.json').is_file())
        self.invoke('skill', 'check', self.target, '--profile', 'studio')

    def test_exact_pinned_skill_regression(self):
        fixture = ROOT / 'tests/fixtures/zipit-v2.0.1/zipit'
        original = {p.relative_to(fixture).as_posix(): p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
        self.assertEqual({name: blob(raw) for name, raw in original.items()}, FIXTURE_BLOBS)
        source = self.base / 'zipit'
        shutil.copytree(fixture, source)
        notice = (ROOT / 'LICENSE').read_bytes()
        self.assertEqual(blob(notice), '54b69c48aa662ed1281b8fcaf3c204f136297493')
        (source / 'LICENSE').write_bytes(notice)
        self.invoke('skill', 'pack', source, '--profile', 'studio', '--format', 'zip')
        with zipfile.ZipFile(self.base / 'zipit.zip') as z:
            actual = {n[len('zipit/'):]: z.read(n) for n in z.namelist() if not n.endswith('/')}
        expected = {k: v for k, v in original.items() if k != 'tests/trigger-eval.json'}
        expected['LICENSE'] = notice
        self.assertEqual(actual, expected)
        self.invoke('skill', 'check', self.base / 'zipit.zip', '--profile', 'studio')
        self.assertEqual({p.relative_to(fixture).as_posix(): p.read_bytes() for p in fixture.rglob('*') if p.is_file()}, original)

    def test_current_skill_studio_distribution(self):
        self.assert_studio_distribution(ROOT / 'tests/fixtures/zipit-v2.1.0/zipit', '2.1.0')

    def test_v22_skill_studio_distribution(self):
        self.assert_studio_distribution(ROOT / 'skills/zipit', '2.2.0')

    def assert_studio_distribution(self, fixture, version):
        original = {p.relative_to(fixture).as_posix(): p.read_bytes()
                    for p in fixture.rglob('*') if p.is_file()}
        source = self.base / 'zipit'
        shutil.copytree(fixture, source)
        self.assertEqual(original['LICENSE'], (ROOT / 'LICENSE').read_bytes())
        metadata, _, _ = skill.parse_skill(original['SKILL.md'], 'zipit', self.backend)
        self.assertEqual(metadata['metadata']['version'], version)
        preview, _ = self.invoke('skill', 'pack', source, '--profile', 'studio', '--dry-run')
        self.assertIn('studio-development-material', preview)
        self.assertFalse((self.base / 'zipit.skill').exists())
        self.invoke('skill', 'pack', source, '--profile', 'studio')
        target = self.base / 'zipit.skill'
        with zipfile.ZipFile(target) as z:
            actual = {n[len('zipit/'):]: z.read(n) for n in z.namelist() if not n.endswith('/')}
        expected = {k: v for k, v in original.items() if not k.startswith('tests/')}
        self.assertEqual(actual, expected)
        self.assertIn('references/skill-packaging.md', actual)
        if version == '2.2.0':
            self.assertIn('references/lifecycle.md', actual)
        checked, _ = self.invoke('skill', 'check', target, '--profile', 'studio')
        self.assertEqual(next(x for x in preview.splitlines() if x.startswith('Content SHA-256:')),
                         next(x for x in checked.splitlines() if x.startswith('Content SHA-256:')))
        self.assertEqual({p.relative_to(fixture).as_posix(): p.read_bytes()
                          for p in fixture.rglob('*') if p.is_file()}, original)

    def test_current_skill_trigger_fixture_preserves_historical_cases(self):
        original = json.loads((ROOT / 'tests/fixtures/zipit-v2.0.1/zipit/tests/trigger-eval.json').read_text(encoding='utf-8'))
        current = json.loads((ROOT / 'tests/fixtures/zipit-v2.1.0/zipit/tests/trigger-eval.json').read_text(encoding='utf-8'))
        self.assertEqual(current['cases'][:len(original['cases'])], original['cases'])
        self.assertEqual(len(current['cases']), 38)
        self.assertEqual(len({case['id'] for case in current['cases']}), 38)
        self.assertEqual([case['should_trigger'] for case in current['cases'][28:]],
                         [True] * 7 + [False] * 3)

    def test_v21_frozen_blobs_and_v22_trigger_prefix(self):
        fixture = ROOT / 'tests/fixtures/zipit-v2.1.0/zipit'
        pinned = {
            'LICENSE': '54b69c48aa662ed1281b8fcaf3c204f136297493',
            'SKILL.md': '73d344d3790ef9b50993b37760845af3a25bcd2f',
            'agents/openai.yaml': '4f0d16e5fd43f92e95154356bb8d3c39a3579a58',
            'references/backup.md': '26281c51273b893e84194d553fe8b1bec99b25a1',
            'references/cli-contract.md': '78617da687527c0c969095e990c5e05f6c56755d',
            'references/framework.md': '3796e11f36935338da88d7b943f710e7b79d2769',
            'references/host.md': '400821228e556e97f16899cc181fb26f7e96661e',
            'references/skill-packaging.md': '0ba854740d9303aec4b7e479fa6dcfe741839b81',
            'tests/trigger-eval.json': 'bbebd031b4486cf397a6b558047111ad186c14ad',
        }
        self.assertEqual({p.relative_to(fixture).as_posix(): blob(p.read_bytes())
                          for p in fixture.rglob('*') if p.is_file()}, pinned)
        previous = json.loads((fixture / 'tests/trigger-eval.json').read_text(encoding='utf-8'))
        current = json.loads((ROOT / 'skills/zipit/tests/trigger-eval.json').read_text(encoding='utf-8'))
        self.assertEqual(current['cases'][:38], previous['cases'])
        self.assertEqual(len({case['id'] for case in current['cases']}), 48)
        self.assertEqual(len(current['cases']), 48)
        self.assertEqual([case['should_trigger'] for case in current['cases'][38:]], [True] * 8 + [False] * 2)

    def test_studio_referenced_exclusion_fails(self):
        self.framework()
        (self.source / 'tests').mkdir()
        (self.source / 'tests/fixture.txt').write_text('fixture')
        with (self.source / 'SKILL.md').open('ab') as f:
            f.write(b'\n[Fixture](tests/fixture.txt)\n')
        self.invoke('skill', 'pack', self.source, '--profile', 'studio', expected=1)
        self.no_output()

    def test_standard_suspicious_file_blocks_no_filter(self):
        (self.source / '.env').write_text('synthetic-secret')
        _, err = self.invoke('skill', 'pack', self.source, expected=1)
        self.assertNotIn('synthetic-secret', err)
        self.no_output()

    def test_no_content_execution(self):
        (self.source / 'scripts').mkdir()
        marker = self.base / 'executed'
        (self.source / 'scripts/run.py').write_text('from pathlib import Path\nPath({!r}).write_text("ran")\n'.format(str(marker)))
        (self.source / 'SKILL.md').write_bytes(VALID + b'\nRun `scripts/run.py` now.\n')
        self.invoke('skill', 'pack', self.source)
        self.invoke('skill', 'check', self.target)
        self.assertFalse(marker.exists())

    def test_names_and_collision(self):
        self.invoke('skill', 'pack', self.source, '--format', 'zip', '-o', self.base / 'custom.zip')
        dest = self.base / 'custom.zip'
        before = dest.read_bytes()
        self.invoke('skill', 'pack', self.source, '--format', 'zip', '-o', dest, expected=1)
        self.assertEqual(dest.read_bytes(), before)
        self.invoke('skill', 'pack', self.source, '-o', self.base / 'bad.zip', expected=1)
        self.invoke('skill', 'pack', self.source, '-o', self.source / 'self.skill', expected=1)
        self.no_output()

    def test_default_collision_not_renumbered(self):
        self.target.write_bytes(b'existing')
        self.invoke('skill', 'pack', self.source, expected=1)
        self.assertEqual(self.target.read_bytes(), b'existing')
        self.assertFalse((self.base / 'sample-2.skill').exists())

    def test_grammar_and_literal_skill_directory(self):
        for argv in (('skill',), ('skill', 'pack'), ('skill', 'check', self.source, '-o', self.target),
                     ('skill', 'pack', self.source, '--encrypt'), ('skill', 'pack', self.source, '--share'),
                     ('skill', 'pack', self.source, '--level', '10')):
            self.invoke(*argv, expected=2)
        literal = self.base / 'skill'
        literal.mkdir()
        (literal / 'ordinary.txt').write_text('data')
        self.invoke('./skill', '--verify', subprocess_run=True)
        self.assertTrue((self.base / 'skill.zip').exists())
        self.no_output()

    def test_saved_encryption_and_read_only_check(self):
        self.config.write_text('{"encrypt":true}')
        before = self.config.read_bytes()
        self.invoke('skill', 'check', self.source)
        self.invoke('skill', 'pack', self.source, expected=1)
        self.no_output()
        self.invoke('skill', 'pack', self.source, '--no-encrypt')
        self.assertEqual(self.config.read_bytes(), before)
        with zipfile.ZipFile(self.target) as z:
            self.assertFalse(any(i.flag_bits & 1 for i in z.infolist()))

    def test_saved_share_desktop_and_quiet_prefs(self):
        self.config.write_text('{"share":true,"copy":true,"reveal":true,"date":true,"quiet":true}')
        before = self.config.read_bytes()
        (self.source / 'notes.log').write_text('ordinary resource')
        with patch.object(zipit, 'post_actions', side_effect=AssertionError('desktop side effect')):
            out, _ = self.invoke('skill', 'pack', self.source)
        self.assertEqual(out, str(self.target) + '\n')
        with zipfile.ZipFile(self.target) as z:
            self.assertIn('sample/notes.log', z.namelist())
        self.assertEqual(self.config.read_bytes(), before)

    def test_invalid_settings_fail_closed(self):
        self.config.write_bytes(b'{broken')
        self.invoke('skill', 'pack', self.source, expected=1)
        self.invoke('skill', 'check', self.source, expected=1)
        self.no_output()
        self.assertEqual(self.config.read_bytes(), b'{broken')

    def test_bad_source_entrypoint_or_nested_skill(self):
        (self.source / 'nested').mkdir()
        (self.source / 'nested/SKILL.md').write_bytes(VALID)
        self.invoke('skill', 'pack', self.source, expected=1)
        self.no_output()
        (self.source / 'nested/SKILL.md').unlink()
        (self.source / 'SKILL.md').unlink()
        (self.source / 'skill.md').write_bytes(VALID)
        self.invoke('skill', 'check', self.source, expected=1)
        self.no_output()

    def test_symlink_and_ancestor_redirect(self):
        outside = self.base / 'outside'
        outside.mkdir()
        (outside / 'secret.txt').write_text('synthetic')
        try:
            (self.source / 'link').symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        self.invoke('skill', 'pack', self.source, expected=1)
        self.invoke('skill', 'check', self.source / 'link' / 'secret.txt', expected=1)
        self.no_output()

    @unittest.skipUnless(os.name == 'nt', 'native Windows junction test')
    def test_windows_junction_refusal(self):
        outside = self.base / 'outside'
        outside.mkdir()
        (outside / 'secret.txt').write_text('synthetic')
        junction = self.source / 'redirect'
        r = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(junction), str(outside)], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        try:
            self.invoke('skill', 'pack', self.source, expected=1)
            self.no_output()
        finally:
            os.rmdir(junction)

    def test_pruned_directory_never_traversed(self):
        self.framework()
        # Pruning is a traversal rule, not merely a post-scan filter.
        (self.source / 'tests').mkdir()
        original = skill.safe_kind
        def check(path):
            if path.name == 'tests':
                raise AssertionError('pruned path followed')
            return original(path)
        scandir = os.scandir
        def scan(path):
            if Path(path).name == 'tests':
                raise AssertionError('pruned directory scanned')
            return scandir(path)
        with patch.object(skill, 'safe_kind', side_effect=check), patch.object(skill.os, 'scandir', side_effect=scan):
            self.invoke('skill', 'pack', self.source, '--profile', 'studio')

    def make_zip(self, pairs, name='input.zip', compression=zipfile.ZIP_STORED):
        path = self.base / name
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(path, 'w', compression=compression) as z:
                for entry, data in pairs:
                    z.writestr(entry, data)
        return path

    def test_archive_implicit_directories(self):
        archive = self.make_zip([('sample/SKILL.md', VALID), ('sample/assets/data.bin', b'data')], name='input.skill')
        self.invoke('skill', 'check', archive)
        self.no_output()

    def test_archive_invalid_layout_and_paths(self):
        for entry in ('../escape.txt', 'sample/../escape', '/sample/x', 'sample/CON.txt',
                      'sample/other/SKILL.md', 'other/file', 'root.txt', 'sample/skill.md', 'sample/.env'):
            with self.subTest(entry=entry):
                path = self.make_zip([('sample/SKILL.md', VALID), (entry, b'bad')])
                self.invoke('skill', 'check', path, expected=1)
        self.no_output()

    def test_archive_raw_backslash_rejected(self):
        # ZipInfo normalizes Windows separators during construction. Writing
        # the malformed name directly via writestr would test a valid name
        # on Windows. Manufacture the exact bytes in both ZIP headers instead.
        clean = 'sample/a/b'
        invalid = 'sample/a\\b'
        path = self.make_zip([('sample/SKILL.md', VALID), (clean, b'bad')])
        self.invoke('skill', 'check', path)
        raw = path.read_bytes()
        good_name, bad_name = clean.encode('ascii'), invalid.encode('ascii')
        self.assertEqual(len(good_name), len(bad_name))
        self.assertEqual(raw.count(good_name), 2)
        self.assertNotIn(bad_name, raw)
        malformed = raw.replace(good_name, bad_name)
        self.assertEqual(malformed.count(bad_name), 2)
        path.write_bytes(malformed)
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(archive.infolist()[-1].orig_filename, invalid)
        # Exercise the real reader on the current host, then isolate the
        # Windows normalization branch even when running on POSIX.
        self.invoke('skill', 'check', path, expected=1)
        with patch.object(zipfile.os, 'sep', '\\'), patch.object(zipfile.os, 'altsep', '/'):
            with zipfile.ZipFile(io.BytesIO(malformed)) as archive:
                info = archive.infolist()[-1]
                self.assertEqual(info.orig_filename, invalid)
                self.assertEqual(info.filename, clean)
                with self.assertRaisesRegex(ValueError, 'Unsupported ZIP entry'):
                    zipit.archive_plan(archive)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                self.assertEqual(len(zipit.archive_plan(archive)), 2)
        self.assertEqual(path.read_bytes(), malformed)
        self.no_output()

    def test_archive_conflicting_names(self):
        for a, b in (('a.txt', 'A.txt'), ('café.txt', 'cafe\u0301.txt'), ('a.txt', 'a.txt'), ('x', 'x/y')):
            with self.subTest(a=a, b=b):
                path = self.make_zip([('sample/SKILL.md', VALID), ('sample/' + a, b'a'), ('sample/' + b, b'b')])
                self.invoke('skill', 'check', path, expected=1)

    def test_archive_links_and_unsupported_methods(self):
        link = zipfile.ZipInfo('sample/link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        path = self.make_zip([('sample/SKILL.md', VALID), (link, b'/outside')])
        self.invoke('skill', 'check', path, expected=1)
        path = self.make_zip([('sample/SKILL.md', VALID)], compression=zipfile.ZIP_BZIP2)
        self.invoke('skill', 'check', path, expected=1)

    def test_archive_encryption_flag_rejected(self):
        path = self.make_zip([('sample/SKILL.md', VALID)])
        raw = bytearray(path.read_bytes())
        i = raw.index(b'PK\x01\x02')
        raw[i + 8] |= 1
        raw[6] |= 1
        path.write_bytes(raw)
        self.invoke('skill', 'check', path, expected=1)

    def test_studio_checked_archive_must_not_contain_omissions(self):
        raw = VALID + b'\n[Framework](references/framework.md)\n'
        path = self.make_zip([('sample/SKILL.md', raw), ('sample/references/framework.md', b'framework'), ('sample/tests/trigger-eval.json', b'{}')])
        self.invoke('skill', 'check', path, '--profile', 'studio', expected=1)

    def test_corrupt_payload_and_malformed_metadata(self):
        path = self.make_zip([('sample/SKILL.md', VALID), ('sample/data.bin', b'unique_payload_123')])
        raw = path.read_bytes().replace(b'unique_payload_123', b'unique_payload_124')
        path.write_bytes(raw)
        self.invoke('skill', 'check', path, expected=1)
        path.write_bytes(b'not a zip')
        self.invoke('skill', 'check', path, expected=1)

    def test_archive_central_directory_budget(self):
        path = self.make_zip([('sample/SKILL.md', VALID)])
        with patch.object(zipit, 'MAX_CENTRAL_BYTES', 8):
            self.invoke('skill', 'check', path, expected=1)

    def test_source_central_budget_before_stage(self):
        with patch.object(zipit, 'MAX_CENTRAL_BYTES', 100), patch.object(skill.tempfile, 'NamedTemporaryFile') as stage:
            self.invoke('skill', 'pack', self.source, expected=1)
            stage.assert_not_called()
        self.no_output()

    def test_changed_relevant_settings_blocks_before_publish(self):
        original = skill.archive_plan
        def change(*args, **kwargs):
            result = original(*args, **kwargs)
            self.config.write_text('{"encrypt":true}')
            return result
        with patch.object(skill, 'archive_plan', side_effect=change), patch.object(zipit, 'publish_noreplace') as publish:
            _, err = self.invoke('skill', 'pack', self.source, expected=1)
            publish.assert_not_called()
        self.assertIn('preferences changed', err)
        self.no_output()

    def test_unframed_output_path_refused(self):
        target = self.base / 'line\u2028break.skill'
        self.invoke('skill', 'pack', self.source, '-o', target, '-q', expected=1)
        self.assertFalse(target.exists())
        self.no_output()

    def test_stage_identity_changed_after_readback(self):
        original = skill.archive_plan
        def change(core, path, *args, **kwargs):
            result = original(core, path, *args, **kwargs)
            with path.open('ab') as f:
                f.write(b'unexpected')
            return result
        with patch.object(skill, 'archive_plan', side_effect=change), patch.object(zipit, 'publish_noreplace') as publish:
            self.invoke('skill', 'pack', self.source, expected=1)
            publish.assert_not_called()
        self.no_output()

    def test_no_source_read_before_invalid_inventory(self):
        (self.source / '.env').write_text('not real credentials')
        with patch.object(skill, 'capture_source') as read:
            self.invoke('skill', 'pack', self.source, expected=1)
            read.assert_not_called()
        self.no_output()

    def test_hard_source_entry_budget(self):
        (self.source / 'a').write_bytes(b'1')
        (self.source / 'b').write_bytes(b'2')
        with patch.object(zipit, 'MAX_READ_ENTRIES', 2):
            self.invoke('skill', 'pack', self.source, '--confirm-large', expected=1)
        self.no_output()

    def test_hard_source_and_archive_byte_budget(self):
        path = self.make_zip([('sample/SKILL.md', VALID)])
        with patch.object(zipit, 'MAX_READ_BYTES', 16):
            self.invoke('skill', 'pack', self.source, '--confirm-large', expected=1)
            self.invoke('skill', 'check', path, '--confirm-large', expected=1)
        self.no_output()

    def test_soft_consent_before_content_read(self):
        with patch.object(zipit, 'LARGE_ENTRIES', 2), patch.object(skill, 'capture_source', side_effect=AssertionError('content read before consent')) as read:
            self.invoke('skill', 'pack', self.source, expected=1)
            read.assert_not_called()
        self.no_output()

    def test_ratio_consent_on_archive_read(self):
        path = self.make_zip([('sample/SKILL.md', VALID), ('sample/data.bin', b'0' * 10000)], compression=zipfile.ZIP_DEFLATED)
        with patch.object(zipit, 'LARGE_RATIO', 10):
            self.invoke('skill', 'check', path, expected=1)
            self.invoke('skill', 'check', path, '--confirm-large')

    def test_source_changed_after_plan(self):
        file = self.source / 'data.bin'
        file.write_bytes(b'old')
        plan = self.plan()
        old = file.stat()
        file.write_bytes(b'new')
        os.utime(file, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaises((ValueError, OSError)):
            self.pack(plan)
        self.no_output()

    def test_new_member_after_plan_detected(self):
        plan = self.plan()
        (self.source / 'new.txt').write_bytes(b'new')
        with self.assertRaises(skill.SkillError):
            self.pack(plan)
        self.no_output()

    def test_removed_member_after_plan_detected(self):
        path = self.source / 'data.bin'
        path.write_bytes(b'data')
        plan = self.plan()
        path.unlink()
        with self.assertRaises((ValueError, OSError)):
            self.pack(plan)
        self.no_output()

    def test_low_space_and_stage_failure_cleanup(self):
        plan = self.plan()
        with patch.object(skill.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(10, 10, 0)), self.assertRaises(skill.SkillError):
            self.pack(plan)
        self.no_output()
        with patch.object(zipfile.ZipFile, 'open', side_effect=OSError('simulated write error')), self.assertRaises(OSError):
            self.pack(plan)
        self.no_output()

    def test_mandatory_readback_failure_blocks_publication(self):
        plan = self.plan()
        with patch.object(skill, 'archive_plan', side_effect=zipfile.BadZipFile('simulated readback failure')), self.assertRaises(zipfile.BadZipFile):
            self.pack(plan)
        self.no_output()

    def test_cancel_cleanup(self):
        plan = self.plan()
        original = zipit.desktop.checkpoint
        def cancel(message='', *args, **kwargs):
            if message == 'Packaging Skill member':
                raise zipit.OperationCancelled('cancelled')
            return original(message, *args, **kwargs)
        with patch.object(zipit.desktop, 'checkpoint', side_effect=cancel), self.assertRaises(zipit.OperationCancelled):
            self.pack(plan)
        self.no_output()

    def test_concurrent_output_no_clobber(self):
        plan = self.plan()
        publish = zipit.publish_noreplace
        def competing(stage, target, *args):
            target.write_bytes(b'competitor')
            return publish(stage, target, *args)
        with patch.object(zipit, 'publish_noreplace', side_effect=competing), self.assertRaises(OSError):
            self.pack(plan)
        self.assertEqual(self.target.read_bytes(), b'competitor')
        self.assertEqual(list(self.base.glob('.zipit-stage-*.partial')), [])


if __name__ == '__main__':
    unittest.main()
