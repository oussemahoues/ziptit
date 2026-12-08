"""Run the strict local release gate without a hosted CI service."""
import os
from pathlib import Path
import platform
import shutil
import sys
import unittest

import zipit
import zipit_skill


def main():
    os.chdir(Path(__file__).resolve().parent)
    print(f'Local release validation: zipit {zipit.VERSION}')
    print(f'Platform: {platform.platform()} | Python: {platform.python_version()}')
    try:
        zipit.aes_backend()
    except RuntimeError as exc:
        print(f'BLOCKED: {exc}', file=sys.stderr)
        return 1
    try:
        zipit_skill.yaml_backend()
    except zipit_skill.SkillError as exc:
        print(f'BLOCKED: {exc}', file=sys.stderr)
        return 1
    print(f'Skill YAML backend: PyYAML {zipit_skill.YAML_VERSION}')
    tool = next((path for name in ('7z', '7zz', '7za')
                 for path in [shutil.which(name)] if path), None)
    if tool is None:
        print('BLOCKED: install 7-Zip and add its executable to PATH.', file=sys.stderr)
        return 1
    print(f'AES backend: pyzipper {zipit.AES_BACKEND_VERSION}')
    print(f'Independent archive tool: {tool}')
    os.environ['ZIPIT_REQUIRE_7ZIP'] = '1'
    suite = unittest.defaultTestLoader.discover('tests')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    allowed = {
        'test_zipit.ZipitTests.test_symlink_rejected': 'symlinks unavailable',
        'test_skill.SkillOperations.test_symlink_and_ancestor_redirect': 'symlinks unavailable',
        'test_v15.LifecycleTests.test_lifecycle_refuses_redirected_ancestor': 'symlinks unavailable',
    }
    if sys.platform != 'win32':
        allowed['test_v15_audit.LifecycleAuditTests.test_windows_lifecycle_junction_refusal'] = 'native Windows lifecycle junction test'
        allowed['test_skill.SkillOperations.test_windows_junction_refusal'] = 'native Windows junction test'
        allowed['test_scope_guard.ScopeGuardTests.test_windows_root_output_on_same_drive_rejected'] = 'native Windows drive destination test'
    unexpected = []
    for test, reason in result.skipped:
        if allowed.get(test.id()) != reason:
            unexpected.append(test.id())
        print(f'SKIP: {test.id()} ({reason})', file=sys.stderr)
    if unexpected or not result.wasSuccessful() or result.testsRun < 262:
        print('LOCAL RELEASE GATE FAILED', file=sys.stderr)
        return 1
    print('LOCAL RELEASE GATE PASSED for this host; desktop and other-platform checks remain separate.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
